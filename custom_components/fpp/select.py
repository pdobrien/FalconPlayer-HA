"""Selects for the light test, and for devices such as a snow machine."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import (
    FppConfigEntry,
    FppStatusCoordinator,
    FppSystemCoordinator,
)
from .effects import DATA_EFFECTS, Effect, effects_of
from .entity import FppEntity, async_add_as_found
from .testing import PATTERNS

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selects."""
    async_add_entities([FppTestTarget(entry), FppTestPattern(entry)])
    async_add_as_found(
        entry,
        entry.runtime_data.status,
        async_add_entities,
        lambda: [effect.key for effect in effects_of(entry)],
        lambda key: [FppEffectMode(entry, key)],
    )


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


class FppEffectMode(FppEntity[FppStatusCoordinator], SelectEntity):
    """Whether a device follows the show or stays off."""

    _attr_options = ["show", "off"]
    _attr_translation_key = "effect"

    def __init__(self, entry: FppConfigEntry, key: str) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.status, f"effect_{key}")
        self._entry, self._key = entry, key

    async def async_added_to_hass(self) -> None:
        """Follow what people want."""
        await super().async_added_to_hass()
        effects = self.hass.data[DATA_EFFECTS]
        self.async_on_remove(effects.async_listen(self.async_write_ha_state))

    @property
    def _effect(self) -> Effect | None:
        """Return the device. It may be removed at any moment."""
        return next((e for e in effects_of(self._entry) if e.key == self._key), None)

    @property
    def name(self) -> str | None:
        """Return what people call it."""
        return self._effect.name if self._effect else None

    @property
    def current_option(self) -> str:
        """Return the choice."""
        wish = self.hass.data[DATA_EFFECTS].wish(self._entry, self._key)
        return "off" if wish.off else "show"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return whether it runs for some minutes now."""
        effects = self.hass.data[DATA_EFFECTS]
        until = effects.wish(self._entry, self._key).until
        running = effects.running(self._entry, self._key)
        return {
            "running": running,
            "runs_until": dt_util.utc_from_timestamp(until)
            if running and until
            else None,
            "waiting": bool(self._effect)
            and effects.waiting(self._entry, self._effect),
        }

    async def async_select_option(self, option: str) -> None:
        """Keep it off, or let it follow the show."""
        effects = self.hass.data[DATA_EFFECTS]
        await effects.async_set_off(self._entry, self._key, option == "off")
