"""Notices when a port draws less than usual.

A string that is partly dark still plays the show, and on a large display that
is easy to miss. Its port draws less, but how much a port draws depends on what
plays. So learn that for each song, and compare.

Any single song can be off by a lot: the controllers only measure now and then,
and a song blinks. The middle of the last songs is steady. In three evenings of
a real show with twelve ports, it never was below 0.77 of the usual, while a
port with half of its lights would have been found after an hour or so.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FppPort
from .check import DATA_CHECKS
from .const import DOMAIN, STATE_PLAYING
from .coordinator import FppConfigEntry
from .entity import is_remote
from .journal import DATA_JOURNALS
from .logs import FPP
from .relay import is_there
from .wiring import DATA_WIRING

SAVE_DELAY = 60
TICK = timedelta(seconds=10)
# The first seconds still show the song before.
SETTLE = 5
# Compare a song with so many samples, if this part of it was seen,
SAMPLES = 8
PART = 0.8
# after it was learned this many times. More weigh less and less, up to here.
LEARNED = 2
MOST = 10
# Less than this many milliamps says nothing.
SMALL = 50
# With all lights dimmed, all ports draw less. It takes this many to tell.
PORTS = 4
# Look at the middle of this many songs. Below the first number, something is
# wrong, and above the second one, it is fine again.
SONGS = 9
LOW, FINE = 0.7, 0.85
# Measured less often than this, a song says too little.
SLOWEST = timedelta(seconds=20)
# Forget the songs that were not played for longest.
MAX_SONGS = 300

type Means = dict[str, float]


@dataclass(slots=True)
class Usual:
    """What the ports of one controller usually draw."""

    # Milliamps and the number of plays, by song and port
    songs: dict[str, dict[str, list[float]]] = field(default_factory=dict)
    # The last songs of each port, compared with the usual
    last: dict[str, list[float]] = field(default_factory=dict)
    # The ports that draw less, and how much of the usual that is
    low: dict[str, float] = field(default_factory=dict)
    # What is plugged in there. When that changes, it is another port.
    wired: dict[str, str] = field(default_factory=dict)

    def add(self, song: str, drawn: Means) -> list[str]:
        """Compare a song with before, then learn. Return which ports are low now."""
        known = self.songs.pop(song, {})
        self.songs[song] = known  # the one that was played last
        while len(self.songs) > MAX_SONGS:
            del self.songs[next(iter(self.songs))]
        parts = {
            port: amps / known[port][0]
            for port, amps in drawn.items()
            if port in known and known[port][1] >= LEARNED and known[port][0] >= SMALL
        }
        new = []
        if len(parts) >= PORTS and (dimmed := median(parts.values())) > 0:
            for port, part in parts.items():
                last = self.last.setdefault(port, [])
                last.append(part / dimmed)
                del last[:-SONGS]
                middle = median(last)
                if port in self.low:
                    if middle >= FINE:
                        del self.low[port]
                    else:
                        self.low[port] = middle
                elif len(last) == SONGS and middle < LOW:
                    self.low[port] = middle
                    new.append(port)
        for port, amps in drawn.items():
            if port in self.low:
                continue  # Do not get used to it.
            usual, times = known.get(port, (0.0, 0))
            times = min(times + 1, MOST)
            known[port] = [usual + (amps - usual) / times, times]
        return new

    def forget(self, port: str) -> None:
        """Learn a port anew."""
        for known in self.songs.values():
            known.pop(port, None)
        self.last.pop(port, None)
        self.low.pop(port, None)


@dataclass(slots=True)
class Play:
    """A song that plays now."""

    song: str | None = None
    since: float = 0
    # Whether it was there from its beginning
    whole: bool = False
    length: float | None = None
    elapsed: int = 0
    count: int = 0
    total: dict[str, int] = field(default_factory=dict)
    left_out: set[str] = field(default_factory=set)


class UsualCurrents:
    """Learns and compares for all controllers that measure their ports."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.currents")
        self._known: dict[str, Usual] = {}

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = Usual(**data)

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed."""
        if self._known.pop(entry.entry_id, None):
            self._save()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {key: asdict(known) for key, known in self._known.items()},
            SAVE_DELAY,
        )

    # Following a controller

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Learn for as long as a controller is loaded."""
        play = Play()

        @callback
        def look(_: datetime | None = None) -> None:
            nonlocal play
            play = self._look(entry, play)

        stops: list[Callable[[], None]] = [
            entry.runtime_data.status.async_add_listener(look),
            async_track_time_interval(self._hass, look, TICK),
        ]

        @callback
        def stop() -> None:
            for each in stops:
                each()

        return stop

    @callback
    def _look(self, entry: FppConfigEntry, play: Play) -> Play:
        """Follow what plays, and measure now and then."""
        data = entry.runtime_data
        hardware, status = data.hardware, data.status.data
        now = dt_util.utcnow().timestamp()
        there = is_there(entry) and hardware.last_update_success
        song = None
        if there and status.state == STATE_PLAYING and not status.testing:
            song = status.sequence
        elapsed = status.elapsed or 0
        if song != play.song or elapsed < play.elapsed - SETTLE:  # or once more
            if there:
                self._finish(entry, play, now)
            # After a gap, nobody knows how much of it is over.
            begun = status.elapsed is not None and elapsed <= 2 * SETTLE
            play = Play(song, now, begun, elapsed + (status.remaining or 0))
        play.elapsed = elapsed
        if (
            not song
            or now - play.since < max(SETTLE, play.count * TICK.total_seconds())
            or not (interval := hardware.update_interval)
            or interval > SLOWEST
        ):
            return play
        ports = self._ports(entry)
        if not ports:
            return play
        play.count += 1
        play.left_out |= self._hass.data[DATA_WIRING].ports_off(entry)
        for name, port in ports.items():
            if port.enabled is False or port.fuse_ok is False:
                play.left_out.add(name)
            play.total[name] = play.total.get(name, 0) + (port.milliamps or 0)
        return play

    @callback
    def _ports(self, entry: FppConfigEntry) -> dict[str, FppPort]:
        """Return the ports that are used and measured."""
        wiring = self._hass.data[DATA_WIRING]
        return {
            port["name"]: measured
            for port in wiring.async_ports(entry)
            if (measured := wiring.async_measured(entry, port["name"]))
            and measured.milliamps is not None
        }

    @callback
    def _finish(self, entry: FppConfigEntry, play: Play, now: float) -> None:
        if not play.song or not play.whole or play.count < SAMPLES:
            return
        if play.length and now - play.since < PART * play.length:
            return  # Someone went on to the next one.
        usual = self._known.setdefault(entry.entry_id, Usual())
        before = dict(usual.low)
        self._compare_wiring(entry, usual)
        new = usual.add(
            play.song,
            {
                name: total / play.count
                for name, total in play.total.items()
                if name not in play.left_out
            },
        )
        self._save()
        for text in self._describe(entry, new):
            for player in self._players(entry):
                self._hass.data[DATA_JOURNALS].async_add(player, FPP, True, text)
        if usual.low != before:
            self._hass.data[DATA_WIRING].async_tell()

    @callback
    def _compare_wiring(self, entry: FppConfigEntry, usual: Usual) -> None:
        """Begin again with ports that have something else plugged in."""
        for port in self._hass.data[DATA_WIRING].async_ports(entry):
            name, now = (
                port["name"],
                repr([(prop["name"], prop["pixels"]) for prop in port["props"]]),
            )
            if usual.wired.get(name, now) != now:
                usual.forget(name)
            usual.wired[name] = now

    def _players(self, entry: FppConfigEntry) -> list[FppConfigEntry]:
        """Return the players whose shows a controller is a part of."""
        checks = self._hass.data[DATA_CHECKS]
        entries: list[FppConfigEntry] = self._hass.config_entries.async_entries(DOMAIN)
        return [
            other
            for other in entries
            if other.state is ConfigEntryState.LOADED
            and not is_remote(other)
            and entry in checks.controllers(other)
        ]

    # What there is to tell

    def low(self, entry: FppConfigEntry) -> dict[str, int]:
        """Return the ports that draw less, and how many percent."""
        usual = self._known.get(entry.entry_id)
        return {
            name: round((1 - part) * 100)
            for name, part in (usual.low if usual else {}).items()
        }

    def describe(self, entry: FppConfigEntry) -> dict[str, Any] | None:
        """Return what is needed to find out why it did or did not notice."""
        if not (usual := self._known.get(entry.entry_id)):
            return None
        return {"songs": len(usual.songs), "last": usual.last, "low": usual.low}

    @callback
    def async_notes(self, entry: FppConfigEntry) -> list[str]:
        """Return what is worth a look before the next show."""
        return self._describe(entry, self.low(entry))

    @callback
    def _describe(self, entry: FppConfigEntry, names: Collection[str]) -> list[str]:
        low = self.low(entry)
        found = []
        for port in self._hass.data[DATA_WIRING].async_ports(entry):
            if port["name"] in names and (percent := low.get(port["name"])):
                props = [prop["name"] for prop in port["props"] if prop["name"]]
                about = f" ({', '.join(dict.fromkeys(props))})" if props else ""
                found.append(
                    f"Port {port['name']} of {entry.title}{about} draws {percent}% "
                    "less than usual"
                )
        return found

    @callback
    def async_start_season(self, player: FppConfigEntry) -> None:
        """Learn everything anew, for a player and the controllers that follow it."""
        for entry in self._hass.data[DATA_CHECKS].controllers(player):
            self._known.pop(entry.entry_id, None)
        self._save()
        self._hass.data[DATA_WIRING].async_tell()

    @callback
    def async_reset(self, entry: FppConfigEntry, name: str) -> None:
        """Take what a port draws from now on for the usual."""
        if usual := self._known.get(entry.entry_id):
            usual.forget(name)
            self._save()
            self._hass.data[DATA_WIRING].async_tell()


DATA_USUAL: HassKey[UsualCurrents] = HassKey(f"{DOMAIN}_usual")
