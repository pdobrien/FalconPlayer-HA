"""Buttons."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial

from homeassistant.components.button import (
    ButtonDeviceClass,
    ButtonEntity,
    ButtonEntityDescription,
)
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .boards import (
    Board,
    FppBoardEntity,
    Reading,
    async_follow_boards,
    can_reset,
)
from .check import DATA_CHECKS, ShowChecks
from .const import (
    CMD_ALL_OFF,
    CMD_NEXT,
    CMD_NEXT_SCHEDULED,
    CMD_PAUSE,
    CMD_PORT,
    CMD_PRESET,
    CMD_PREV,
    CMD_RESUME,
    CMD_STOP,
    CMD_STOP_GRACEFULLY,
    CMD_TEST_STOP,
    MODE_COMMANDS,
)
from .coordinator import (
    FppConfigEntry,
    FppHardwareCoordinator,
    FppStatusCoordinator,
    FppSystemCoordinator,
)
from .entity import (
    FppEntity,
    async_add_as_found,
    async_remove_entities,
    base_id,
    is_remote,
)
from .pixels import DATA_PIXELS, PixelCounts

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class FppButtonDescription(ButtonEntityDescription):
    """Describes a button."""

    press_fn: Callable[[FppStatusCoordinator], Awaitable[object]]
    # Survives a stopped fppd, because the web server handles it.
    system: bool = False
    # Means nothing on a remote, which has no playlists or schedule.
    player_only: bool = False


BUTTONS = (
    FppButtonDescription(
        key="stop_gracefully",
        translation_key="stop_gracefully",
        player_only=True,
        press_fn=lambda status: status.async_command(CMD_STOP_GRACEFULLY, False),
    ),
    FppButtonDescription(
        key="stop_after_loop",
        translation_key="stop_after_loop",
        player_only=True,
        press_fn=lambda status: status.async_command(CMD_STOP_GRACEFULLY, True),
    ),
    FppButtonDescription(
        key="next_scheduled",
        translation_key="next_scheduled",
        player_only=True,
        press_fn=lambda status: status.async_command(CMD_NEXT_SCHEDULED),
    ),
    FppButtonDescription(
        key="restart_fppd",
        translation_key="restart_fppd",
        device_class=ButtonDeviceClass.RESTART,
        entity_category=EntityCategory.CONFIG,
        system=True,
        press_fn=lambda status: status.async_system_action("system/fppd/restart"),
    ),
    FppButtonDescription(
        key="reboot",
        translation_key="reboot",
        device_class=ButtonDeviceClass.RESTART,
        entity_category=EntityCategory.CONFIG,
        system=True,
        press_fn=lambda status: status.async_system_action("system/reboot"),
    ),
    FppButtonDescription(
        key="shutdown",
        translation_key="shutdown",
        entity_category=EntityCategory.CONFIG,
        # Only someone at the controller can turn it on again.
        entity_registry_enabled_default=False,
        system=True,
        press_fn=lambda status: status.async_system_action("system/shutdown"),
    ),
)

# Commands without arguments that something else here already does better.
COVERED_COMMANDS = frozenset(
    {
        CMD_NEXT,
        CMD_NEXT_SCHEDULED,
        CMD_PAUSE,
        CMD_PREV,
        CMD_RESUME,
        CMD_STOP,
        CMD_STOP_GRACEFULLY,
        CMD_TEST_STOP,
        "Media Slot Status",
        "Restart FPPD",
    }
)
# Commands that mean nothing on a remote
PLAYER_COMMANDS = frozenset({"Restart Playlist Item"})
# Plumbing that FPP runs by itself after its settings change.
INTERNAL_COMMANDS = ("AES67 ", "Opus RTP ", "Pipewire ")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the buttons."""
    system = entry.runtime_data.system
    remote = is_remote(entry)
    if remote:
        async_remove_entities(
            hass,
            entry,
            Platform.BUTTON,
            [
                *(item.key for item in BUTTONS if item.player_only),
                *(f"command_{name}" for name in PLAYER_COMMANDS),
                "check_show",
            ],
        )
    else:
        async_add_entities([FppCheckShow(entry, hass.data[DATA_CHECKS])])
    async_add_entities(
        [
            FppButton(entry, description)
            for description in BUTTONS
            if not (remote and description.player_only)
        ]
    )

    counts = hass.data[DATA_PIXELS]
    async_add_as_found(
        entry,
        entry.runtime_data.hardware,
        async_add_entities,
        lambda: ["count"] if counts.async_countable(entry) else [],
        lambda _: [FppCountPixels(entry, counts)],
    )
    async_add_as_found(
        entry,
        entry.runtime_data.hardware,
        async_add_entities,
        lambda: ["fuses"] if entry.runtime_data.hardware.data.has_fuses else [],
        lambda _: [FppResetFuses(entry)],
    )
    async_add_as_found(
        entry,
        system,
        async_add_entities,
        lambda: system.data.presets,
        lambda name: [FppPresetButton(entry, name)],
    )
    async_add_as_found(
        entry,
        system,
        async_add_entities,
        lambda: [
            name
            for name, command in system.data.commands.items()
            if not command.get("args")
            and name not in COVERED_COMMANDS
            and not (remote and name in PLAYER_COMMANDS)
            and not name.startswith(INTERNAL_COMMANDS)
        ],
        lambda name: [FppCommandButton(entry, name)],
    )
    base = base_id(entry)

    def find(board: Board, reading: Reading) -> dict[str, Callable[[], Entity]]:
        if not can_reset(board, reading):
            return {}
        return {"reset_fuses": partial(FppBoardResetFuses, entry, base, board)}

    async_follow_boards(entry, async_add_entities, find)


