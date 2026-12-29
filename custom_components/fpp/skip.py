"""Skips shows of the schedule, with everything that belongs to them.

The automations are off for a moment around their usual time, so they still do
what else they do on other days. FPP leaves the show and the commands around it
out, because the entries of its schedule begin a day later (see schedule.py).

Many controllers have no power before a show, and then get none, because the
automation for that does not run. If one comes up anyway, it is told then.

This also changes the schedule of FPP for shows at other times (see times.py),
because only one may do that.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_ON
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .alerts import async_send
from .api import FppError, FppScheduled, FppShow, FppStatus, parse_schedule
from .check import DATA_CHECKS, is_there
from .const import (
    CMD_SHUTDOWN,
    CMD_STOP,
    CMD_VIEWER_CONTROL_OFF,
    CONF_ALERT_PROBLEMS,
    CONF_LATER_AUTOMATIONS,
    DOMAIN,
    LOGGER,
    STATE_IDLE,
)
from .coordinator import FppConfigEntry
from .entity import is_remote
from .journal import DATA_JOURNALS
from .logs import FPP
from .moves import (
    DATA_SKIPPED,
    HELD,
    WAITING,
    async_hold,
    async_run,
    async_turn,
    clock,
    describe,
    find_runs,
    is_skipped,
    local,
    move_error,
    name_of,
    timestamp,
    without_repeating,
)
from .schedule import Entry, Patch, find_entry, make_changes, put_back
from .times import DATA_TIMES, Lasting, Move, Times

# What the schedule does this long after a show belongs to it,
AFTER = timedelta(hours=2).total_seconds()
# and automations this long after it, as when a show is extended.
SOON_AFTER = timedelta(hours=1).total_seconds()
# Shows this close to each other are one evening. They need the same
# preparations, and the same is over after the last of them.
NEAR = timedelta(hours=6).total_seconds()
# What was done this long before a show was for that show.
PREPARED = timedelta(hours=3).total_seconds()
# Two times are the same
MOMENT = 2
# When something is over for sure
OVER = 60
# Ask a controller that did not do it again after this,
RETRY = 30
# and tell that it did not after so many times.
TRIES = 4
# Look again this long before and after the usual start. Someone may have saved
# the schedule on a page of FPP that was still open.
LOOKS = (-90, 5)
# FPP loads its schedule within a second or two.
LOOK_DELAY = 2.0

DATA_SKIPS: HassKey[Skips] = HassKey(f"{DOMAIN}_skips")


@dataclass(slots=True)
class Item:
    """Something that does not happen."""

    name: str
    at: float
    entity_id: str | None = None
    trigger: dict[str, Any] | None = None
    # Or a command of FPP's schedule
    command: FppScheduled | None = None
    hold: str = WAITING

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Item:
        """Read it back."""
        if command := data["command"]:
            data = {
                **data,
                "command": FppScheduled(**{**command, "args": tuple(command["args"])}),
            }
        return cls(**data)


@dataclass(slots=True)
class Skip:
    """A show that does not play."""

    show: str
    start: float
    end: float
    # What the schedule does between these belongs to it.
    first: float
    last: float
    items: list[Item] = field(default_factory=list)
    # Which entries of the schedule leave out which day, once FPP told
    entries: list[tuple[Entry, str]] = field(default_factory=list)
    # How often FPP was looked at around the start
    looks: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Skip:
        """Read it back."""
        return cls(
            **{
                **data,
                "items": [Item.from_dict(item) for item in data["items"]],
                "entries": [(entry, day) for entry, day in data["entries"]],
            }
        )

    @property
    def over(self) -> float:
        """Return when nothing of it can happen any more."""
        return max(self.end, self.last, *(item.at for item in self.items)) + OVER

    def has(self, item: FppScheduled) -> bool:
        """Return whether something of the schedule belongs to it."""
        if item.is_show:
            return abs(item.start - self.start) <= MOMENT and item.args[:1] == (
                self.show,
            )
        return self.first < item.start <= self.last


@dataclass(slots=True)
class Known:
    """What was done for the shows of one player."""

    skips: list[Skip] = field(default_factory=list)
    # The shows at other times, and changes for good that FPP does not know yet
    moves: list[Move] = field(default_factory=list)
    lasting: list[Lasting] = field(default_factory=list)
    patches: list[Patch] = field(default_factory=list)
    # Whether FPP still has to load what was saved
    stale: bool = False
    # Whether FPP has to be told something, and when to try
    changed: bool = False
    again: float = 0
    tries: int = 0
    # Commands to catch up on, for a show that plays after all: since when, up
    # to when, and what
    since: float = 0
    until: float = 0
    missed: list[Item] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Known:
        """Read it back."""
        return cls(
            **{
                **data,
                "skips": [Skip.from_dict(skip) for skip in data["skips"]],
                "moves": [Move.from_dict(move) for move in data.get("moves", [])],
                "lasting": [
                    Lasting.from_dict(change) for change in data.get("lasting", [])
                ],
                "patches": [Patch(**patch) for patch in data["patches"]],
                "missed": [Item.from_dict(item) for item in data["missed"]],
            }
        )

    @property
    def is_empty(self) -> bool:
        """Return whether everything is as usual."""
        return not (
            self.skips
            or self.moves
            or self.lasting
            or self.patches
            or self.missed
            or self.changed
        )


@dataclass(slots=True)
class Plan:
    """What to leave out."""

    skip: Skip
    # Whether the player can be reached
    there: bool
    # A show on the same evening that plays
    other: FppShow | None
    # Whether something was done for the show already
    begun: bool


class Skips:
    """Skips shows, also over restarts of Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.skips")
        self._known: dict[str, Known] = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._skipped = hass.data.setdefault(DATA_SKIPPED, {})
        self._started = False
        self.times = Times(hass, self)

    async def async_load(self) -> None:
        """Read what still has to be done."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            self._known[entry_id] = Known.from_dict(data)
            self.async_tell(entry_id)

    def known(self, entry: FppConfigEntry, create: bool = False) -> Known:
        """Return what was done for a player."""
        if create:
            return self._known.setdefault(entry.entry_id, Known())
        return self._known.get(entry.entry_id) or Known()

    def lock(self, entry_id: str) -> asyncio.Lock:
        """Return what lets only one change something."""
        return self._locks[entry_id]

    async def async_save(self) -> None:
        """Save what is known."""
        # At once: no automation may stay off, and no show may stay out.
        await self._store.async_save(
            {key: asdict(known) for key, known in self._known.items()}
        )

    async def async_start(self) -> None:
        """Go on, once the automations are there."""
        self._started = True
        for entry_id in list(self._known):
            await self.async_work(entry_id)

    @callback
    def async_stop(self, _: Event | None) -> None:
        """End with Home Assistant."""
        self._started = False
        while self._timers:
            self._timers.popitem()[1]()

    async def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed, but no automation."""
        async with self._locks[entry.entry_id]:
            if cancel := self._timers.pop(entry.entry_id, None):
                cancel()
            known = self._known.pop(entry.entry_id, None)
            self._skipped.pop(entry.entry_id, None)
            for skip in known.skips if known else []:
                await self._async_free(skip)
            if known:
                await self.times.async_forget(known)
            self.times.async_tell(entry.entry_id, None)
            await self.async_save()

    @callback
    def async_tell(self, entry_id: str) -> None:
        """Let everything else know which shows do not play, or at other times."""
        known = self._known.get(entry_id)
        self.times.async_tell(entry_id, known)
        self._skipped[entry_id] = {
            skip.start for skip in (known.skips if known else [])
        }

    def describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return the shows that do not play."""
        return {"skipped": self.skipped(entry), **self.times.describe(entry)}

    def skipped(self, entry: FppConfigEntry) -> list[dict[str, Any]]:
        """Return the shows that do not play, with their usual times."""
        known = self._known.get(entry.entry_id)
        now = timestamp()
        return [
            {
                "name": skip.show.removesuffix(".fseq"),
                "start": dt_util.utc_from_timestamp(skip.start).isoformat(),
                "end": dt_util.utc_from_timestamp(skip.end).isoformat(),
            }
            for skip in (known.skips if known else [])
            if skip.end > now
        ]

    # What to do

    async def _async_plan(self, entry: FppConfigEntry, on_card: Iterable[str]) -> Plan:
        """Find out what belongs to the next show."""
        if entry.state is ConfigEntryState.LOADED and is_remote(entry):
            raise move_error("skip_no_show")
        now = timestamp()
        checks = self._hass.data[DATA_CHECKS].get(entry)
        shows, commands = checks.shows, checks.commands or []
        there = False
        if is_there(entry):
            try:
                shows, scheduled = await entry.runtime_data.client.get_shows()
                commands, there = without_repeating(scheduled), True
            except FppError as err:
                LOGGER.debug("Planning without %s: %s", entry.title, err)
        # A show that would be at another time has its usual one again.
        shows, commands = self.times.as_usual(self.known(entry), shows, commands)
        shows = [
            show
            for show in shows
            if not is_skipped(self._hass, entry.entry_id, show.start)
        ]
        show = min(
            (show for show in shows if show.start.timestamp() > now),
            key=lambda show: show.start,
            default=None,
        )
        if show is None:
            raise move_error("skip_no_show")
        start, end = show.start.timestamp(), max(show.end, show.start).timestamp()

        others = [other for other in shows if other is not show]
        near = [
            other
            for other in others
            if other.start.timestamp() < end + NEAR
            and other.end.timestamp() > start - NEAR
        ]
        ended = max(
            [
                checks.ended or 0,
                *(s.end.timestamp() for s in others if s.start < show.start),
            ]
        )
        midnight = datetime.combine(
            local(start).date(), datetime.min.time(), dt_util.get_default_time_zone()
        ).timestamp()
        # What comes after another show is still for that one.
        first = max(
            min(midnight, start - NEAR),
            min(ended + AFTER, (ended + start) / 2),
        )
        last = end + AFTER
        # The day after can tell what the schedule did today already.
        done = [
            found.at
            for found in find_runs(
                self._hass, on_card, max(first, start - PREPARED), min(now, start), True
            )
        ] + [
            at
            for item in commands
            if max(first, start - PREPARED)
            < (at := item.start - timedelta(days=1).total_seconds())
            <= min(now, start)
        ]
        begun = bool(done)
        if near or start - ended < NEAR:
            # The other show needs its preparations, and what follows it.
            first, last = start, end
        elif begun:
            # The power is on, for example, and has to go off again.
            last = start

        def belongs(at: float) -> bool:
            return max(first, now) < at <= last

        items = [
            Item(
                name_of(self._hass, found.entity_id),
                found.at,
                entity_id=found.entity_id,
                trigger=found.trigger,
            )
            for found in {
                (found.entity_id, found.at): found
                for found in (
                    *find_runs(
                        self._hass,
                        on_card,
                        max(first, now),
                        min(last, end + SOON_AFTER),
                        True,
                    ),
                    # Those in the options, which can run later
                    *find_runs(
                        self._hass,
                        entry.options.get(CONF_LATER_AUTOMATIONS, []),
                        max(first, now, start),
                        last,
                        True,
                    ),
                )
            }.values()
        ]
        items += [
            Item(describe(item), item.start, command=item)
            for item in commands
            if belongs(item.start)
        ]
        items.sort(key=lambda item: item.at)
        return Plan(
            Skip(show.name, start, end, first, last, items),
            there,
            min(near, key=lambda other: other.start, default=None),
            begun,
        )

    async def async_preview(
        self, entry: FppConfigEntry, on_card: Iterable[str] = ()
    ) -> dict[str, Any]:
        """Tell what would not happen, or why there is nothing to skip."""
        try:
            plan = await self._async_plan(entry, on_card)
        except HomeAssistantError as err:
            return {"problem": str(err)}
        skip = plan.skip
        items = [
            *((item.name, item.at, item.entity_id is not None) for item in skip.items),
            ("The show starts", skip.start, False),
        ]
        return {
            "show": skip.show.removesuffix(".fseq"),
            "start": skip.start,
            "end": skip.end,
            "items": [
                {"name": name, "at": at, "automation": automation}
                for name, at, automation in sorted(items, key=lambda item: item[1])
            ],
            "off": not plan.there,
            "begun": plan.begun,
            "other": plan.other
            and {
                "name": plan.other.name.removesuffix(".fseq"),
                "start": plan.other.start.timestamp(),
            },
        }

    # Doing it

    async def async_skip(
        self,
        entry: FppConfigEntry,
        on_card: Iterable[str] = (),
        start: float | None = None,
    ) -> None:
        """Skip the next show. The start is the one that someone was asked about."""
        key = entry.entry_id
        async with self._locks[key]:
            plan = await self._async_plan(entry, on_card)
            skip = plan.skip
            if start is not None and abs(skip.start - start) > MOMENT:
                raise move_error("skip_changed")
            known = self._known.setdefault(key, Known())
            moves = [
                m for m in known.moves if abs(m.usual_start - skip.start) <= MOMENT
            ]
            for move in moves:
                # FPP has other entries now, but these are known.
                skip.entries += [
                    (found, local(at).date().isoformat())
                    for found, at in (
                        (move.entry, move.usual_start),
                        *((step.entry, step.at) for step in move.steps),
                    )
                    if found and skip.first < at <= max(skip.last, skip.start)
                ]
                self._hass.data[DATA_CHECKS].async_leave_out(
                    entry, dt_util.utc_from_timestamp(move.start)
                )
            await self.times.async_drop(known, skip.start)
            known.skips.append(skip)
            known.changed, known.again, known.tries = True, 0, 0
            await self.async_save()
            self.async_tell(key)
            self._hass.data[DATA_CHECKS].async_leave_out(
                entry, dt_util.utc_from_timestamp(skip.start)
            )
            self.async_note(entry, False, f"{self._name(skip)} will be skipped")
        await self.async_work(key)
        if plan.begun:
            await self._async_close_requests(entry)
        self.async_refresh(entry)

    async def async_play_after_all(
        self, entry: FppConfigEntry, start: float | None = None
    ) -> None:
        """Let a show play that would be skipped, and catch up on the rest."""
        key = entry.entry_id
        now = timestamp()
        async with self._locks[key]:
            known = self._known.get(key)
            skip = next(
                (
                    skip
                    for skip in (known.skips if known else [])
                    if skip.end > now
                    and (start is None or abs(skip.start - start) <= MOMENT)
                ),
                None,
            )
            if known is None or skip is None:
                raise move_error("skip_none")
            known.skips.remove(skip)
            for other in known.skips:
                # Its entries may have to wait for this show now.
                other.entries = []
            known.changed, known.again, known.tries = True, 0, 0
            known.since, known.until = now, skip.end
            known.missed = [
                item
                for item in skip.items
                if item.command and item.command.command != CMD_SHUTDOWN
            ]
            await self._async_free(skip)
            await self.async_save()
            self.async_tell(key)
            self._hass.data[DATA_CHECKS].async_put_back(
                entry,
                FppShow(
                    skip.show,
                    dt_util.utc_from_timestamp(skip.start),
                    dt_util.utc_from_timestamp(skip.end),
                ),
            )
            self.async_note(entry, False, f"{self._name(skip)} plays after all")
            for item in skip.items:
                if (
                    item.entity_id
                    and item.at <= now
                    and self._hass.states.is_state(item.entity_id, STATE_ON)
                ):
                    self.async_run(entry, item.entity_id, item.trigger)
        await self.async_work(key)
        self.async_refresh(entry)

    async def _async_free(self, skip: Skip) -> None:
        """Turn the automations on again."""
        for item in skip.items:
            if item.hold == HELD and item.entity_id:
                await async_turn(self._hass, item.entity_id, True)

    async def _async_close_requests(self, entry: FppConfigEntry) -> None:
        """Take no requests for a show that does not play."""
        if (
            not is_there(entry)
            or (show := entry.runtime_data.show) is None
            or not show.last_update_success
            or not show.data.viewer_control
            or CMD_VIEWER_CONTROL_OFF not in entry.runtime_data.system.data.commands
        ):
            return
        try:
            await entry.runtime_data.client.run_command(CMD_VIEWER_CONTROL_OFF)
        except FppError as err:
            LOGGER.warning("Could not turn requests off: %s", err)
        await show.async_request_refresh()

    @staticmethod
    def _name(skip: Skip) -> str:
        show = skip.show.removesuffix(".fseq")
        start = local(skip.start)
        return f"{show} of {start:%b} {start.day} at {clock(skip.start)}"

    @callback
    def async_refresh(self, entry: FppConfigEntry) -> None:
        """Ask the player soon, for everything that shows it."""
        if entry.state is not ConfigEntryState.LOADED:
            return
        data = entry.runtime_data
        # At once, or the check would go by the old schedule for a while
        entry.async_create_task(self._hass, data.system.async_refresh())
        entry.async_create_task(self._hass, data.status.async_request_refresh())

    @callback
    def async_note(self, entry: FppConfigEntry, problem: bool, text: str) -> None:
        """Add a line to the logs."""
        self._hass.data[DATA_JOURNALS].async_add(entry, FPP, problem, text)

    @callback
    def async_run(
        self, entry: FppConfigEntry, entity_id: str, trigger: dict[str, Any] | None
    ) -> None:
        """Run an automation at another time than usual."""
        async_run(
            self._hass,
            entity_id,
            trigger,
            lambda why: self.async_failed(entry, entity_id, why),
        )

    @callback
    def async_failed(self, entry: FppConfigEntry, entity_id: str, why: str) -> None:
        """Tell that an automation did not do what it should."""
        text = f"{name_of(self._hass, entity_id)} failed: {why.rstrip('.')}"
        self.async_note(entry, True, text)
        async_send(self._hass, entry, CONF_ALERT_PROBLEMS, "Light show problem", [text])

    # Step by step

    @callback
    def async_seen(self, entry: FppConfigEntry) -> None:
        """Tell a player what it does not know yet, once it is there."""
        known = self._known.get(entry.entry_id)
        if known and any(
            self._plays(skip, entry.runtime_data.status.data) for skip in known.skips
        ):
            known.changed = True
        if (
            self._started
            and known
            and known.changed
            and known.again <= timestamp()
            and not self._locks[entry.entry_id].locked()
            and is_there(entry)
        ):
            self._hass.async_create_task(
                self.async_work(entry.entry_id), f"fpp skip {entry.entry_id}"
            )

    async def async_work(self, entry_id: str) -> None:
        """Do what is due, and wait for the next thing."""
        if not self._started:
            return
        async with self._locks[entry_id]:
            if cancel := self._timers.pop(entry_id, None):
                cancel()
            known = self._known.get(entry_id)
            entry = self._hass.config_entries.async_get_entry(entry_id)
            if known is None or entry is None:
                return
            now = timestamp()
            coming: list[float | None] = []
            for skip in list(known.skips):
                coming += [
                    await async_hold(self._hass, item, self.async_save)
                    for item in skip.items
                    if item.entity_id
                ]
                if now >= skip.over:
                    known.skips.remove(skip)
                    known.changed = known.changed or bool(known.patches)
                    self.async_tell(entry_id)
                    continue
                coming.append(skip.end if now < skip.end else skip.over)
                while skip.looks < len(LOOKS):
                    look = skip.start + LOOKS[skip.looks]
                    if now < look:
                        coming.append(look)
                        break
                    skip.looks += 1
                    known.changed, known.again = True, 0
            moves = len(known.moves)
            coming += await self.times.async_work(entry, known)
            if len(known.moves) != moves:
                self.async_tell(entry_id)
            for move in known.moves:
                while move.looks < len(LOOKS):
                    look = move.start + LOOKS[move.looks]
                    if now < look:
                        coming.append(look)
                        break
                    move.looks += 1
                    known.changed, known.again = True, 0
            if known.missed:
                if now >= known.until:
                    known.missed = []
                else:
                    coming.append(known.until)
            if not (
                known.skips
                or known.moves
                or known.lasting
                or known.patches
                or known.missed
                or known.stale
            ):
                known.changed = False
            if known.changed:
                coming.append(await self._async_try(entry, known))
            if known.is_empty:
                del self._known[entry_id]
            await self.async_save()
            if times := [at for at in coming if at is not None]:
                self._async_wait(entry_id, max(min(times), timestamp() + 1))
        # For the card, which shows it until the show would have ended
        self._hass.data[DATA_CHECKS].async_changed(entry)

    @callback
    def _async_wait(self, entry_id: str, until: float) -> None:
        if not self._started:
            return

        @callback
        def work(_: datetime) -> None:
            self._timers.pop(entry_id, None)
            self._hass.async_create_task(
                self.async_work(entry_id), f"fpp skip {entry_id}"
            )

        self._timers[entry_id] = async_track_point_in_utc_time(
            self._hass, work, dt_util.utc_from_timestamp(until)
        )

    async def _async_try(self, entry: FppConfigEntry, known: Known) -> float | None:
        """Tell FPP what to leave out. Return when to try again.

        Nothing is for when the player is not there: async_seen tells.
        """
        if known.again > (now := timestamp()):
            return known.again
        if not is_there(entry):
            return None
        try:
            status = await entry.runtime_data.client.get_status()
            if not status.running:
                raise FppError("FPP is not running")
            again = await self._async_sync(entry, known, status)
        except FppError as err:
            LOGGER.debug("Could not change the schedule of %s: %s", entry.title, err)
            known.tries += 1
            if known.tries == TRIES:
                text = f"Could not change the schedule of FPP: {err}"
                self.async_note(entry, True, text)
            known.again = now + RETRY
            return known.again
        known.tries, known.again = 0, again or 0
        known.changed = again is not None
        return again

    async def _async_sync(
        self, entry: FppConfigEntry, known: Known, status: FppStatus, deep: int = 0
    ) -> float | None:
        """Make the schedule of FPP what it has to be."""
        client = entry.runtime_data.client
        entries = await client.get_schedule_entries()
        usual = put_back(entries, known.patches)
        loaded = await client.get_loaded_schedule()
        await self.times.async_catch_up(entry, known, status)
        again: float | None = None
        patches: list[Patch] = []
        if known.lasting:
            # First what is for good, with nothing else
            target = self.times.apply_lasting(known, usual, loaded)
        else:
            waits = self.times.find_entries(known, usual, loaded)
            if at := self._find_entries(usual, loaded, known):
                waits.append(at)
            again = min(waits, default=None)
            days = self._days(usual, known.skips)
            once = self.times.patches(known, usual, days)
            patches = [
                Patch(usual[index], after, once.get(index, []))
                for index, after in self.times.change_days(days, usual, loaded).items()
            ]
            target = make_changes(usual, patches)
        if target != entries or known.stale:
            # Both, in case that this does not come to its end
            known.patches, known.stale = [*known.patches, *patches], True
            await self.async_save()
            if target != entries:
                await client.save_schedule_entries(target)
            await client.reload_schedule()
            await asyncio.sleep(LOOK_DELAY)
            known.stale = False
            if known.lasting:
                known.lasting.pop(0)
            await self._async_look(entry, known)
        elif known.lasting:
            known.lasting.pop(0)
            deep -= 1
        if not known.lasting:
            self.times.async_told(known)
        lasts = bool(known.lasting) or target != entries
        known.patches = patches
        self.async_tell(entry.entry_id)
        await self.async_save()
        if lasts:
            self.async_refresh(entry)
            if deep > 3:
                raise FppError("someone else changes it too")
            # What FPP lists now can make a difference for other shows.
            return await self._async_sync(entry, known, status, deep + 1)

        await self.times.async_follow(entry, known, status)
        for skip in known.skips:
            if self._plays(skip, status):
                # The player came up after the start, or could not be told before.
                await client.run_command(CMD_STOP)
                self.async_note(entry, False, f"Stopped {self._name(skip)}")
                self.async_refresh(entry)
        if known.missed:
            await self._async_catch_up(entry, known, status)
        return again

    @staticmethod
    def _plays(skip: Skip, status: FppStatus) -> bool:
        """Return whether the schedule plays a show that it should not."""
        return (
            status.state != STATE_IDLE
            and status.show_end_planned is not None
            and skip.start - MOMENT <= timestamp() < skip.end
            and abs(status.show_end_planned.timestamp() - skip.end) <= MOMENT
            and status.playlist == skip.show
        )

    def _find_entries(
        self, usual: list[Entry], loaded: dict[str, Any], known: Known
    ) -> float | None:
        """Find the entries that skipped shows are from.

        They can only begin later when all is over that they do before. Return
        when to look again for a show that has to wait.
        """
        now, skips = timestamp(), known.skips
        once = [entry for patch in known.patches for entry in patch.once]
        raw = {
            entry.get("id"): entry
            for entry in loaded.get("entries") or []
            if isinstance(entry, dict)
        }
        shows, scheduled = parse_schedule({"schedule": loaded})
        scheduled = [
            item
            for item in scheduled
            # These are only for a day, and known.
            if find_entry(once, {**raw.get(item.entry, {}), "id": None}) is None
        ]
        ends = {
            ((show.name,), show.start.timestamp()): show.end.timestamp()
            for show in shows
        }
        single = {id(item) for item in without_repeating(scheduled)}
        waits = []
        for skip in skips:
            mine = [
                item
                for item in scheduled
                if skip.has(item) and (item.is_show or id(item) in single)
            ]
            before = [
                ends.get((other.args[:1], other.start), other.start)
                for item in mine
                for other in scheduled
                if other.entry == item.entry
                and other.start < item.start - MOMENT
                and not any(some.has(other) for some in skips)
            ]
            # FPP can still list what it had no chance to do.
            if (last := max(before, default=0)) > now:
                waits.append(last + OVER)
                continue
            for item in mine:
                index = find_entry(usual, raw.get(item.entry, {}))
                if index is None:
                    raise FppError(f"{describe(item)} is not in its schedule")
                found = (usual[index], local(item.start).date().isoformat())
                if found not in skip.entries:
                    skip.entries.append(found)
                if not item.is_show and not any(
                    other.command and abs(other.at - item.start) <= MOMENT
                    for other in skip.items
                ):
                    # The schedule was not known when the show was skipped.
                    skip.items.append(Item(describe(item), item.start, command=item))
        return min(waits, default=None)

    @staticmethod
    def _days(usual: list[Entry], skips: list[Skip]) -> dict[int, list[date]]:
        """Return which entries leave which days out."""
        days: dict[int, list[date]] = {}
        for skip in skips:
            for entry, day in skip.entries:
                # Someone may have changed it, and FPP lists it again.
                if entry in usual:
                    days.setdefault(usual.index(entry), []).append(
                        date.fromisoformat(day)
                    )
        return days

    async def _async_look(self, entry: FppConfigEntry, known: Known) -> None:
        """Make sure that FPP leaves everything out."""
        loaded = await entry.runtime_data.client.get_loaded_schedule()
        now = timestamp()
        left = {
            describe(item)
            for item in parse_schedule({"schedule": loaded})[1]
            for skip in known.skips
            if now < item.start
            and skip.has(item)
            and any(
                day == local(item.start).date().isoformat()
                and (found.get("playlist") or found.get("command"))
                == (item.args[0] if item.is_show else item.command)
                for found, day in skip.entries
            )
        }
        if left:
            raise FppError(f"it still has {', '.join(sorted(left))}")
        if not known.lasting and (missing := self.times.missing(known, loaded)):
            raise FppError(f"it does not have {', '.join(sorted(missing))}")

    async def _async_catch_up(
        self, entry: FppConfigEntry, known: Known, status: FppStatus
    ) -> None:
        """Do what the schedule would have done by now."""
        # It does the rest itself, since it came up.
        since = max(known.since, status.up_since or 0)
        missed = [item for item in known.missed if item.at <= since]
        known.missed = []
        await self.async_save()
        for item in missed:
            assert item.command
            try:
                await entry.runtime_data.client.run_scheduled(item.command)
            except FppError as err:
                self.async_note(entry, True, f"Could not run {item.name} now: {err}")


async def async_setup_skips(hass: HomeAssistant) -> None:
    """Read what still has to be done, and go on with it."""
    skips = hass.data[DATA_SKIPS] = Skips(hass)
    hass.data[DATA_TIMES] = skips.times
    await skips.async_load()
    await _async_end_old(hass)
    hass.data[DATA_CHECKS].also.append(skips.describe)

    async def started(_: HomeAssistant) -> None:
        await skips.async_start()

    async_at_started(hass, started)
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, skips.async_stop)


async def _async_end_old(hass: HomeAssistant) -> None:
    """Turn on what versions before 0.19.0 kept off for a moment."""
    for name, key in (("early", "steps"), ("extend", "runs")):
        store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{name}")
        if not (old := await store.async_load()):
            continue
        held = [
            item["entity_id"]
            for known in old.values()
            for item in known[key]
            if HELD in (item.get("hold"), item.get("state"))
        ]

        async def started(hass: HomeAssistant, held: list[str] = held) -> None:
            for entity_id in held:
                await async_turn(hass, entity_id, True)

        async_at_started(hass, started)
        await store.async_remove()
