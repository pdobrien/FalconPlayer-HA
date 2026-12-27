"""Remembers what is plugged in where, because controllers are often off."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .coordinator import FppConfigEntry

SAVE_DELAY = 10


class WiringStore:
    """The ports of all controllers, also over restarts."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.wiring")
        self._known: dict[str, dict[str, Any]] = {}
        self._online: set[str] = set()
        self._listeners: list[Callable[[], None]] = []

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, wiring in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = wiring

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Keep up with a controller for as long as it is loaded."""
        system = entry.runtime_data.system
        key = entry.entry_id

        @callback
        def update() -> None:
            found = system.data.wiring
            wiring = {"board": found.board, "groups": found.groups}
            online = system.last_update_success
            if self._known.get(key) == wiring and online is (key in self._online):
                return
            if self._known.get(key) != wiring:
                self._known[key] = wiring
                self._save()
            if online:
                self._online.add(key)
            else:
                self._online.discard(key)
            self._tell()

        @callback
        def stop() -> None:
            remove()
            if key in self._online:
                self._online.remove(key)
                self._tell()

        remove = system.async_add_listener(update)
        update()
        return stop

    @callback
    def async_describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return a controller with its ports."""
        devices = dr.async_entries_for_config_entry(
            dr.async_get(self._hass), entry.entry_id
        )
        wiring = self._known.get(entry.entry_id)
        return {
            "device_id": devices[0].id if devices else None,
            "name": (devices and (devices[0].name_by_user or devices[0].name))
            or entry.title,
            "online": entry.entry_id in self._online,
            # Without groups, nobody has seen this controller on yet.
            "board": wiring["board"] if wiring else None,
            "groups": wiring["groups"] if wiring else None,
        }

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed."""
        if self._known.pop(entry.entry_id, None):
            self._save()
            self._tell()

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell a dashboard card about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _tell(self) -> None:
        for update in list(self._listeners):
            update()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: self._known, SAVE_DELAY)


DATA_WIRING: HassKey[WiringStore] = HassKey(f"{DOMAIN}_wiring")
