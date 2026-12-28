"""One brightness and one volume for a player and its remotes.

Each controller has its own level, and a command only changes the controller that
gets it. FPP and the fpp-brightness plugin remember the levels. People choose
whether the levels go together: not at all, with their differences, or as one.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .check import DATA_CHECKS
from .const import (
    CMD_BRIGHTNESS,
    CMD_VOLUME,
    CONF_LINK_BRIGHTNESS,
    CONF_LINK_VOLUME,
    DOMAIN,
    LINK_ABSOLUTE,
    LINK_OFF,
    LINK_RELATIVE,
    LOGGER,
    MAX_BRIGHTNESS,
)
from .coordinator import FppConfigEntry, FppCoordinator
from .entity import is_remote

SAVE_DELAY = 10
RETRY_DELAY = 10
RETRIES = 5
# With one level for all, a difference has to last this long, because an answer
# can still be from before a change. A controller that does not listen is told
# only so many times in a row, but again the next evening.
ALIGN_DELAY = 15
ALIGN_TRIES = 3
ALIGN_PAUSE = timedelta(minutes=10)


@dataclass(frozen=True, slots=True)
class Quantity:
    """What there is a level of."""

    key: str
    option: str
    usual: str
    command: str
    maximum: int
    field: str
    storage: str

    def coordinator(self, entry: FppConfigEntry) -> FppCoordinator[Any]:
        """Return what knows the level of a controller."""
        data = entry.runtime_data
        return data.status if self.field == "volume" else data.hardware

    def read(self, entry: FppConfigEntry) -> int | None:
        """Return the level of a controller, if it answers and has one."""
        coordinator = self.coordinator(entry)
        if not coordinator.last_update_success:
            return None
        level: int | None = getattr(coordinator.data, self.field)
        return level


BRIGHTNESS = Quantity(
    "brightness_all",
    CONF_LINK_BRIGHTNESS,
    LINK_RELATIVE,
    CMD_BRIGHTNESS,
    MAX_BRIGHTNESS,
    "brightness",
    f"{DOMAIN}.levels",
)
VOLUME = Quantity(
    "volume_all",
    CONF_LINK_VOLUME,
    LINK_OFF,
    CMD_VOLUME,
    100,
    "volume",
    f"{DOMAIN}.volumes",
)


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
    """Keeps the levels of one quantity together, also over restarts."""

    def __init__(self, hass: HomeAssistant, quantity: Quantity) -> None:
        """Initialize."""
        self._hass = hass
        self.quantity = quantity
        self._store: Store[dict[str, Any]] = Store(hass, 1, quantity.storage)
        self._known: dict[str, Levels] = {}
        # The controllers that are loaded, also while the rest is still setting up
        self._loaded: dict[str, FppConfigEntry] = {}
        self._listeners: list[Callable[[], None]] = []
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        # For one level for all: when to look again, and how often each was told
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._tries: dict[str, tuple[int, int, datetime]] = {}
        # Who wants to know when someone changes the level of all in another way
        self.on_by_hand: list[Callable[[FppConfigEntry], None]] = []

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
            if (level := self.quantity.read(entry)) is not None:
                found[entry.entry_id] = level
        return found

    def mode(self, player: FppConfigEntry) -> str:
        """Return how the levels go together."""
        mode: str = player.options.get(self.quantity.option, self.quantity.usual)
        return mode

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
        if self.mode(player) == LINK_ABSOLUTE:
            shares = dict.fromkeys(shares, 1.0)
            base = known.level or there.get(player.entry_id, base)
        # The highest one is what the level is about.
        top = max(shares.values(), default=0) or 1
        return Levels(
            base * top if any(there.values()) or known.level else 0,
            {key: share / top for key, share in shares.items()},
            {key: level for key, level in known.told.items() if key in group},
            {key: level for key, level in known.waiting.items() if key in group},
        )

    def count(self, player: FppConfigEntry) -> int:
        """Return how many controllers have a level, also of those that are off."""
        return sum(not self._has_none(key) for key in self._look(player).shares)

    def _has_none(self, key: str) -> bool:
        """Return whether a controller answers without a level any more."""
        entry = self._loaded.get(key)
        return (
            entry is not None
            and self.quantity.coordinator(entry).last_update_success
            and self.quantity.read(entry) is None
        )

    def is_shared(self, player: FppConfigEntry) -> bool:
        """Return whether there is more than one level to keep together."""
        return self.mode(player) != LINK_OFF and self.count(player) > 1

    def level(self, player: FppConfigEntry) -> int | None:
        """Return the level of the highest one."""
        if player.entry_id not in self._there(player):
            return None
        return min(round(self._look(player).level or 0), self.quantity.maximum)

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
        """Change all of them."""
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
        entry = self._loaded[entry_id]
        await entry.runtime_data.status.async_command(self.quantity.command, level)
        coordinator = self.quantity.coordinator(entry)
        coordinator.async_set_updated_data(
            replace(coordinator.data, **{self.quantity.field: level})
        )

    async def async_set_one(self, entry: FppConfigEntry, level: int) -> bool:
        """Change one controller. Return False when that is up to someone else.

        With one level for all, there is no such thing as changing one.
        """
        for player in self._players_of(entry):
            if self.mode(player) == LINK_ABSOLUTE and self.is_shared(player):
                for tell in self.on_by_hand:
                    tell(player)
                await self.async_set(player, level)
                return True
        return False

    def _players_of(self, entry: FppConfigEntry) -> list[FppConfigEntry]:
        """Return the players that a controller belongs to, or itself."""
        return [
            player
            for player in self._loaded.values()
            if not is_remote(player)
            and entry in self._hass.data[DATA_CHECKS].controllers(player)
        ]

    # One level for all

    def _tried(self, key: str, level: int) -> int:
        """Return how often a controller was just told to have this level."""
        before, tries, at = self._tries.get(key, (None, 0, None))
        if before != level or at is None or dt_util.utcnow() - at > ALIGN_PAUSE:
            return 0
        return tries

    def _strays(self, player: FppConfigEntry) -> tuple[int, bool, set[str]]:
        """Return the level for all, whether it is new, and who does not have it."""
        there = self._there(player)
        known = self._known.get(player.entry_id) or Levels()
        own = there[player.entry_id]
        told = known.told.get(player.entry_id)
        # What someone does on the player counts for all.
        new = known.level is None or (
            own != told and player.entry_id not in known.waiting
        )
        level = own if new else round(known.level or 0)
        return (
            level,
            new and known.level is not None,
            {
                key
                for key, now in there.items()
                if now != level
                and key not in known.waiting
                and self._tried(key, level) < ALIGN_TRIES
            },
        )

    @callback
    def _check_strays(self) -> None:
        """Look again in a moment when not all have the same level."""
        for player in list(self._loaded.values()):
            key = player.entry_id
            if (
                key in self._timers
                or is_remote(player)
                or self.mode(player) != LINK_ABSOLUTE
                or key not in self._there(player)
                or not any(self._strays(player)[1:])
            ):
                continue

            @callback
            def align(_: datetime, player: FppConfigEntry = player) -> None:
                self._timers.pop(player.entry_id, None)
                if player.entry_id in self._loaded:
                    player.async_create_task(self._hass, self._async_align(player))

            self._timers[key] = async_call_later(self._hass, ALIGN_DELAY, align)

    async def _async_align(self, player: FppConfigEntry) -> None:
        if self.mode(player) != LINK_ABSOLUTE or player.entry_id not in self._there(
            player
        ):
            return
        level, new, strays = self._strays(player)
        if not new and not strays:
            return
        for key in strays:
            tries = self._tried(key, level) + 1
            self._tries[key] = (level, tries, dt_util.utcnow())
        if new:
            for tell in self.on_by_hand:
                tell(player)
        try:
            await self.async_set(player, level)
        except HomeAssistantError as err:
            LOGGER.debug("Could not set all levels of %s: %s", player.title, err)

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
        coordinator = self.quantity.coordinator(entry)
        shown: int | None = -1

        @callback
        def update() -> None:
            nonlocal shown
            now = self.quantity.read(entry)
            if now == shown:
                return
            shown = now
            self._notify()
            self._check_strays()
            if now is not None and any(
                entry.entry_id in known.waiting for known in self._known.values()
            ):
                entry.async_create_background_task(
                    self._hass, self._async_catch_up(entry), f"fpp level {entry.title}"
                )

        self._loaded[entry.entry_id] = entry
        remove = coordinator.async_add_listener(update)
        update()

        @callback
        def stop() -> None:
            remove()
            if cancel := self._timers.pop(entry.entry_id, None):
                cancel()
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
DATA_VOLUMES: HassKey[LevelStore] = HassKey(f"{DOMAIN}_volumes")