class FppButton(FppEntity[FppStatusCoordinator], ButtonEntity):
    """A fixed button."""

    entity_description: FppButtonDescription

    def __init__(
        self, entry: FppConfigEntry, description: FppButtonDescription
    ) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.status, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Return whether pressing can work."""
        return super().available and (
            self.entity_description.system or self.coordinator.data.running
        )

    async def async_press(self) -> None:
        """Press the button."""
        await self.entity_description.press_fn(self.coordinator)


class FppPresetButton(FppEntity[FppSystemCoordinator], ButtonEntity):
    """Triggers one of the controller's command presets."""

    _attr_translation_key = "preset"

    def __init__(self, entry: FppConfigEntry, preset: str) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, f"preset_{preset}")
        self._status = entry.runtime_data.status
        self._preset = preset
        self._attr_translation_placeholders = {"preset": preset}
        self._attr_extra_state_attributes = {"preset": preset}

    @property
    def available(self) -> bool:
        """Return whether the preset still exists."""
        return super().available and self._preset in self.coordinator.data.presets

    async def async_press(self) -> None:
        """Trigger the preset."""
        await self._status.async_command(CMD_PRESET, self._preset)


class FppCommandButton(FppEntity[FppSystemCoordinator], ButtonEntity):
    """Runs a command that needs no arguments, also those of FPP plugins."""

    def __init__(self, entry: FppConfigEntry, command: str) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, f"command_{command}")
        self._status = entry.runtime_data.status
        self._command = command
        self._attr_name = command
        self._attr_entity_registry_enabled_default = command not in MODE_COMMANDS
        if command != CMD_ALL_OFF:
            # There can be dozens. This keeps them off generated dashboards
            # and away from voice assistants.
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def available(self) -> bool:
        """Return whether the controller still has this command."""
        return super().available and self._command in self.coordinator.data.commands

    async def async_press(self) -> None:
        """Run the command."""
        await self._status.async_command(self._command)


class FppBoardResetFuses(FppBoardEntity, ButtonEntity):
    """Gives power to the ports of a Falcon V5 whose fuses have blown."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "reset_fuses"

    def __init__(self, entry: FppConfigEntry, base: str, board: Board) -> None:
        """Initialize."""
        super().__init__(entry, base, board, "reset_fuses")

    async def async_press(self) -> None:
        """Reset the fuses."""
        await self.coordinator.async_reset_fuses(self._board)


class FppResetFuses(FppEntity[FppHardwareCoordinator], ButtonEntity):
    """Turns the ports on whose fuses tripped, and no others."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "reset_fuses"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.hardware, "reset_fuses")
        self._status = entry.runtime_data.status

    async def async_press(self) -> None:
        """Reset the fuses."""
        await self.coordinator.async_refresh()
        for port in self.coordinator.data.tripped_ports:
            await self._status.async_command(CMD_PORT, port, True)
        await self.coordinator.async_request_refresh()


class FppCountPixels(FppEntity[FppHardwareCoordinator], ButtonEntity):
    """Counts the pixels that respond. This takes minutes, and lights come on."""

    _attr_translation_key = "count_pixels"

    def __init__(self, entry: FppConfigEntry, counts: PixelCounts) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.hardware, "count_pixels")
        self._entry = entry
        self._counts = counts

    async def async_press(self) -> None:
        """Count."""
        await self._counts.async_count(self._entry)


class FppCheckShow(FppEntity[FppSystemCoordinator], ButtonEntity):
    """Checks now whether everything is ready for the next show."""

    _attr_translation_key = "check_show"

    def __init__(self, entry: FppConfigEntry, checks: ShowChecks) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, "check_show")
        self._entry = entry
        self._checks = checks

    @property
    def available(self) -> bool:
        """Return True: it can also tell that the controller is off."""
        return True

    async def async_press(self) -> None:
        """Check."""
        by_person = self._context is not None and self._context.user_id is not None
        await self._checks.async_check_now(self._entry, by_person)
