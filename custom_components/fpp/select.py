"""Selects for the light test."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import FppConfigEntry, FppSystemCoordinator
from .entity import FppEntity
from .testing import PATTERNS

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selects."""
    async_add_entities([FppTestTarget(entry), FppTestPattern(entry)])


class FppTestSelect(FppEntity[FppSystemCoordinator], SelectEntity):
    """A setting of the light test."""

    def __init__(self, entry: FppConfigEntry, key: str) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, key)
        self._attr_translation_key = key
        self._tester = entry.runtime_data.tester

    async def async_added_to_hass(self) -> None:
        """Follow the tester."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._tester.signal, self.async_write_ha_state
            )
        )


class FppTestTarget(FppTestSelect):
    """Which lights to test: all, one port or one model."""

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, "test_lights")

    @property
    def options(self) -> list[str]:
        """Return the ports and models of this controller."""
        return list(self._tester.options())

    @property
    def current_option(self) -> str:
        """Return the choice."""
        return self._tester.target

    async def async_select_option(self, option: str) -> None:
        """Choose, and move a running test there."""
        await self._tester.async_set_target(option)


class FppTestPattern(FppTestSelect):
    """Which pattern to show."""

    _attr_options = list(PATTERNS)

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, "test_pattern")

    @property
    def current_option(self) -> str:
        """Return the choice."""
        return self._tester.pattern

    async def async_select_option(self, option: str) -> None:
        """Choose, and change a running test."""
        await self._tester.async_set_pattern(option)
