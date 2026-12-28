"""Numbers: brightness of the test, and brightness and volume of the show."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CMD_BRIGHTNESS, LINK_OFF, MAX_BRIGHTNESS
from .coordinator import (
    FppConfigEntry,
    FppCoordinator,
    FppHardwareCoordinator,
    FppStatusCoordinator,
)
from .daylight import DATA_DAYLIGHT
from .entity import FppEntity, async_add_as_found, async_remove_entities, is_remote
from .levels import BRIGHTNESS, DATA_LEVELS, DATA_VOLUMES, LevelStore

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
    for store in (hass.data[DATA_LEVELS], hass.data[DATA_VOLUMES]):
        if is_remote(entry) or store.mode(entry) == LINK_OFF:
            async_remove_entities(hass, entry, Platform.NUMBER, [store.quantity.key])
        else:
            _async_add_shared(entry, store, async_add_entities)


@callback
def _async_add_shared(
    entry: FppConfigEntry,
    store: LevelStore,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the level for all, once there is another controller to share it with."""
    added = False

    @callback
    def add() -> None:
        nonlocal added
        if not added and store.is_shared(entry):
            added = True
            async_add_entities([FppLevelOfAll(entry, store)])

    add()
    entry.async_on_unload(store.async_listen(add))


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
        levels = self.hass.data[DATA_LEVELS]
        if await levels.async_set_one(self._entry, round(value)):
            return
        await self._status.async_command(CMD_BRIGHTNESS, round(value))
        if not self.hass.data[DATA_LEVELS].is_shared(self._entry):
            self.hass.data[DATA_DAYLIGHT].async_by_hand(self._entry)
        # At once, so that nothing works with the old level
        self.coordinator.async_set_updated_data(
            replace(self.coordinator.data, brightness=round(value))
        )
        await self.coordinator.async_request_refresh()


class FppLevelOfAll(FppEntity[FppCoordinator[Any]], NumberEntity):
    """The brightness or volume of a player and its remotes together."""

    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = 0
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, entry: FppConfigEntry, levels: LevelStore) -> None:
        """Initialize."""
        quantity = levels.quantity
        super().__init__(entry, quantity.coordinator(entry), quantity.key)
        self._attr_translation_key = quantity.key
        self._attr_native_max_value = quantity.maximum
        self._attr_extra_state_attributes = {"link": levels.mode(entry)}
        self._entry = entry
        self._levels = levels

    async def async_added_to_hass(self) -> None:
        """Follow the other controllers."""
        await super().async_added_to_hass()
        self.async_on_remove(self._levels.async_listen(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        """Return whether the player has a level."""
        return super().available and self.native_value is not None

    @property
    def native_value(self) -> int | None:
        """Return the level of the highest one."""
        return self._levels.level(self._entry)

    async def async_set_native_value(self, value: float) -> None:
        """Change all of them."""
        if self._levels.quantity is BRIGHTNESS:
            self.hass.data[DATA_DAYLIGHT].async_by_hand(self._entry)
        await self._levels.async_set(self._entry, round(value))
