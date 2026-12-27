"""Numbers: brightness of the test, and of the whole show."""

from __future__ import annotations

from dataclasses import replace

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CMD_BRIGHTNESS, MAX_BRIGHTNESS
from .coordinator import FppConfigEntry, FppHardwareCoordinator, FppStatusCoordinator
from .daylight import DATA_DAYLIGHT
from .entity import FppEntity, async_add_as_found, async_remove_entities, is_remote
from .levels import DATA_LEVELS, LevelStore

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the numbers."""
    async_add_entities([FppTestBrightness(entry)])
    hardware = entry.runtime_data.hardware
    async_add_as_found(
        entry,
        hardware,
        async_add_entities,
        lambda: ["brightness"] if hardware.data.brightness is not None else [],
        lambda _: [FppShowBrightness(entry)],
    )
    if is_remote(entry):
        async_remove_entities(hass, entry, Platform.NUMBER, ["brightness_all"])
        return
    levels = hass.data[DATA_LEVELS]
    added = False

    @callback
    def add_shared() -> None:
        """Add it once there is another controller to share it with."""
        nonlocal added
        if not added and levels.is_shared(entry):
            added = True
            async_add_entities([FppAllBrightness(entry, levels)])

    add_shared()
    entry.async_on_unload(levels.async_listen(add_shared))


class FppTestBrightness(FppEntity[FppStatusCoordinator], NumberEntity):
    """How bright the test is, on top of the brightness set for each string."""

    _attr_mode = NumberMode.SLIDER
    _attr_native_max_value = 100
    _attr_native_min_value = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_translation_key = "test_brightness"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.status, "test_brightness")
        self._tester = entry.runtime_data.tester

    async def async_added_to_hass(self) -> None:
        """Follow the tester."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._tester.signal, self.async_write_ha_state
            )
        )

    @property
    def native_value(self) -> int:
        """Return the brightness."""
        return self._tester.brightness

    async def async_set_native_value(self, value: float) -> None:
        """Set the brightness, also of a running test."""
        await self._tester.async_set_brightness(round(value))


class FppShowBrightness(FppEntity[FppHardwareCoordinator], NumberEntity):
    """The level of the fpp-brightness plugin."""

    _attr_mode = NumberMode.SLIDER
    _attr_native_max_value = MAX_BRIGHTNESS
    _attr_native_min_value = 0
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_translation_key = "brightness"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.hardware, "brightness")
        self._entry = entry
        self._status = entry.runtime_data.status

    @property
    def available(self) -> bool:
        """Return whether the plugin answers."""
        return super().available and self.coordinator.data.brightness is not None

    @property
    def native_value(self) -> int | None:
        """Return the level."""
        return self.coordinator.data.brightness

    async def async_set_native_value(self, value: float) -> None:
        """Set the level."""
        await self._status.async_command(CMD_BRIGHTNESS, round(value))
        if not self.hass.data[DATA_LEVELS].is_shared(self._entry):
            self.hass.data[DATA_DAYLIGHT].async_by_hand(self._entry)
        # At once, so that nothing works with the old level
        self.coordinator.async_set_updated_data(
            replace(self.coordinator.data, brightness=round(value))
        )
        await self.coordinator.async_request_refresh()


class FppAllBrightness(FppEntity[FppHardwareCoordinator], NumberEntity):
    """The level of a player and its remotes, which keeps their differences."""

    _attr_mode = NumberMode.SLIDER
    _attr_native_max_value = MAX_BRIGHTNESS
    _attr_native_min_value = 0
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_translation_key = "brightness_all"

    def __init__(self, entry: FppConfigEntry, levels: LevelStore) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.hardware, "brightness_all")
        self._entry = entry
        self._levels = levels

    async def async_added_to_hass(self) -> None:
        """Follow the other controllers."""
        await super().async_added_to_hass()
        self.async_on_remove(self._levels.async_listen(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        """Return whether the player has the plugin."""
        return super().available and self.native_value is not None

    @property
    def native_value(self) -> int | None:
        """Return the level of the brightest one."""
        return self._levels.level(self._entry)

    async def async_set_native_value(self, value: float) -> None:
        """Make all of them brighter or darker."""
        self.hass.data[DATA_DAYLIGHT].async_by_hand(self._entry)
        await self._levels.async_set(self._entry, round(value))
