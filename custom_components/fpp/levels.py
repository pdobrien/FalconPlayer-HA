"""One brightness for a player and its remotes, which keeps their differences.

The fpp-brightness plugin has a level for each controller. The command for it
only changes the controller that gets it, and the plugin remembers the level.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

from .check import DATA_CHECKS
from .const import CMD_BRIGHTNESS, DOMAIN, LOGGER, MAX_BRIGHTNESS
from .coordinator import FppConfigEntry

SAVE_DELAY = 10
RETRY_DELAY = 10
RETRIES = 5


@dataclass
class Levels:
    """What is known about a player and its remotes, by config entry."""

    # What someone chose for all of them
    level: float | None = None
    # How bright each one is compared to that, from 0 to 1. This outlasts a
    # level of 0, and rounding.
    shares: dict[str, float] = field(default_factory=dict)
    # What each one was told, to notice when someone changes one by itself
    told: dict[str, int] = field(default_factory=dict)
    # Those that could not be reached, and still have to be told
    waiting: dict[str, int] = field(default_factory=dict)


class LevelStore:
    """Keeps the levels together, also over restarts."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.levels")
        self._known: dict[str, Levels] = {}
        # The controllers that are loaded, also while the rest is still setting up
        self._loaded: dict[str, FppConfigEntry] = {}
        self._listeners: list[Callable[[], None]] = []
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = Levels(**data)

    def _there(self, player: FppConfigEntry) -> dict[str, int]:
        """Return the levels of the controllers that answer and have the plugin."""
        found: dict[str, int] = {}
        for entry in self._hass.data[DATA_CHECKS].controllers(player):
            if entry.entry_id not in self._loaded:
                continue
            hardware = entry.runtime_data.hardware
            if hardware.last_update_success and hardware.data.brightness is not None:
                found[entry.entry_id] = hardware.data.brightness
        return found

    def _look(self, player: FppConfigEntry) -> Levels:
        """Return the levels as they are now, with what people changed."""
        known = self._known.get(player.entry_id) or Levels()
        there = self._there(player)
        group = {
            entry.entry_id for entry in self._hass.data[DATA_CHECKS].controllers(player)
        }
        base = known.level or max(there.values(), default=0)
        shares = {key: share for key, share in known.shares.items() if key in group}
        for key, level in there.items():
            if key in known.waiting:
                continue  # It does not know yet.
            if key not in shares and known.level:
                # A new one does not change what someone chose for the others.
                shares[key] = min(level / base, 1)
            elif key not in shares or level != known.told.get(key):
                shares[key] = level / base if base else shares.get(key, 1)
        # The brightest one is what the level is about.
        top = max(shares.values(), default=0) or 1
        return Levels(
            base * top if any(there.values()) or known.level else 0,
            {key: share / top for key, share in shares.items()},
            {key: level for key, level in known.told.items() if key in group},
            {key: level for key, level in known.waiting.items() if key in group},
        )

    def is_shared(self, player: FppConfigEntry) -> bool:
        """Return whether there is more than one level to keep together."""
        return len(self._look(player).shares) > 1

    def level(self, player: FppConfigEntry) -> int | None:
        """Return the level of the brightest one."""
        if player.entry_id not in self._there(player):
            return None
        return min(round(self._look(player).level or 0), MAX_BRIGHTNESS)

    def is_changed(self, player: FppConfigEntry) -> bool:
        """Return whether none of them has the level that it was told.

        When only some differ, someone changed the difference between them.
        """
        if (known := self._known.get(player.entry_id)) is None:
            return False
        levels = [
            level != known.told.get(key)
            for key, level in self._there(player).items()
            if key in known.told and key not in known.waiting
        ]
        return bool(levels) and all(levels)

    async def async_set(self, player: FppConfigEntry, level: int) -> None:
        """Make all of them brighter or darker."""
        async with self._locks[player.entry_id]:
            known = self._look(player)
            known.level = level
            there = self._there(player)
            targets = {
                # What is lit stays lit.
                key: max(round(share * level), 1 if share and level else 0)
                for key, share in known.shares.items()
            }
            known.told = dict(targets)
            known.waiting = {
                key: target for key, target in targets.items() if key not in there
            }
            results = await asyncio.gather(
                *(self._async_tell(key, targets[key]) for key in there),
                return_exceptions=True,
            )
            error: BaseException | None = None
            for key, result in zip(there, results, strict=True):
                if result is None:
                    continue
                if not isinstance(result, HomeAssistantError):
                    raise result
                known.waiting[key] = targets[key]
                if key == player.entry_id:
                    error = result
            self._known[player.entry_id] = known
            self._save()
            self._notify()
            if error:
                # The remotes are fine, but someone should know.
                raise error

    async def _async_tell(self, entry_id: str, level: int) -> None:
        """Set the level of one controller."""
        if entry_id not in self._loaded:
            raise HomeAssistantError("not loaded")
        data = self._loaded[entry_id].runtime_data
        await data.status.async_command(CMD_BRIGHTNESS, level)
        data.hardware.async_set_updated_data(
            replace(data.hardware.data, brightness=level)
        )

    async def _async_catch_up(self, entry: FppConfigEntry) -> None:
        """Tell a controller that was away what the others got."""
        for attempt in range(RETRIES):
            if attempt:
                await asyncio.sleep(RETRY_DELAY)
            for player_id, known in list(self._known.items()):
                async with self._locks[player_id]:
                    # Someone may have chosen another level in the meantime.
                    known = self._known.get(player_id, known)
                    level = known.waiting.get(entry.entry_id)
                    if level is None:
                        continue
                    try:
                        await self._async_tell(entry.entry_id, level)
                    except HomeAssistantError as err:
                        LOGGER.debug(
                            "Could not set %s to %s: %s", entry.title, level, err
                        )
                        break
                    known.waiting.pop(entry.entry_id, None)
                    self._save()
                    self._notify()
            else:
                return

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Keep up with a controller for as long as it is loaded."""
        hardware = entry.runtime_data.hardware
        shown: Any = None

        @callback
        def update() -> None:
            nonlocal shown
            now = (hardware.last_update_success, hardware.data.brightness)
            if now == shown:
                return
            shown = now
            self._notify()
            if all(item is not None and item is not False for item in now) and any(
                entry.entry_id in known.waiting for known in self._known.values()
            ):
                entry.async_create_background_task(
                    self._hass, self._async_catch_up(entry), f"fpp level {entry.title}"
                )

        self._loaded[entry.entry_id] = entry
        remove = hardware.async_add_listener(update)
        update()

        @callback
        def stop() -> None:
            remove()
            self._loaded.pop(entry.entry_id, None)
            self._notify()

        return stop

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed."""
        self._known.pop(entry.entry_id, None)
        for known in self._known.values():
            for kind in (known.shares, known.told, known.waiting):
                kind.pop(entry.entry_id, None)
        self._save()

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell an entity about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {key: asdict(known) for key, known in self._known.items()},
            SAVE_DELAY,
        )


DATA_LEVELS: HassKey[LevelStore] = HassKey(f"{DOMAIN}_levels")
