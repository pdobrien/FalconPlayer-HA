"""Checks before a show whether everything is ready for it.

Many people only power their controllers shortly before the show. So this
remembers the schedule itself, also across restarts of Home Assistant, and
can tell that a controller did not come up at all.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import astuple, dataclass, field, replace
from datetime import datetime, timedelta
import re
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .alerts import MAX_LINES, async_send_check, wants
from .api import FppError, FppScheduled, FppShow
from .boards import async_other_notes, async_other_problems
from .const import (
    CONF_ALERT_NOT_READY,
    CONF_ALERT_READY,
    CONF_ALERT_UPDATES,
    CONF_CHECK_MINUTES,
    DEFAULT_CHECK_MINUTES,
    DOMAIN,
    EVENT_SHOW_CHECK,
    LOGGER,
    START_TIME,
    STILL_STARTING,
    WIFI_WEAK,
)
from .coordinator import FppConfigEntry
from .entity import device_id, is_remote
from .moves import describe, is_skipped, moved_show, second_of_day
from .pixels import DATA_PIXELS
from .power import (
    DATA_POWER_UPS,
    async_receiver_problems,
    async_silent_receivers,
    async_thing_problems,
    outlet_of,
    outlet_that_is_off,
)
from .relay import is_there, out_of_reach, stalled
from .versions import DATA_VERSIONS
from .wiring import DATA_WIRING
from .wled import async_board_notes, async_board_problems

if TYPE_CHECKING:
    from .times import Lasting

CHECKING = "checking"
READY = "ready"
NOT_READY = "not_ready"
RESULTS = [CHECKING, NOT_READY, READY]

# Controllers that just got power, or restart, need this long.
PATIENCE = timedelta(minutes=3)
# After the first result, tell no more often than this, and only that it is
# solved once it stays that way,
TELL_PAUSE = timedelta(minutes=5)
STEADY = timedelta(seconds=50)
# except for the last look, this long before the show.
LAST_LOOK = timedelta(seconds=90)
# Look again this often, before and after the first result
PAUSES = (timedelta(seconds=30), timedelta(minutes=1))
SAVE_DELAY = 10
# Remember what the schedule does for this long
REMEMBER = timedelta(days=8)
# Name this many missing sequences or tripped fuses
NAMED = 3

DATA_CHECKS: HassKey[ShowChecks] = HassKey(f"{DOMAIN}_checks")


@dataclass(slots=True)
class Known:
    """What to remember of a controller for while it is off."""

    remote: bool | None = None
    multisync: bool = True
    shows: list[FppShow] = field(default_factory=list)
    # What else the schedule does, and when the last show ended
    # Versions before 0.17.0 did not keep it, and then it is None at first.
    commands: list[FppScheduled] | None = None
    ended: float | None = None
    # The last check
    result: str | None = None
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    checked: datetime | None = None
    show: FppShow | None = None
    # The problems that the automatic check told last, and before which show
    told: list[str] | None = None
    told_for: datetime | None = None
    # Until when the controllers have to start, before the check looks at them
    waits_until: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return what goes to disk."""
        return {
            "remote": self.remote,
            "multisync": self.multisync,
            "shows": [_pack(show) for show in self.shows],
            "commands": self.commands
            and [list(astuple(item)) for item in self.commands],
            "ended": self.ended,
            "result": self.result,
            "problems": self.problems,
            "notes": self.notes,
            "checked": self.checked and self.checked.timestamp(),
            "show": self.show and _pack(self.show),
            "told": self.told,
            "told_for": self.told_for and self.told_for.timestamp(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Known:
        """Read it back."""
        return cls(
            remote=data["remote"],
            multisync=data["multisync"],
            shows=[_unpack(show) for show in data["shows"]],
            commands=(commands := data.get("commands"))
            and [
                FppScheduled(command, tuple(args), *more)
                for command, args, *more in commands
            ],
            ended=data.get("ended"),
            # A check that was cut off has no result.
            result=data["result"] if data["result"] != CHECKING else None,
            problems=data["problems"],
            notes=data["notes"],
            checked=data["checked"] and dt_util.utc_from_timestamp(data["checked"]),
            show=data["show"] and _unpack(data["show"]),
            # Versions before 0.11.0 did not keep these.
            told=data.get("told"),
            told_for=data.get("told_for")
            and dt_util.utc_from_timestamp(data["told_for"]),
        )


class News:
    """Decides which changes before a show are worth a message.

    Controllers that restart go through several problems within a few minutes.
    """

    def __init__(self, begun: datetime) -> None:
        """Initialize."""
        self.told: set[str] | None = None
        self.told_at = begun
        self._turned = begun
        self._since: dict[str, datetime] = {}

    def is_worth_telling(self, problems: set[str], now: datetime, last: bool) -> bool:
        """Compare the problems with what was told before."""
        if bool(problems) != bool(self._since):
            self._turned = now
        self._since = {key: self._since.get(key, now) for key in problems}
        if self.told is None:
            return True
        new = problems - self.told
        if last:
            return bool(new) or bool(problems) != bool(self.told)
        if now - self.told_at < TELL_PAUSE:
            return False
        if not problems:
            return bool(self.told) and now - self._turned >= STEADY
        if not self.told:
            return now - self._turned >= PATIENCE
        return any(now - self._since[key] >= PATIENCE for key in new)


async def _pause(seconds: float) -> None:
    await asyncio.sleep(seconds)


def _pack(show: FppShow) -> list[Any]:
    return [show.name, show.start.timestamp(), show.end.timestamp()]


def _unpack(data: list[Any]) -> FppShow:
    name, start, end = data
    return FppShow(
        name, dt_util.utc_from_timestamp(start), dt_util.utc_from_timestamp(end)
    )


def without_minutes(problem: str) -> str:
    """Return a problem without what changes while it stays the same.

    That is how many minutes it takes, or what one out of reach does.
    """
    return re.sub(r"\d+ minutes|(?<=, but it ).*", "", problem)


def _keys(problems: Iterable[str]) -> set[str]:
    return {without_minutes(problem) for problem in problems}


def controller_problems(
    hass: HomeAssistant,
    entries: Iterable[FppConfigEntry],
) -> tuple[list[str], list[str], list[FppConfigEntry]]:
    """Return the problems, what else is worth knowing, and who runs FPP."""
    is_starting = hass.data[DATA_POWER_UPS].is_starting
    problems: list[str] = []
    notes: list[str] = []
    there: list[FppConfigEntry] = []
    for entry in entries:
        name = entry.title
        if not is_there(entry):
            if outlet := outlet_that_is_off(hass, entry):
                problems.append(f"{name} has no power: {outlet} is off")
            elif is_starting(outlet_of(entry)):
                problems.append(f"{name}{STILL_STARTING}")
            else:
                problems += out_of_reach(hass, entry)
            continue
        data = entry.runtime_data
        status = data.status.data
        if not status.running:
            problems.append(f"FPP is not running on {name}")
            continue
        there.append(entry)
        problems += stalled(entry, status)
        problems += async_receiver_problems(hass, entry)
        problems += async_thing_problems(hass, entry)
        for tell in hass.data[DATA_CHECKS].problems_about:
            problems += tell(entry)
        problems += async_silent_receivers(entry)
        problems += async_board_problems(hass, entry, is_starting)
        problems += async_other_problems(hass, entry, is_starting)
        if status.testing:
            problems.append(f"A light test is still running on {name}")
        tripped = [
            port.name
            for port in data.hardware.data.ports.values()
            if port.fuse_ok is False
        ]
        if len(tripped) > NAMED:
            problems.append(f"{len(tripped)} fuses tripped on {name}")
        else:
            problems += [f"Fuse tripped on {name}: {port}" for port in tripped]
        if status.power_bad:
            notes.append(f"The power supply of {name} is weak")
        notes += [f"{name}: {warning}" for warning in status.warnings]
        info = data.system.data.info
        if (wifi := data.system.data.wifi) and wifi.quality == WIFI_WEAK:
            notes.append(f"The Wi-Fi of {name} is weak ({wifi.signal} dBm)")
        if off := hass.data[DATA_WIRING].off(entry):
            notes.append(f"Turned off on {name}: {_list(off)}")
        pixels = hass.data[DATA_PIXELS]
        notes += [f"{name}, {problem}" for problem in pixels.async_problems(entry)]
        if info.restart_needed or info.reboot_needed:
            notes.append(f"{name} wants a restart to apply changed settings")
        notes += async_board_notes(hass, entry)
        notes += async_other_notes(hass, entry)
    return problems, notes, there


def service_problems(player: FppConfigEntry) -> list[str]:
    """Return the problems of what connects a player with its visitors."""
    plugins, show = player.runtime_data.plugins.data, player.runtime_data.show
    return [
        f"{name}: {problem}"
        for name, report in (
            ("Remote Falcon", plugins.remote_falcon),
            ("Remote Falcon", show),
            ("PulseMesh", plugins.pulsemesh),
        )
        if report
        for problem in report.problems
    ]


def falcon_lost(player: FppConfigEntry) -> list[str]:
    """Return why nobody hears about new requests.

    The show itself does not need this. When the plugin has the same trouble, it
    is told already.
    """
    data = player.runtime_data
    report = data.plugins.data.remote_falcon
    if data.show is None or not data.show.lost or (report and report.problems):
        return []
    return [f"Remote Falcon: {data.show.lost}. You do not hear about new requests"]


def _list(names: Iterable[str]) -> str:
    found = sorted(names)
    more = len(found) - NAMED
    text = ", ".join(found[:NAMED])
    return f"{text} and {more} more" if more > 0 else text


async def async_setup_checks(hass: HomeAssistant) -> None:
    """Read what is known, and wait for the next show."""
    checks = hass.data[DATA_CHECKS] = ShowChecks(hass)
    await checks.async_load()

    @callback
    def started(_: HomeAssistant) -> None:
        checks.async_start()

    async_at_started(hass, started)
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, checks.async_stop)


class ShowChecks:
    """Runs the checks, whether the controllers are there or not."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.checks")
        self._known: dict[str, Known] = {}
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._runs: dict[str, tuple[FppShow, asyncio.Task[None]]] = {}
        self._listeners: dict[str, list[Callable[[], None]]] = {}
        self._started = False
        # What else there is to know about the next show
        self.also: list[Callable[[FppConfigEntry], dict[str, Any]]] = []
        # What else is worth knowing about a controller before a show
        self.notes_about: list[Callable[[FppConfigEntry], list[str]]] = []
        self.problems_about: list[Callable[[FppConfigEntry], list[str]]] = []
        # Who wants to know each result that is worth a message
        self.on_result: list[Callable[[FppConfigEntry, Known], None]] = []

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = Known.from_dict(data)

    @callback
    def async_start(self) -> None:
        """Begin, once Home Assistant had the time to set up the controllers."""
        self._started = True
        for entry_id in list(self._known):
            self._schedule(entry_id)

    @callback
    def async_stop(self, _: Event) -> None:
        """End everything with Home Assistant."""
        self._started = False
        for entry_id in list(self._known):
            self._stop(entry_id)

    def get(self, entry: FppConfigEntry) -> Known:
        """Return what is known about a controller."""
        return self._known.setdefault(entry.entry_id, Known())

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed."""
        self._stop(entry.entry_id)
        self._known.pop(entry.entry_id, None)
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
    def async_update(self, entry: FppConfigEntry) -> None:
        """Learn from a controller that is there."""
        known = self.get(entry)
        data = entry.runtime_data
        before = (known.remote, known.multisync, known.shows, known.commands)
        known.remote = is_remote(entry)
        if data.status.data.running:
            known.multisync = data.status.data.multisync
        if known.remote:
            known.shows, known.commands = [], None
        elif data.system.data.schedule_known:
            now = dt_util.utcnow()
            shows = data.system.data.shows
            if data.status.data.scheduler_enabled is False:
                # Then FPP lists none. That may be a mistake, so warn before
                # the next one, and leave it at that.
                shows = tuple(sorted(known.shows, key=lambda show: show.start)[:1])
            # Someone wants to do without these.
            shows = tuple(
                show
                for show in shows
                if not is_skipped(self._hass, entry.entry_id, show.start)
            )
            over = [
                show.end.timestamp()
                for show in (*shows, *known.shows)
                if show.start < show.end <= now
            ]
            known.ended = max([*over, known.ended or 0]) or None
            known.shows = [
                moved_show(self._hass, entry.entry_id, show)
                for show in shows
                if show.end > now
            ]
            # A schedule goes on for weeks. This is for when the power is off.
            until = (now + REMEMBER).timestamp()
            known.commands = [
                item
                for item in data.system.data.commands_ahead
                if now.timestamp() < item.start < until
            ]
        if before != (known.remote, known.multisync, known.shows, known.commands):
            self._save()
        self._schedule(entry.entry_id)

    @callback
    def async_move(
        self, entry: FppConfigEntry, before: float, start: float, end: float
    ) -> None:
        """Expect a show at other times, also while the player is off."""
        known = self.get(entry)
        known.shows = [
            replace(
                show,
                start=dt_util.utc_from_timestamp(start),
                end=dt_util.utc_from_timestamp(end),
            )
            if abs(show.start.timestamp() - before) <= 2
            else show
            for show in known.shows
        ]
        self._save()
        self._schedule(entry.entry_id)

    @callback
    def async_shift(self, entry: FppConfigEntry, change: Lasting) -> None:
        """Expect a show at other times from now on."""

        def is_at(at: float, second: int) -> bool:
            return abs(second_of_day(at) - second) <= 2

        known = self.get(entry)
        known.shows = [
            replace(
                show,
                start=show.start + timedelta(seconds=change.by_start),
                end=show.end + timedelta(seconds=change.by_end),
            )
            if show.name == change.show
            and is_at(show.start.timestamp(), change.start)
            and is_at(show.end.timestamp(), change.end)
            else show
            for show in known.shows
        ]
        known.commands = known.commands and [
            replace(
                item,
                start=item.start
                + next(
                    (
                        by
                        for name, second, by in change.commands
                        if name == describe(item) and is_at(item.start, second)
                    ),
                    0,
                ),
            )
            for item in known.commands
        ]
        self._save()

    @callback
    def async_leave_out(self, entry: FppConfigEntry, start: datetime) -> None:
        """Do not expect a show, also while the player is off."""
        known = self.get(entry)
        known.shows = [
            show
            for show in known.shows
            if abs(show.start - start) > timedelta(seconds=2)
        ]
        self._save()
        self._schedule(entry.entry_id)

    @callback
    def async_put_back(self, entry: FppConfigEntry, show: FppShow) -> None:
        """Expect a show after all."""
        self.async_leave_out(entry, show.start)
        self.get(entry).shows.append(show)
        self._schedule(entry.entry_id)

    @callback
    def async_changed(self, entry: FppConfigEntry) -> None:
        """Tell the entities that something else about the shows is new."""
        self._changed(entry.entry_id)

    @callback
    def async_reschedule(self, entry: FppConfigEntry) -> None:
        """Use new options, also when the controller is not there."""
        self._schedule(entry.entry_id)

    @callback
    def async_choose(self, entry: FppConfigEntry, new: dict[str, Any]) -> None:
        """Change the options, without setting up the controller again."""
        self._hass.config_entries.async_update_entry(
            entry, options={**entry.options, **new}
        )
        # One that already runs begins again, with the new time.
        self._stop(entry.entry_id)
        known = self.get(entry)
        if known.result == CHECKING:
            known.result = None
        self._schedule(entry.entry_id)
        self._changed(entry.entry_id)

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {key: known.as_dict() for key, known in self._known.items()},
            SAVE_DELAY,
        )

    @callback
    def _changed(self, entry_id: str) -> None:
        for update in self._listeners.get(entry_id, []):
            update()

    # When to check

    def _lead(self, entry_id: str) -> timedelta | None:
        """Return how long before the show to check, if at all."""
        entry = self._hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.disabled_by:
            return None
        minutes = entry.options.get(CONF_CHECK_MINUTES, DEFAULT_CHECK_MINUTES)
        return timedelta(minutes=minutes) if minutes else None

    def _next(self, entry_id: str) -> tuple[FppShow, datetime] | None:
        """Return the next show to check, and when."""
        known = self._known.get(entry_id)
        if not known or not (lead := self._lead(entry_id)):
            return None
        now = dt_util.utcnow()
        for show in sorted(known.shows, key=lambda show: show.start):
            at = show.start - lead
            if show.start > now and not any(
                # Shows that follow each other are one evening.
                other.start < show.start and other.end > at
                for other in known.shows
            ):
                return show, at
        return None

    def next_show(self, entry: FppConfigEntry) -> FppShow | None:
        """Return the next show."""
        now = dt_util.utcnow()
        coming = [show for show in self.get(entry).shows if show.start > now]
        return min(coming, key=lambda show: show.start, default=None)

    @callback
    def async_describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return the last check and the next show, for the sensor and the card."""
        known = self.get(entry)
        following = self.next_show(entry)
        next_check = self.next_check(entry)
        found = {
            "problems": known.problems,
            "notes": known.notes,
            "checked": known.checked and known.checked.isoformat(),
            "start": known.show and known.show.start.isoformat(),
            "next_show": following and following.name.removesuffix(".fseq"),
            "next_start": following and following.start.isoformat(),
            "next_check": next_check and next_check.isoformat(),
            "waits_until": known.waits_until and known.waits_until.isoformat(),
        }
        for tell in self.also:
            found |= tell(entry)
        return found

    def next_check(self, entry: FppConfigEntry) -> datetime | None:
        """Return when the next check is."""
        following = self._next(entry.entry_id)
        return following[1] if following else None

    @callback
    def _stop(self, entry_id: str) -> None:
        if cancel := self._timers.pop(entry_id, None):
            cancel()
        if run := self._runs.pop(entry_id, None):
            run[1].cancel()
        if known := self._known.get(entry_id):
            known.waits_until = None

    @callback
    def _schedule(self, entry_id: str) -> None:
        if not self._started:
            return
        following = self._next(entry_id)
        run = self._runs.get(entry_id)
        if run and following and run[0].start == following[0].start:
            return  # busy with it
        self._stop(entry_id)
        if following:
            show, at = following

            @callback
            def begin(_: datetime) -> None:
                self._timers.pop(entry_id, None)
                self._begin(entry_id, show)

            if at <= dt_util.utcnow():
                self._begin(entry_id, show)
            else:
                self._timers[entry_id] = async_track_point_in_utc_time(
                    self._hass, begin, at
                )
        self._changed(entry_id)

    @callback
    def _begin(self, entry_id: str, show: FppShow) -> None:
        self._runs[entry_id] = (
            show,
            self._hass.async_create_background_task(
                self._async_run(entry_id, show), f"fpp show check {show.name}"
            ),
        )

    # The check

    async def _async_run(self, entry_id: str, show: FppShow) -> None:
        """Check until the show starts."""
        entry = self._hass.config_entries.async_get_entry(entry_id)
        lead = self._lead(entry_id)
        if entry is None or lead is None:
            return
        known = self.get(entry)
        begun = dt_util.utcnow()
        time_left = show.start - begun
        patient_until = min(begun + START_TIME, begun + time_left / 2)
        last_look = max(show.start - LAST_LOOK, begun + time_left * 0.75)
        news = News(begun)
        # After a restart of Home Assistant, do not tell the same again.
        if known.told is not None and known.told_for == show.start:
            news.told = _keys(known.told)
        last = done = content_ok = False
        while not last and dt_util.utcnow() < show.start:
            if wait := self._wait(entry, show, last_look):
                await _pause(min(wait, PAUSES[0]).total_seconds())
                continue
            problems, notes, content_ok = await self._async_look(
                entry, show, content_ok
            )
            now = dt_util.utcnow()
            last = now >= last_look
            done = done or last or not problems or now >= patient_until
            self._set(
                entry,
                show,
                (NOT_READY if problems else READY) if done else CHECKING,
                problems,
                notes,
            )
            if news.is_worth_telling(_keys(problems), now, last) and done:
                known.told, known.told_for = problems, show.start
                news.told, news.told_at = _keys(problems), now
                self._tell(entry, True)
            pause = (
                show.start - now
                if last
                else min(PAUSES[1 if done else 0], last_look - now)
            )
            await _pause(max(pause.total_seconds(), 0))
        self._runs.pop(entry_id, None)
        self._schedule(entry_id)

    @callback
    def _wait(
        self, entry: FppConfigEntry, show: FppShow, last_look: datetime
    ) -> timedelta | None:
        """Return how long the controllers still have to start, if at all.

        Their outlets may go on one after the other, also during the check.
        """
        known, now = self.get(entry), dt_util.utcnow()
        ready_at = self._hass.data[DATA_POWER_UPS].ready_at(self.controllers(entry))
        until = min(ready_at, last_look) if ready_at else now
        if until <= now:
            known.waits_until = None
            return None
        if known.waits_until != until:  # leaves the result of someone who asked
            known.waits_until = until
            self._set(entry, show, CHECKING, [], [])
        return until - now

    async def async_check_now(self, entry: FppConfigEntry, by_person: bool) -> None:
        """Check because someone asks for it.

        Close to a show, a person who asks looks at the result anyway, maybe
        again and again. The automatic check sends the messages then.
        """
        show = self.next_show(entry)
        known = self.get(entry)
        self._set(entry, show, CHECKING, known.problems, known.notes)
        problems, notes, _ = await self._async_look(entry, show, False)
        self._set(entry, show, NOT_READY if problems else READY, problems, notes)
        if not by_person or not self.is_busy(entry):
            self._tell(entry, not by_person)

    @callback
    def _set(
        self,
        entry: FppConfigEntry,
        show: FppShow | None,
        result: str,
        problems: list[str],
        notes: list[str],
    ) -> None:
        known = self.get(entry)
        known.result, known.problems, known.notes = result, problems, notes
        known.show = show
        known.checked = dt_util.utcnow()
        self._save()
        self._changed(entry.entry_id)

    def is_busy(self, entry: FppConfigEntry) -> bool:
        """Return whether the automatic check of a show runs."""
        return entry.entry_id in self._runs

    @callback
    def _tell(self, entry: FppConfigEntry, by_itself: bool) -> None:
        """Send messages, and an event for automations.

        Unlike an entity, both work without the player.
        """
        known = self.get(entry)
        self._hass.bus.async_fire(
            EVENT_SHOW_CHECK,
            {
                "device_id": device_id(self._hass, entry),
                "name": entry.title,
                "ready": known.result == READY,
                "problems": known.problems,
                "notes": known.notes,
                "show": known.show and known.show.name.removesuffix(".fseq"),
                "start": known.show and known.show.start.isoformat(),
            },
        )
        for tell in self.on_result:
            tell(entry, known)
        notes = known.notes
        alert = CONF_ALERT_READY if known.result == READY else CONF_ALERT_NOT_READY
        if (
            by_itself
            and wants(entry, alert)
            and wants(entry, CONF_ALERT_UPDATES)
            # Problems are more important, and only so much fits.
            and len(known.problems) + 2 <= MAX_LINES
            and (
                line := self._hass.data[DATA_VERSIONS].async_mention(
                    self.controllers(entry)
                )
            )
        ):
            notes = [line, *notes]
        async_send_check(
            self._hass,
            entry,
            known.result == READY,
            known.problems,
            notes,
            (known.show.name.removesuffix(".fseq"), known.show.start)
            if known.show
            else None,
        )

    def controllers(self, player: FppConfigEntry) -> list[FppConfigEntry]:
        """Return the player and the remotes that follow it."""
        found = [player]
        if self.get(player).multisync:
            entries: list[FppConfigEntry] = self._hass.config_entries.async_entries(
                DOMAIN, include_ignore=False, include_disabled=False
            )
            # One that was never there counts too: it may be a remote.
            found += [
                entry
                for entry in entries
                if entry is not player and self.get(entry).remote is not False
            ]
        return found

    def players(self, controller: FppConfigEntry) -> list[FppConfigEntry]:
        """Return the players whose shows a controller is a part of."""
        entries: list[FppConfigEntry] = self._hass.config_entries.async_entries(DOMAIN)
        return [
            entry
            for entry in entries
            if entry.state is ConfigEntryState.LOADED
            and not is_remote(entry)
            and controller in self.controllers(entry)
        ]

    async def _async_look(
        self, player: FppConfigEntry, show: FppShow | None, content_ok: bool
    ) -> tuple[list[str], list[str], bool]:
        """Return the problems, what else is worth knowing, and if files are fine."""
        entries = self.controllers(player)
        await asyncio.gather(*(self._async_refresh(entry) for entry in entries))
        problems, notes, there = controller_problems(self._hass, entries)
        notes += [
            text for tell in self.notes_about for entry in there for text in tell(entry)
        ]
        if player not in there:
            return problems, notes, False

        data = player.runtime_data
        if data.status.data.scheduler_enabled is False:
            if show:
                problems.append(
                    "The schedule is turned off in FPP, so nothing will start"
                )
            else:
                notes.append("The schedule is turned off in FPP")
        problems += service_problems(player)
        # The show goes on without it.
        notes += falcon_lost(player)
        mesh = player.runtime_data.plugins.data.pulsemesh
        if mesh and mesh.songs_not_ready:
            notes.append(
                f"PulseMesh cannot play these yet: {_list(mesh.songs_not_ready)}"
            )
        if not content_ok:
            missing = await self._async_check_files(player, show, there)
            problems += missing
            # Files do not go away by themselves. With a controller missing,
            # its files still have to be looked at.
            content_ok = not missing and len(there) == len(entries)
        return problems, notes, content_ok

    async def _async_refresh(self, entry: FppConfigEntry) -> None:
        if entry.state is not ConfigEntryState.LOADED:
            return  # Home Assistant keeps trying to set it up.
        data = entry.runtime_data
        await data.status.async_ask()
        if data.status.last_update_success and data.status.data.running:
            await data.system.async_refresh()
            await data.hardware.async_refresh()
            await data.plugins.async_confirm()

    async def _async_check_files(
        self, player: FppConfigEntry, show: FppShow | None, there: list[FppConfigEntry]
    ) -> list[str]:
        """Return what is missing from the playlists of tonight."""
        data = player.runtime_data
        playlists: list[str] = []
        needed: set[str] = set()
        if show and show.name.endswith(".fseq"):
            needed.add(show.name.removesuffix(".fseq"))
        elif show:
            playlists.append(show.name)
        falcon = data.plugins.data.remote_falcon
        if falcon and falcon.playlist:
            playlists.append(falcon.playlist)
        problems = []
        try:
            for name in dict.fromkeys(playlists):
                if name in data.system.data.playlists:
                    needed |= await data.client.get_playlist_sequences(name)
                else:
                    problems.append(f"The playlist {name} does not exist")
        except FppError as err:
            LOGGER.debug("Could not read the playlists: %s", err)
            return [*problems, f"{player.title} does not answer about its playlists"]
        for entry in there:
            has = {
                name.removesuffix(".fseq")
                for name in entry.runtime_data.system.data.sequences
            }
            if lacks := needed - has:
                problems.append(f"{entry.title} does not have {_list(lacks)}")
        return problems
