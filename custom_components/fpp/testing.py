"""Light testing: which lights, which pattern, how bright."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later

from .api import FppLights
from .const import CMD_TEST_START, CMD_TEST_STOP, DOMAIN
from .coordinator import FppStatusCoordinator, FppSystemCoordinator

ALL_LIGHTS = "All lights"

type Color = tuple[int, int, int]

RED: Color = (255, 0, 0)
GREEN: Color = (0, 255, 0)
BLUE: Color = (0, 0, 255)
WHITE: Color = (255, 255, 255)

# Pattern name -> how FPP moves it, and its colors.
PATTERNS: dict[str, tuple[str | None, tuple[Color, ...]]] = {
    "rgb_chase": ("Custom Chase", (RED, GREEN, BLUE)),
    "rgb_white_chase": ("Custom Chase", (RED, GREEN, BLUE, WHITE)),
    "rgb_cycle": ("Custom Cycle", (RED, GREEN, BLUE)),
    "rgb_white_cycle": ("Custom Cycle", (RED, GREEN, BLUE, WHITE)),
    "white": (None, (WHITE,)),
    "red": (None, (RED,)),
    "green": (None, (GREEN,)),
    "blue": (None, (BLUE,)),
}
DEFAULT_PATTERN = "rgb_chase"
DEFAULT_SPEED = 1000
MIN_SPEED = 100
MAX_SPEED = 10000


def _hex(color: Color, channels: int, brightness: int) -> str:
    """Format a color for lights with 3 or 4 channels."""
    values = list(color)
    if channels == 4:
        # Test the white LED of RGBW lights with white, and only then.
        values = [0, 0, 0, 255] if color == WHITE else [*color, 0]
    return "".join(
        f"{max(1, round(value * brightness / 100)) if value else 0:02X}"
        for value in values
    )


def build_test(
    lights: Iterable[FppLights] | None,
    pattern: str | Color,
    brightness: int,
    speed: int,
) -> list[str | int]:
    """Return the arguments of FPP's Test Start command."""
    channels = 3
    channel_set = "*"
    if lights is not None:
        lights = list(lights)
        channel_set = ";".join(item.channel_set for item in lights)
        if {item.channels_per_node for item in lights} == {4}:
            channels = 4

    motion, colors = (
        PATTERNS[pattern] if isinstance(pattern, str) else (None, (pattern,))
    )
    text = "".join(_hex(color, channels, brightness) for color in colors)
    if motion is None and channels == 3:
        return [speed, "RGB Single Color", channel_set, f"#{text}"]
    # A chase of one color is a solid color. FPP 9 and older crash on a solid
    # color with four channels, so those go this way.
    return [speed, motion or "Custom Chase", channel_set, text, channels]


