"""Keeps what happened during the shows.

Many people turn their controllers off after a show, and then their logs are out
of reach. So collect what matters while they run, and keep it for a few days.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
import re
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FppError
from .check import (
    DATA_CHECKS,
    Known,
    controller_problems,
    falcon_lost,
    is_there,
    without_minutes,
)
from .const import (
    ACTIVE_STATES,
    DOMAIN,
    LOGGER,
    STATE_PAUSED,
    STATE_PLAYING,
    STILL_STARTING,
)
from .coordinator import FppConfigEntry
from .daylight import STEP
from .history import DATA_HISTORIES, Histories, History
from .logs import FILES, FPP, REMOTE_FALCON, parse_log
from .plugins import SongName, name_song
from .psa import playing_psa, psas_of
from .relay import is_still_there
from .watch import out_of_step

_BRIGHTNESS = re.compile(r"Command: Brightness \((\d+)\)")

KEEP = timedelta(days=3)
MAX_EVENTS = 1500
SAVE_DELAY = 60

TICK = timedelta(seconds=15)
# How often to read the logs: during a show, and the rest of the time. While
# someone looks at them, it is at each tick.
INTERVALS = (timedelta(minutes=1), timedelta(minutes=5))

# The same problem within this time is one line, with how often it was.
SAME = timedelta(minutes=10).total_seconds()
# FPP is idle for a moment between two playlists.
ENDED = timedelta(minutes=1).total_seconds()
# After this long without a sign of it, a show is another one.
OTHER_SHOW = timedelta(minutes=30).total_seconds()
# The check and the start of the controllers belong to the show, too.
BEFORE = timedelta(minutes=30).total_seconds()

STARTED, ENDED_TEXT = "Show started", "Show ended"
PLAYING, SOLVED = "Playing ", "No longer: "

DATA_JOURNALS: HassKey[Journals] = HassKey(f"{DOMAIN}_journals")


@dataclass(slots=True)
class Happening:
    """One line, for once or for many times the same."""

    at: float
    until: float
    controller: str
    source: str
    problem: bool
    text: str
    count: int = 1
    id: int = 0


@dataclass(slots=True)
class Journal:
    """What happened to one player and the controllers that follow it."""

    happenings: list[Happening] = field(default_factory=list)
    # When the current or last show started, if that was seen
    started: float | None = None
    running: bool = False
    # The last sign of a show
    seen: float | None = None
    _last_id: int = 0

    def add(self, new: Happening, always: bool = False) -> Happening | None:
        """Add something, unless it is known. Return what changed."""
        latest = None
        for old in reversed(self.happenings):
            if (old.controller, old.source) != (new.controller, new.source):
                continue
            latest = latest or old
            if old.text != new.text or always:
                continue
            if old.at <= new.at <= old.until:
                return None  # read before
            if 0 < new.at - old.until <= SAME and (old.problem or old is latest):
                old.until = new.until
                old.count += 1
                return old
        self._last_id += 1
        new.id = self._last_id
        self.happenings.append(new)
        return new

    def prune(self, now: float) -> None:
        """Forget what is old."""
        oldest = now - KEEP.total_seconds()
        if len(self.happenings) > MAX_EVENTS or any(
            item.until < oldest for item in self.happenings
        ):
            kept = [item for item in self.happenings if item.until >= oldest]
            self.happenings = sorted(kept, key=lambda item: item.at)[-MAX_EVENTS:]

    def as_dict(self) -> dict[str, Any]:
        """Return what goes to disk."""
        return {
            "happenings": [
                {key: value for key, value in asdict(item).items() if key != "id"}
                for item in self.happenings
            ],
            "started": self.started,
            "running": self.running,
            "seen": self.seen,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Journal:
        """Read it back."""
        found = cls(started=data["started"], running=data["running"], seen=data["seen"])
        for number, item in enumerate(data["happenings"], 1):
            found.happenings.append(Happening(**item, id=number))
        found._last_id = len(found.happenings)
        return found


@dataclass(slots=True)
class Following:
    """What to remember of a player that is loaded, until it is no longer."""

    entry: FppConfigEntry
    idle_since: float | None = None
    song: tuple[str, Happening] | None = None
    problems: dict[str, str] = field(default_factory=dict)
    collected: datetime | None = None
    collecting: bool = False
    # The size and the last line of each log, by controller and name
    places: dict[tuple[str, str], tuple[int, str]] = field(default_factory=dict)
    # The last brightness that each controller was told
    levels: dict[str, int] = field(default_factory=dict)

    def is_small_step(self, controller: str, text: str) -> bool:
        """Return whether this only dims a bit further, as every half a minute."""
        if not (match := _BRIGHTNESS.fullmatch(text)):
            return False
        level = int(match[1])
        last = self.levels.get(controller)
        self.levels[controller] = level
        return last is not None and abs(level - last) <= STEP


type Listener = Callable[[Journal, list[Happening]], None]


class Journals:
    """Collects for all players."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.logs")
        self._known: dict[str, Journal] = {}
        self._following: dict[str, Following] = {}
        self._listeners: dict[str, list[Listener]] = {}

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = Journal.from_dict(data)

    @property
    def known(self) -> dict[str, Journal]:
        """Return all of them, by the ID of the player."""
        return self._known

    def get(self, entry: FppConfigEntry) -> Journal:
        """Return what is known of a player."""
        return self._known.setdefault(entry.entry_id, Journal())

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a player that was removed."""
        if self._known.pop(entry.entry_id, None):
            self._save()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {key: journal.as_dict() for key, journal in self._known.items()},
            SAVE_DELAY,
        )

    @callback
    def async_listen(self, entry: FppConfigEntry, listener: Listener) -> CALLBACK_TYPE:
        """Tell about changes, and look more often as long as someone wants that."""
        listeners = self._listeners.setdefault(entry.entry_id, [])
        listeners.append(listener)
        self._async_collect_if_due(entry.entry_id)
        return lambda: listeners.remove(listener)

    @callback
    def async_add(
        self,
        entry: FppConfigEntry,
        source: str,
        problem: bool,
        text: str,
        at: float | None = None,
        always: bool = False,
    ) -> Happening | None:
        """Add something that Home Assistant noticed itself."""
        at = at or dt_util.utcnow().timestamp()
        if problem:
            self._history(entry).happened(text, at)
            self._histories.async_changed(entry)
        return self._add(entry, source, problem, text, at, always)

    @callback
    def _add(
        self,
        entry: FppConfigEntry,
        source: str,
        problem: bool,
        text: str,
        at: float,
        always: bool = False,
    ) -> Happening | None:
        new = Happening(at, at, "", source, problem, text)
        changed = self.get(entry).add(new, always)
        if changed:
            self._changed(entry.entry_id, [changed])
        return changed

    @callback
    def _changed(self, entry_id: str, changed: list[Happening]) -> None:
        journal = self._known[entry_id]
        journal.prune(dt_util.utcnow().timestamp())
        self._save()
        for listener in list(self._listeners.get(entry_id, [])):
            listener(journal, changed)

    # The history of the shows

    @property
    def _histories(self) -> Histories:
        return self._hass.data[DATA_HISTORIES]

    def _history(self, entry: FppConfigEntry) -> History:
        return self._histories.get(entry)

    @callback
    def async_settle(self, entry: FppConfigEntry) -> None:
        """End a show without a sign of it for a long time."""
        journal = self.get(entry)
        if (
            journal.running
            and journal.seen
            and dt_util.utcnow().timestamp() - journal.seen > OTHER_SHOW
        ):
            journal.running = False
            self._history(entry).end(journal.seen)
            self._histories.async_changed(entry)

    # Following a player

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Follow the shows of a player."""
        following = self._following[entry.entry_id] = Following(entry)

        @callback
        def look() -> None:
            self._look(following)

        @callback
        def tick(_: datetime) -> None:
            self._look(following)
            self._async_collect_if_due(entry.entry_id)

        stops = [
            entry.runtime_data.status.async_add_listener(look),
            async_track_time_interval(self._hass, tick, TICK),
        ]

        @callback
        def stop() -> None:
            for each in stops:
                each()
            self._following.pop(entry.entry_id, None)

        return stop

    @callback
    def _look(self, following: Following) -> None:
        """Compare the player with the last time."""
        entry = following.entry
        self.async_settle(entry)
        journal, history = self.get(entry), self._history(entry)
        now = dt_util.utcnow().timestamp()
        there = is_there(entry)
        if there:
            status = entry.runtime_data.status.data
            if status.state in ACTIVE_STATES or status.state == STATE_PAUSED:
                self._show_goes_on(following, journal, now)
            elif journal.running:
                following.idle_since = following.idle_since or now
                if now - following.idle_since >= ENDED:
                    journal.running = False
                    self._add(entry, FPP, False, ENDED_TEXT, following.idle_since, True)
                    history.end(following.idle_since)
                    self._histories.async_changed(entry)

        busy = journal.running or self._hass.data[DATA_CHECKS].is_busy(entry)
        problems = self._problems(entry, there) if busy else {}
        if busy:
            for key, text in problems.items():
                if key not in following.problems:
                    self._add(entry, _source(text), True, text, now)
            for key, text in following.problems.items():
                if key not in problems and not is_still_there(key, problems):
                    self._add(entry, _source(text), False, f"{SOLVED}{text}", now)
            if history.lasts(problems, now, is_still_there):
                self._histories.async_changed(entry)
        following.problems = problems

    @callback
    def _show_goes_on(self, following: Following, journal: Journal, now: float) -> None:
        entry = following.entry
        status = entry.runtime_data.status.data
        history = self._history(entry)
        first_time = journal.seen is None
        name = (status.playlist or "").removesuffix(".fseq")
        if not history.running:
            history.begin(now, name)
            self._histories.async_changed(entry)
        if not journal.running:
            journal.running = True
            # The first time, it may have been going on for hours.
            if not first_time:
                journal.started = now
                self._add(
                    entry,
                    FPP,
                    False,
                    f"{STARTED}: {name}" if name else STARTED,
                    now,
                    always=True,
                )
        journal.seen, following.idle_since = now, None

        file = status.sequence or status.song
        if status.state != STATE_PLAYING or not file or file == "Global Pause":
            return
        song_name = name_song(entry, status.sequence, status.song)
        psa = playing_psa(entry, status)
        if psa:
            song_name = SongName(f"{psas_of(entry)[psa]} (PSA)")
        # PSAs are no songs, and what they interrupt does not play twice.
        elif history.play(file, song_name.title, song_name.artist):
            self._histories.async_changed(entry)
        text = f"{PLAYING}{song_name.title}"
        if song_name.artist:
            text += f" by {song_name.artist}"
        if following.song is None or following.song[0] != file:
            if song := self._add(entry, FPP, False, text, now, True):
                following.song = (file, song)
        elif following.song[1].text != text:
            # Its title was looked up in the meantime.
            following.song[1].text = text
            self._changed(entry.entry_id, [following.song[1]])

    def _problems(self, entry: FppConfigEntry, there: bool) -> dict[str, str]:
        """Return the problems that are not in the logs."""
        entries = self._hass.data[DATA_CHECKS].controllers(entry)
        problems = [
            text
            for text in controller_problems(self._hass, entries)[0]
            if not text.endswith(STILL_STARTING)
        ]
        if there:
            problems += out_of_step(self._hass, entry, entries)
            if show := entry.runtime_data.show:
                problems += [f"Remote Falcon: {text}" for text in show.problems]
                problems += falcon_lost(entry)
        return {without_minutes(text): text for text in problems}

    # Reading the logs

    @callback
    def _remember(self, player: FppConfigEntry, item: Happening) -> None:
        """Keep a problem from the logs of a controller with its show."""
        show = self._history(player).running
        if item.problem and show and item.until >= show.start:
            self._history(player).happened(
                f"{item.controller}: {item.text}", item.until
            )
            self._histories.async_changed(player)

    @callback
    def _async_collect_if_due(self, entry_id: str) -> None:
        if not (following := self._following.get(entry_id)) or following.collecting:
            return
        entry = following.entry
        if not self._listeners.get(entry_id):
            busy = self.get(entry).running or self._hass.data[DATA_CHECKS].is_busy(
                entry
            )
            wait = INTERVALS[0 if busy else 1] - TICK / 2
            now = dt_util.utcnow()
            if following.collected and now - following.collected < wait:
                return
        following.collecting = True
        entry.async_create_background_task(
            self._hass, self._async_collect(following), f"fpp logs {entry.title}"
        )

    async def _async_collect(self, following: Following) -> None:
        entry = following.entry
        try:
            for controller in self._hass.data[DATA_CHECKS].controllers(entry):
                if controller.state is ConfigEntryState.LOADED and is_there(controller):
                    await self._async_read(following, controller)
        finally:
            following.collected = dt_util.utcnow()
            following.collecting = False

    async def _async_read(
        self, following: Following, controller: FppConfigEntry
    ) -> None:
        """Read what is new in the logs of a controller."""
        client = controller.runtime_data.client
        journal = self.get(following.entry)
        changed: dict[int, Happening] = {}
        try:
            sizes = await client.get_log_sizes()
            for name, (_, most) in FILES.items():
                size = sizes.get(name, 0)
                place = (controller.entry_id, name)
                old_size, last = following.places.get(place, (0, ""))
                if not size or size == old_size:
                    continue
                count = most
                if last and size > old_size:
                    # No line is shorter than this.
                    count = min(most, (size - old_size) // 30 + 10)
                text = await client.get_log(name, count)
                # The last line may not be complete yet.
                lines = text.split("\n")[:-1]
                if not lines:
                    continue
                following.places[place] = (size, lines[-1])
                if last in lines:
                    lines = lines[len(lines) - lines[::-1].index(last) :]
                events = await self._hass.async_add_executor_job(
                    parse_log, name, lines, dt_util.get_default_time_zone()
                )
                now = dt_util.utcnow().timestamp()
                for event in events:
                    # A controller without a clock starts with an old time.
                    if not now - KEEP.total_seconds() < event.at < now + 60:
                        continue
                    if following.is_small_step(controller.entry_id, event.text):
                        continue
                    if item := journal.add(
                        Happening(
                            event.at,
                            event.at,
                            controller.title,
                            event.source,
                            event.problem,
                            event.text,
                        )
                    ):
                        changed[item.id] = item
                        self._remember(following.entry, item)
        except FppError as err:
            LOGGER.debug("Could not read the logs of %s: %s", controller.title, err)
        if changed:
            self._changed(following.entry.entry_id, list(changed.values()))


def recall(journal: Journal) -> History:
    """Read the shows from the logs, for a history that begins now."""
    history = History()
    last = 0.0
    for item in sorted(journal.happenings, key=lambda item: item.at):
        text = item.text
        if item.source == FPP and not item.controller:
            if text.startswith(STARTED):
                # One that lost its power did not tell that it ended.
                history.end(last)
                history.begin(item.at, text.removeprefix(STARTED).removeprefix(": "))
            elif text == ENDED_TEXT:
                history.end(item.at)
            elif text.startswith(PLAYING):
                last = item.at
                song = text.removeprefix(PLAYING)
                history.play(song, song, None)
        if item.problem and history.running:
            about = f"{item.controller}: {text}" if item.controller else text
            history.happened(about, item.at, item.until, item.count)
        # When it was solved is in a line of its own.
        elif text.startswith(SOLVED):
            history.solved(text.removeprefix(SOLVED), item.at)
    if not journal.running:
        history.end(last)
    return history


def _source(problem: str) -> str:
    return REMOTE_FALCON if problem.startswith("Remote Falcon: ") else FPP


async def async_setup_journals(hass: HomeAssistant) -> None:
    """Read what happened before."""
    histories = hass.data[DATA_HISTORIES] = Histories(hass)
    journals = hass.data[DATA_JOURNALS] = Journals(hass)
    await journals.async_load()
    if not await histories.async_load():
        # The first time, begin with the shows of the last days.
        histories.async_begin(
            {key: recall(journal) for key, journal in journals.known.items()}
        )

    @callback
    def checked(entry: FppConfigEntry, known: Known) -> None:
        text = "Ready for the show"
        if known.problems:
            text = f"Not ready for the show: {'; '.join(known.problems)}"
        journals.async_add(entry, FPP, bool(known.problems), text)

    hass.data[DATA_CHECKS].on_result.append(checked)
