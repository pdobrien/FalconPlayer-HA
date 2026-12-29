"""Remembers the shows: what played, how often, and what went wrong.

The logs only go back a few days. This keeps a little about each show, so that
there is something to look back at, also after the season.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry

SAVE_DELAY = 60
# More than a year, for someone with a show every evening
MAX_SHOWS = 400
MAX_PROBLEMS = 50
# What is shorter was somebody trying something.
SHORTEST = timedelta(minutes=2).total_seconds()
# After this long without a show, the next one starts a new season.
OFF_SEASON = timedelta(days=60).total_seconds()
MOST_PLAYED = 20


@dataclass(slots=True)
class Show:
    """One show, from its first to its last song."""

    start: float
    name: str
    # None for as long as it goes on
    end: float | None = None
    # How often each song played, and how often because a visitor wanted it
    songs: dict[str, int] = field(default_factory=dict)
    requests: dict[str, int] = field(default_factory=dict)
    # What was wrong, since when, until when, and how many times
    problems: list[dict[str, Any]] = field(default_factory=list)
    # The last song, so that a restart of Home Assistant does not count it twice
    playing: str | None = None


def _add_problem(show: Show, key: str, text: str, at: float) -> dict[str, Any]:
    """Add a problem that is there from now on, maybe again."""
    for old in show.problems:
        if old["key"] == key:
            old["count"] += 1
            old["until"] = None
            return old
    new = {"key": key, "text": text, "at": at, "until": None, "count": 1}
    if len(show.problems) < MAX_PROBLEMS:
        show.problems.append(new)
    return new


def _line(title: str, artist: str | None) -> str:
    """Return a song as the logs have it."""
    return f"{title} by {artist}" if artist else title


def _key(file: str) -> str:
    """Return the same for a song, whoever tells about it."""
    return file.removesuffix(".fseq")


@dataclass(slots=True)
class History:
    """The shows of one player, the oldest first."""

    shows: list[Show] = field(default_factory=list)
    # Title and artist of each song, as they were the last time
    names: dict[str, list[str | None]] = field(default_factory=dict)
    # When someone began a new season
    reset: float | None = None

    @property
    def running(self) -> Show | None:
        """Return the show that goes on."""
        return self.shows[-1] if self.shows and self.shows[-1].end is None else None

    def begin(self, at: float, name: str) -> None:
        """Start a show."""
        self.end(at)
        self.shows.append(Show(at, name))
        del self.shows[:-MAX_SHOWS]

    def end(self, at: float) -> None:
        """End the show that goes on."""
        if not (show := self.running):
            return
        show.end = max(at, show.start)
        for problem in show.problems:
            problem["until"] = problem["until"] or show.end
        if show.end - show.start < SHORTEST:
            self.shows.pop()
        used = {song for show in self.shows for song in (*show.songs, *show.requests)}
        self.names = {key: name for key, name in self.names.items() if key in used}

    def play(self, file: str, title: str, artist: str | None) -> bool:
        """Tell what plays, as often as you like. Return whether that is new."""
        song = _key(file)
        if not (show := self.running):
            return False
        named = self._name(song, title, artist)
        if show.playing == song:
            return named
        show.playing = song
        show.songs[song] = show.songs.get(song, 0) + 1
        return True

    def request(self, file: str, title: str, artist: str | None) -> None:
        """Count a song that a visitor chose."""
        if show := self.running:
            song = _key(file)
            self._name(song, title, artist)
            show.requests[song] = show.requests.get(song, 0) + 1

    def _name(self, song: str, title: str, artist: str | None) -> bool:
        """Remember what to call a song. Return whether that is new."""
        name = [title, artist]
        if self.names.get(song) == name:
            return False
        self.names[song] = name
        # What was read from the logs only had this.
        line = _line(title, artist)
        if line != song and line in self.names:
            self.names[line] = name
        return True

    def happened(self, text: str, at: float, until: float = 0, count: int = 1) -> None:
        """Add something that went wrong once, or so many times until then."""
        if show := self.running:
            problem = _add_problem(show, text, text, at)
            problem["until"] = max(at, until)
            problem["count"] += count - 1

    def solved(self, text: str, at: float) -> None:
        """Tell when something was over, as far as the logs know."""
        for old in self.running.problems if self.running else ():
            if old["text"] == text:
                old["until"] = max(at, old["until"] or 0)

    def lasts(
        self,
        problems: dict[str, str],
        at: float,
        is_still_there: Callable[[str, Iterable[str]], bool],
    ) -> bool:
        """Compare with what is wrong right now. Return whether something is new."""
        if not (show := self.running):
            return False
        changed = False
        open_ones = {old["key"]: old for old in show.problems if old["until"] is None}
        for key, old in open_ones.items():
            if key not in problems and not is_still_there(key, problems):
                old["until"] = at
                changed = True
        for key, text in problems.items():
            if key not in open_ones and not is_still_there(key, open_ones):
                _add_problem(show, key, text, at)
                changed = True
        return changed

    # For the card

    def _songs(self, shows: Iterable[Show]) -> list[dict[str, Any]]:
        """Count the songs of shows. Files with the same title are one song."""
        played: Counter[tuple[str, str | None]] = Counter()
        wanted: Counter[tuple[str, str | None]] = Counter()
        for show in shows:
            for counter, songs in ((played, show.songs), (wanted, show.requests)):
                for song, count in songs.items():
                    title, artist = self.names.get(song) or (song, None)
                    counter[title or song, artist] += count
        names = sorted(
            {*played, *wanted},
            key=lambda name: (-played[name], -wanted[name], name[0].casefold()),
        )
        return [
            {
                "title": title,
                "artist": artist,
                "count": played[title, artist],
                "requests": wanted[title, artist],
            }
            for title, artist in names
        ]

    @property
    def season(self) -> list[Show]:
        """Return the shows since the last long break, or since a reset."""
        reset = self.reset or 0
        first = len(self.shows) - 1
        if first >= 0 and self.shows[first].start < reset:
            return []
        while first > 0:
            if self.shows[first - 1].start < reset:
                break
            before = self.shows[first - 1]
            if self.shows[first].start - (before.end or before.start) > OFF_SEASON:
                break
            first -= 1
        return self.shows[max(first, 0) :]

    def start_season(self, at: float) -> None:
        """Begin a new season. A show that goes on is the first one of it."""
        self.reset = show.start if (show := self.running) else at

    def describe(self, now: float) -> dict[str, Any]:
        """Return all shows in short, the newest first, and the season."""
        season = self.season
        return {
            "shows": [
                {
                    "start": show.start,
                    "end": show.end,
                    "name": show.name,
                    "songs": sum(show.songs.values()),
                    "requests": sum(show.requests.values()),
                    "problems": len(show.problems),
                }
                for show in reversed(self.shows)
            ],
            "season": {
                "since": season[0].start if season else self.reset,
                "shows": len(season),
                "seconds": sum((show.end or now) - show.start for show in season),
                "songs": sum(sum(show.songs.values()) for show in season),
                "requests": sum(sum(show.requests.values()) for show in season),
                "most": self._songs(season)[:MOST_PLAYED],
            },
        }

    def details(self, start: float) -> dict[str, Any] | None:
        """Return the songs and problems of one show."""
        for show in self.shows:
            if show.start == start:
                return {
                    "songs": self._songs([show]),
                    "problems": [
                        {name: item for name, item in problem.items() if name != "key"}
                        for problem in show.problems
                    ],
                }
        return None

    def as_dict(self) -> dict[str, Any]:
        """Return what goes to disk."""
        return {
            "shows": [asdict(show) for show in self.shows],
            "names": self.names,
            "reset": self.reset,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> History:
        """Read it back."""
        return cls(
            [Show(**show) for show in data["shows"]], data["names"], data.get("reset")
        )


class Histories:
    """Keeps them for all players."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.history")
        self._known: dict[str, History] = {}
        self._listeners: dict[str, list[Callable[[], None]]] = {}

    async def async_load(self) -> bool:
        """Read what is known. Return whether there was anything."""
        data = await self._store.async_load()
        for entry_id, history in (data or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = History.from_dict(history)
        return data is not None

    def get(self, entry: FppConfigEntry) -> History:
        """Return the shows of a player."""
        return self._known.setdefault(entry.entry_id, History())

    @callback
    def async_begin(self, known: dict[str, History]) -> None:
        """Take over what the logs know, the first time."""
        self._known = known
        self._save()

    @callback
    def async_listen(
        self, entry: FppConfigEntry, update: Callable[[], None]
    ) -> CALLBACK_TYPE:
        """Tell a dashboard card about changes."""
        listeners = self._listeners.setdefault(entry.entry_id, [])
        listeners.append(update)
        return lambda: listeners.remove(update)

    @callback
    def async_changed(self, entry: FppConfigEntry) -> None:
        """Write it down, and tell those who look at it."""
        self._save()
        for update in list(self._listeners.get(entry.entry_id, [])):
            update()

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a player that was removed."""
        if self._known.pop(entry.entry_id, None):
            self._save()

    @callback
    def _save(self) -> None:
        """Write it down soon."""
        self._store.async_delay_save(
            lambda: {key: known.as_dict() for key, known in self._known.items()},
            SAVE_DELAY,
        )


DATA_HISTORIES: HassKey[Histories] = HassKey(f"{DOMAIN}_histories")