class FppTester:
    """Runs FPP's light test on one controller."""

    def __init__(
        self,
        hass: HomeAssistant,
        status: FppStatusCoordinator,
        system: FppSystemCoordinator,
    ) -> None:
        """Initialize."""
        self.hass = hass
        self.status = status
        self.system = system
        self.signal = f"{DOMAIN}_test_{status.config_entry.entry_id}"
        # What the entities on the device page are set to.
        self.pattern = DEFAULT_PATTERN
        self.brightness = 100
        self._target: tuple[str, str] | None = None
        # The ports, and which prop, of a test that the ports card started
        self.wired: dict[str, Any] | None = None
        # Goes up with each test that starts or stops here
        self.changes = 0
        self._cancel_timer: Callable[[], None] | None = None

    # The choice of lights for the select entity

    @callback
    def options(self) -> dict[str, tuple[str, str] | None]:
        """Return the names to choose from, and what they stand for."""
        data = self.system.data
        options: dict[str, tuple[str, str] | None] = {ALL_LIGHTS: None}
        for port in data.test_ports:
            label = f"Port {port.name}"
            if port.props:
                label += f": {', '.join(port.props[:3])}"
                if len(port.props) > 3:
                    label += f" +{len(port.props) - 3}"
            options[label] = ("port", port.name)
        for model in sorted(data.models, key=lambda item: item.name.casefold()):
            options[f"Model: {model.name}"] = ("model", model.name)
        return options

    @property
    def target(self) -> str:
        """Return the name of the current choice."""
        for label, target in self.options().items():
            if target == self._target:
                return label
        return ALL_LIGHTS  # It was removed from the controller.

    async def async_set_target(self, label: str) -> None:
        """Choose the lights. Moves a running test there."""
        self._target = self.options().get(label)
        await self._async_changed()

    async def async_set_pattern(self, pattern: str) -> None:
        """Choose the pattern. Changes a running test."""
        self.pattern = pattern
        await self._async_changed()

    async def async_set_brightness(self, brightness: int) -> None:
        """Choose the brightness. Changes a running test."""
        self.brightness = brightness
        await self._async_changed()

    async def _async_changed(self) -> None:
        async_dispatcher_send(self.hass, self.signal)
        if self.status.data.testing:
            await self.async_start_selected()

    # Running a test

    async def async_start_selected(self) -> None:
        """Start the test that the entities describe."""
        target = self.options()[self.target]
        ports = [target[1]] if target and target[0] == "port" else []
        models = [target[1]] if target and target[0] == "model" else []
        await self.async_start(ports, models, self.pattern, self.brightness)

    async def async_start(
        self,
        ports: list[str],
        models: list[str],
        pattern: str | Color = DEFAULT_PATTERN,
        brightness: int = 100,
        speed: int = DEFAULT_SPEED,
        duration: float | None = None,
    ) -> None:
        """Test the given ports and models, or everything when there are none."""
        lights = None
        if ports or models:
            lights = [
                *self._find(ports, self.system.data.test_ports, "unknown_port"),
                *self._find(models, self.system.data.models, "unknown_model"),
            ]
        await self.async_start_lights(lights, pattern, brightness, speed)
        if duration:
            self._cancel_timer = async_call_later(
                self.hass, duration, self._async_time_is_up
            )

    async def async_start_lights(
        self,
        lights: list[FppLights] | None,
        pattern: str | Color = DEFAULT_PATTERN,
        brightness: int = 100,
        speed: int = DEFAULT_SPEED,
        wired: dict[str, Any] | None = None,
    ) -> None:
        """Test these lights, or everything."""
        arguments = build_test(lights, pattern, brightness, speed)
        self.async_cancel_timer()
        self.wired = None
        self.changes += 1
        # Stopping blanks the lights of the test before, which would
        # otherwise stay on when they are not part of this one.
        await self.status.async_command(CMD_TEST_STOP)
        await self.status.async_command(CMD_TEST_START, *arguments)
        self.wired = wired

    async def async_start_other(self, command: str, *arguments: Any) -> None:
        """Run a command that tests in its own way."""
        await self.async_stop()
        await self.status.async_command(command, *arguments)

    async def async_stop(self) -> None:
        """Stop testing."""
        self.async_cancel_timer()
        self.wired = None
        self.changes += 1
        await self.status.async_command(CMD_TEST_STOP)

    async def _async_time_is_up(self, now: datetime) -> None:
        self._cancel_timer = None
        await self.status.async_command(CMD_TEST_STOP)

    @callback
    def async_cancel_timer(self) -> None:
        """Forget the planned end of a test."""
        if self._cancel_timer:
            self._cancel_timer()
            self._cancel_timer = None

    @staticmethod
    def _find(
        names: list[str], known: tuple[FppLights, ...], error: str
    ) -> list[FppLights]:
        by_name = {item.name.casefold(): item for item in known}
        found: list[FppLights] = []
        for name in names:
            key = str(name).strip().casefold()
            if error == "unknown_port":
                key = key.removeprefix("port").strip()
            if key not in by_name:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key=error,
                    translation_placeholders={"name": str(name)},
                )
            found.append(by_name[key])
        return found
