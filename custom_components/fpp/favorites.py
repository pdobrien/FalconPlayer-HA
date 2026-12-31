"""Counts the songs that visitors choose."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .coordinator import FppConfigEntry
from .history import DATA_HISTORIES
from .plugins import RemoteFalcon, name_song
from .psa import psas_of

SAVE_DELAY = 10
# After this long without requests, the next one starts a new season.
OFF_SEASON = timedelta(days=60)


class Favorites:
    """How often each sequence was chosen, today and this season."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        """Initialize."""
        data = data or {}
        # When the last one that was looked at went to FPP, on FPP's clock
        self.last: float | None = data.get("last")
        self.since: date | None = data.get("since") and date.fromisoformat(
            data["since"]
        )
        self.season: Counter[str] = Counter(data.get("season") or {})
        self._day: str | None = data.get("day")
        self._today: Counter[str] = Counter(data.get("today") or {})
        # Title and artist, because the tags are not always at hand
        self.names: dict[str, list[str | None]] = data.get("names") or {}

    def as_dict(self) -> dict[str, Any]:
        """Return what goes to disk."""
        return {
            "last": self.last,
            "since": self.since and self.since.isoformat(),
            "season": dict(self.season),
            "day": self._day,
            "today": dict(self._today),
            "names": self.names,
        }

    @property
    def today(self) -> Counter[str]:
        """Return the counts of today."""
        if self._day == dt_util.now().date().isoformat():
            return self._today
        return Counter()

    def start_season(self) -> None:
        """Forget what was counted so far."""
        self.season, self.since, self.names = Counter(), dt_util.now().date(), {}
        self._today = Counter()

    def add(self, sequence: str, at: datetime) -> None:
        """Count one."""
        if (
            self.since is None
            or self.last is None
            or at.timestamp() - self.last > OFF_SEASON.total_seconds()
        ):
            self.start_season()
        self.season[sequence] += 1
        self._today, self._day = self.today, dt_util.now().date().isoformat()
        self._today[sequence] += 1
        self.last = at.timestamp()


class FavoritesStore:
    """Keeps the counts of all players, also over restarts."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.favorites")
        self._known: dict[str, Favorites] = {}
        self._listeners: dict[str, list[Callable[[], None]]] = {}

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = Favorites(data)

    def get(self, entry: FppConfigEntry) -> Favorites:
        """Return the counts of a player."""
        return self._known.get(entry.entry_id) or Favorites()

    @callback
    def async_count(self, entry: FppConfigEntry, report: RemoteFalcon | None) -> None:
        """Count the last song that went to FPP, once."""
        if report is None:
            return
        song, found = report.queued, self._known.get(entry.entry_id)
        if found is None:
            found = self._known[entry.entry_id] = Favorites()
            # Nobody knows whether this one is from today or from last year.
            found.last = song.at.timestamp() if song else None
        elif song is None or (
            found.last is not None and song.at.timestamp() <= found.last
        ):
            return
        elif song.sequence in psas_of(entry) or f"{song.sequence}.fseq" in psas_of(
            entry
        ):
            found.last = song.at.timestamp()  # Remote Falcon has its own PSAs, too.
        else:
            found.add(song.sequence, song.at)
            name = name_song(entry, song.sequence)
            found.names[song.sequence] = [name.title, name.artist]
            histories = self._hass.data[DATA_HISTORIES]
            histories.get(entry).request(song.sequence, name.title, name.artist)
            histories.async_changed(entry)
        self._changed(entry)

    @callback
    def async_start_season(self, entry: FppConfigEntry) -> None:
        """Begin to count anew."""
        if found := self._known.get(entry.entry_id):
            found.start_season()
            self._changed(entry)

    @callback
    def _changed(self, entry: FppConfigEntry) -> None:
        self._save()
        for update in self._listeners.get(entry.entry_id, []):
            update()

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a player that was removed."""
        if self._known.pop(entry.entry_id, None):
            self._save()

    @callback
    def async_add_listener(
        self, entry: FppConfigEntry, update: Callable[[], None]
    ) -> CALLBACK_TYPE:
        """Tell an entity about changes."""
        listeners = self._listeners.setdefault(entry.entry_id, [])
        listeners.append(update)
        return lambda: listeners.remove(update)

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {key: found.as_dict() for key, found in self._known.items()},
            SAVE_DELAY,
        )


DATA_FAVORITES: HassKey[FavoritesStore] = HassKey(f"{DOMAIN}_favorites")
