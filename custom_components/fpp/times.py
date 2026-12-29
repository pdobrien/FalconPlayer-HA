"""Changes when a show starts and ends, with everything around it.

Before a show, automations turn on the power of the controllers or turn the
lights of the house off, and FPP's schedule prepares things, such as opening
Remote Falcon for requests. After it, all of that is undone. So what belongs to
the start of a show moves with its start, and what belongs to the end moves with
its end.

For one evening, an automation runs at its new time, and is off for a moment
around its usual one. Nobody has to put anything back. FPP gets entries for that
day in its schedule (see schedule.py and skip.py). It is told once it is there,
because many controllers have no power until shortly before the show.

A change that is for good is made in the usual entries of FPP's schedule. The
automations are changed by the card, in the same way as when someone edits them.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from math import inf
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FppError, FppScheduled, FppShow, FppStatus, parse_schedule
from .check import DATA_CHECKS, is_there
from .const import (
    CMD_EXTEND,
    CMD_SHUTDOWN,
    CMD_STOP,
    CMD_VIEWER_CONTROL_OFF,
    CMD_VIEWER_CONTROL_ON,
    CONF_LATER_AUTOMATIONS,
    DOMAIN,
    LOGGER,
    STATE_IDLE,
    STATE_PAUSED,
)
from .coordinator import FppConfigEntry
from .entity import is_remote
from .moves import (
    DATA_MOVED,
    FREE,
    HELD,
    WAITING,
    Moved,
    async_hold,
    async_turn,
    clock,
    describe,
    describe_show,
    find_runs,
    is_skipped,
    local,
    move_error,
    name_of,
    second_of_day,
    timestamp,
    without_repeating,
)
from .schedule import DAY, Entry, find_entry, leave_out, on_day, shift

if TYPE_CHECKING:
    from .skip import Known, Skips

# What the schedule does this long before a show belongs to its start,
BEFORE = timedelta(hours=3).total_seconds()
# this long after it to its end,
AFTER = timedelta(hours=2).total_seconds()
# and automations this long after it, which can be there for other reasons.
SOON_AFTER = timedelta(hours=1).total_seconds()
# The same for what happens during the show, close to its start or end
AROUND = timedelta(hours=1).total_seconds()
# Requests that were turned off this long ago were turned off for this show.
JUST = timedelta(minutes=30).total_seconds()
# A time that someone chose can be over by so much when it gets here.
SLACK = 60
SHORTEST = 60
# FPP can move the end of a running show by half a day.
FARTHEST = timedelta(hours=11).total_seconds()
# FPP takes an end that is this much earlier in one command.
MAX_BACK = 3 * 60 * 60
# What is due before this many seconds from now, FPP could miss.
MARGIN = 10
# Two times are the same
MOMENT = 2
# When something is over for sure
OVER = 60
# How long after its time an automation still makes sense, if Home Assistant was off
LATE = timedelta(hours=2).total_seconds()
# How long controllers take to start
BOOT = 4 * 60
# A lasting change looks at what happens in so many days.
WEEK = 8

# How much longer an action or a button makes a show at once
MAX_MINUTES = 120

START, END = "start", "end"
# How FPP ends a show, by the numbers it has for that
STOPS = {0: "after_item", 1: "now", 2: "after_loop"}


@dataclass(slots=True)
class Step:
    """Something that happens around a show."""

    name: str
    at: float  # the usual time
    # Whether it goes with the start of the show, its end, or stays
    part: str | None = None
    entity_id: str | None = None
    trigger: dict[str, Any] | None = None
    # Or a command of FPP's schedule
    command: FppScheduled | None = None
    hold: str = WAITING
    done: bool = False
    # Since when FPP knows the new time
    told: float | None = None
    # When FPP does it if it does not know about a lasting change
    before: float | None = None
    # Which entry of the schedule it is from
    entry: Entry | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Step:
        """Read it back."""
        if command := data["command"]:
            command = FppScheduled(**{**command, "args": tuple(command["args"])})
        return cls(**{**data, "command": command})

    @property
    def key(self) -> tuple[str, int]:
        """Return what makes it the same."""
        return self.entity_id or self.name, round(self.at)


@dataclass(slots=True)
class Move:
    """A show at other times."""

    show: str
    usual_start: float
    usual_end: float
    start: float
    end: float
    steps: list[Step] = field(default_factory=list)
    entry: Entry | None = None
    # Whether the usual entries have these times. Then this is only for what FPP
    # could not know in time.
    lasting: bool = False
    looks: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Move:
        """Read it back."""
        return cls(
            **{**data, "steps": [Step.from_dict(step) for step in data["steps"]]}
        )

    def when(self, step: Step) -> float:
        """Return the new time of something."""
        if step.part == START:
            return step.at + self.start - self.usual_start
        if step.part == END:
            return step.at + self.end - self.usual_end
        return step.at

    @property
    def over(self) -> float:
        """Return when nothing of it can happen any more."""
        times = [self.usual_end, self.end]
        times += [time for step in self.steps for time in (step.at, self.when(step))]
        return max(times) + OVER

    def is_for(self, show: FppShow) -> bool:
        """Return whether a show is this one, at its usual or its new time."""
        start = show.start.timestamp()
        return show.name == self.show and (
            abs(start - self.usual_start) <= MOMENT or abs(start - self.start) <= MOMENT
        )


@dataclass(slots=True)
class Lasting:
    """A change that is for good, until FPP has it."""

    show: str
    # Seconds since midnight
    start: int
    end: int
    # By how much they move
    by_start: int
    by_end: int
    # The commands that move with them: what, when, and by how much
    commands: list[tuple[str, int, int]] = field(default_factory=list)
    # The entries before and after, once they are known
    entries: list[tuple[Entry, Entry]] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Lasting:
        """Read it back."""
        return cls(
            **{
                **data,
                "commands": [tuple(item) for item in data["commands"]],
                "entries": [tuple(item) for item in data["entries"]],
            }
        )


@dataclass(slots=True)
class Look:
    """What is known about the shows, at their usual times."""

    # What the player does, if it is there
    status: FppStatus | None
    shows: list[FppShow]
    commands: list[FppScheduled]
    ended: float | None = None


@dataclass(slots=True)
class Plan:
    """What a change would do."""

    move: Move
    old: Move | None
    look: Look
    playing: bool
    stop_type: int | None
    # For a change that is for good, also what belongs to the shows of other days
    lasting: Lasting | None = None
    others: list[Step] = field(default_factory=list)
    # What happened today already, and does not happen again
    past: list[Step] = field(default_factory=list)
    # Whether requests that were turned off have to be on again
    reopen: bool = False


def _same_time(one: int, other: int) -> bool:
    """Compare seconds since midnight."""
    return min((one - other) % DAY, (other - one) % DAY) <= MOMENT


def _show_error() -> HomeAssistantError:
    return move_error("times_no_show")


class Times:
    """Moves shows. What it knows is kept together with the skipped shows."""

    def __init__(self, hass: HomeAssistant, skips: Skips) -> None:
        """Initialize."""
        self._hass = hass
        self._skips = skips

    # What is known

    @callback
    def async_tell(self, entry_id: str, known: Known | None) -> None:
        """Let everything else know when the shows are, also while FPP does not."""
        self._hass.data.setdefault(DATA_MOVED, {})[entry_id] = [
            *(
                Moved(move.show, move.usual_start, move.usual_end, move.start, move.end)
                for move in (known.moves if known else [])
                if not move.lasting
            ),
            *(
                Moved(
                    item.show,
                    item.start,
                    item.end,
                    item.start + item.by_start,
                    item.end + item.by_end,
                    every_day=True,
                )
                for item in (known.lasting if known else [])
            ),
        ]

    def describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return when the show that runs and the next one start and end."""
        now = dt_util.utcnow()
        # Right after a change, FPP lists the show that runs a second time.
        shows: dict[tuple[str, datetime], FppShow] = {}
        for show in self._hass.data[DATA_CHECKS].get(entry).shows:
            if show.end > now and not is_skipped(
                self._hass, entry.entry_id, show.start
            ):
                shows.setdefault((show.name, show.start), show)
        moves = [m for m in self._skips.known(entry).moves if not m.lasting]
        times = []
        for show in sorted(shows.values(), key=lambda show: show.start)[:2]:
            move = next((move for move in moves if move.is_for(show)), None)
            usual = self._usual(move, show) if move else show
            times.append(
                {
                    "name": show.name.removesuffix(".fseq"),
                    "start": show.start.isoformat(),
                    "end": show.end.isoformat(),
                    "usual_start": usual.start.isoformat(),
                    "usual_end": usual.end.isoformat(),
                }
            )
        return {"times": times}

    @staticmethod
    def _usual(move: Move, show: FppShow) -> FppShow:
        return FppShow(
            show.name,
            dt_util.utc_from_timestamp(move.usual_start),
            dt_util.utc_from_timestamp(move.usual_end),
        )

    def as_usual(
        self,
        known: Known,
        shows: Iterable[FppShow],
        commands: Iterable[FppScheduled],
    ) -> tuple[list[FppShow], list[FppScheduled]]:
        """Undo in a schedule what was changed for one day."""
        moves = [move for move in known.moves if not move.lasting]
        moved = {
            (step.name, round(move.when(step))): step.at
            for move in moves
            for step in move.steps
            if step.command and step.told
        }

        def usual(item: FppScheduled) -> FppScheduled:
            for more in range(-MOMENT, MOMENT + 1):
                key = describe(item), round(item.start) + more
                if (at := moved.get(key)) is not None:
                    return replace(item, start=at)
            return item

        return [
            next((self._usual(m, show) for m in moves if m.is_for(show)), show)
            for show in shows
        ], [usual(item) for item in commands]

    async def async_look(self, entry: FppConfigEntry) -> Look:
        """Ask the player, or remember what it told last."""
        checks = self._hass.data[DATA_CHECKS].get(entry)
        shows: Iterable[FppShow] = checks.shows
        commands: Iterable[FppScheduled] | None = checks.commands
        status = None
        if is_there(entry):
            client = entry.runtime_data.client
            try:
                status = await client.get_status()
                if status.running:
                    shows, scheduled = await client.get_shows()
                    commands = without_repeating(scheduled)
                else:
                    status = None
            except FppError as err:
                LOGGER.debug("Planning without %s: %s", entry.title, err)
                status = None
        if commands is None:
            raise move_error("early_unknown", name=entry.title)
        known = self._skips.known(entry)
        if known.lasting and status:
            # FPP is about to learn about them.
            raise move_error("extend_in_a_moment")
        return Look(status, *self.as_usual(known, shows, commands), checks.ended)

    def _plays(self, show: str, status: FppStatus | None) -> bool:
        """Return whether the schedule plays a show now."""
        return (
            status is not None
            and status.state != STATE_IDLE
            and status.show_end_planned is not None
            and status.playlist == show
        )

    def _choose(
        self, entry: FppConfigEntry, look: Look
    ) -> tuple[FppShow, Move | None, bool]:
        """Return the show that runs, or the next one."""
        now = timestamp()
        known = self._skips.known(entry)
        for show in sorted(look.shows, key=lambda show: show.start):
            if is_skipped(self._hass, entry.entry_id, show.start):
                continue
            old = next(
                (
                    move
                    for move in known.moves
                    if move.show == show.name
                    and abs(move.usual_start - show.start.timestamp()) <= MOMENT
                ),
                None,
            )
            start = old.start if old else show.start.timestamp()
            end = old.end if old else show.end.timestamp()
            if end <= now:
                continue
            if start > now:
                return show, old, False
            if self._plays(show.name, look.status):
                assert look.status and look.status.show_end_planned
                if old is None:
                    # Someone may have moved its end on a page of FPP.
                    show = replace(show, end=look.status.show_end_planned)
                return show, old, True
            if look.status is None or (old and known.changed):
                return show, old, False  # It waits for the player.
            # It was stopped.
        raise _show_error()

    # What to do

    async def _async_plan(
        self,
        entry: FppConfigEntry,
        start: float | None,
        end: float | None,
        on_card: Iterable[str],
        lasting: bool = False,
        extend: float = 0,
    ) -> Plan:
        """Find out what moves. Without a time, that one stays as it is now."""
        if is_there(entry) and is_remote(entry):
            raise _show_error()
        now = timestamp()
        look = await self.async_look(entry)
        show, old, playing = self._choose(entry, look)
        usual_start, usual_end = show.start.timestamp(), show.end.timestamp()
        others = [
            other
            for other in look.shows
            if other is not show
            and not is_skipped(self._hass, entry.entry_id, other.start)
        ]
        if any(
            other.name == show.name
            and (other.start == show.end or other.end == show.start)
            for other in others
        ):
            raise move_error("times_repeats")

        status = look.status
        is_end = (
            status.show_end.timestamp() if playing and status and status.show_end else 0
        )
        was = (
            old.start if old else usual_start,
            is_end or (old.end if old else usual_end),
        )
        new_start = was[0] if start is None else start
        new_end = (was[1] if end is None else end) + extend
        if abs(new_start - was[0]) > MOMENT:
            if playing:
                raise move_error("times_playing")
            if new_start < now - SLACK:
                raise move_error("early_past")
            if local(new_start).date() != local(usual_start).date():
                raise move_error("times_other_day")
            # What is over by a few seconds is for now.
            new_start = float(max(int(new_start), int(now)))
        else:
            new_start = was[0]
        if abs(new_end - was[1]) > MOMENT:
            if playing and status and status.state == STATE_PAUSED:
                raise move_error("times_paused")
            if new_end < now - SLACK:
                raise move_error("early_past")
            new_end = float(max(int(new_end), int(now) + MARGIN))
        else:
            new_end = was[1]
        if new_end - new_start < SHORTEST:
            raise move_error("times_order")
        if new_end - usual_end > FARTHEST:
            raise move_error("times_far", hours=str(round(FARTHEST / 3600)))

        ended = max(
            [
                look.ended if look.ended and look.ended <= usual_start else 0,
                *(o.end.timestamp() for o in others if o.end <= show.start),
            ]
        )
        following = min(
            (o.start.timestamp() for o in others if o.start >= show.end), default=inf
        )
        if new_start < ended or new_end > following:
            raise move_error("times_other_show")
        # What comes after another show is still for that one.
        first = max(usual_start - BEFORE, min(ended + AFTER, (ended + usual_start) / 2))
        last = min(usual_end + AFTER, (usual_end + following) / 2)

        move = Move(show.name, usual_start, usual_end, new_start, new_end)
        move.steps = self._steps(entry, look, on_card, move, first, last)
        plan = Plan(move, old, look, playing, status.stop_type if status else None)
        if lasting:
            self._last(entry, plan, on_card, first, last)
        self._merge(plan, playing)
        if not lasting:
            keys = {step.key for step in old.steps} if old else set()
            plan.past = [s for s in move.steps if s.at <= now and s.key not in keys]
            move.steps = [s for s in move.steps if s.at > now or s.key in keys]
        self._reopen(entry, plan)
        moved = [move.when(step) for step in move.steps if step.part == END]
        if any(at >= following for at in moved):
            raise move_error("extend_next_show")
        return plan

    @staticmethod
    def _part(move: Move, at: float, first: float, last: float) -> str | None:
        """Return what something goes with."""
        if at <= move.usual_start:
            return START if at >= first else None
        if at >= move.usual_end - 1:
            return END if at < last else None
        since, left = at - move.usual_start, move.usual_end - at
        if min(since, left) > AROUND:
            return None
        return START if since < left else END

    def _steps(
        self,
        entry: FppConfigEntry,
        look: Look,
        on_card: Iterable[str],
        move: Move,
        first: float,
        last: float,
    ) -> list[Step]:
        """Return what happens around a show, in order."""
        on_card = list(on_card)
        soon = min(last, move.usual_end + SOON_AFTER)
        fixed = find_runs(self._hass, on_card, first - 1, soon)
        keys = {(found.entity_id, found.at) for found in fixed}
        found = [(run, True) for run in fixed]
        for run in find_runs(self._hass, on_card, first - 1, soon, sun=True):
            if (run.entity_id, run.at) not in keys:
                found.append((run, False))  # It follows the sun.
        chosen = entry.options.get(CONF_LATER_AUTOMATIONS, [])
        for run in find_runs(self._hass, chosen, move.usual_end - 1, last):
            if (run.entity_id, run.at) not in keys:
                found.append((run, True))
        steps = [
            Step(
                name_of(self._hass, run.entity_id),
                run.at,
                self._part(move, run.at, first, last) if moves else None,
                entity_id=run.entity_id,
                trigger=run.trigger,
            )
            for run, moves in found
        ]
        steps += [
            Step(
                describe(item),
                item.start,
                self._part(move, item.start, first, last),
                command=item,
            )
            for item in look.commands
            if first <= item.start < last
            # Never before a show
            and not (item.command == CMD_SHUTDOWN and item.start <= move.usual_start)
        ]
        return sorted(steps, key=lambda step: (step.at, step.command is not None))

    def _last(
        self,
        entry: FppConfigEntry,
        plan: Plan,
        on_card: Iterable[str],
        first: float,
        last: float,
    ) -> None:
        """Add what belongs to the same show on other days, for a lasting change."""
        move = plan.move
        by_start = round(move.start - move.usual_start)
        by_end = round(move.end - move.usual_end)
        found = {
            (step.entity_id or step.name, second_of_day(step.at)) for step in move.steps
        }
        for show in plan.look.shows:
            start, end = show.start.timestamp(), show.end.timestamp()
            days = round((start - move.usual_start) / DAY)
            if (
                show.name != move.show
                or not 0 < days <= WEEK
                or not _same_time(second_of_day(start), second_of_day(move.usual_start))
                or not _same_time(second_of_day(end), second_of_day(move.usual_end))
            ):
                continue
            more = start - move.usual_start
            other = Move(show.name, start, end, start + by_start, end + by_end)
            for step in self._steps(
                entry, plan.look, on_card, other, first + more, last + more
            ):
                key = step.entity_id or step.name, second_of_day(step.at)
                if key not in found:
                    found.add(key)
                    # As if it were today
                    today = datetime.combine(
                        local(step.at).date() - timedelta(days=days),
                        local(step.at).time(),
                        dt_util.get_default_time_zone(),
                    ).timestamp()
                    plan.others.append(replace(step, at=today))
        every = [*move.steps, *plan.others]
        if any(
            step.part and local(step.at).date() != local(move.when(step)).date()
            for step in every
        ):
            raise move_error("times_midnight")
        plan.lasting = Lasting(
            move.show,
            second_of_day(move.usual_start),
            second_of_day(move.usual_end),
            by_start,
            by_end,
            [
                (step.name, second_of_day(step.at), round(move.when(step) - step.at))
                for step in every
                if step.command and step.part and move.when(step) != step.at
            ],
        )

    @staticmethod
    def _merge(plan: Plan, playing: bool) -> None:
        """Keep what is known of the steps from an earlier change."""
        move, old, now = plan.move, plan.old, timestamp()
        known = {step.key: step for step in old.steps} if old else {}
        there = {step.key for step in move.steps}
        # What is over is not in the schedule any more.
        move.steps += [step for step in known.values() if step.key not in there]
        for step in move.steps:
            at = move.when(step)
            if old and (before := known.get(step.key)):
                step.hold = before.hold
                step.entry = before.entry
                step.done = before.done or bool(
                    before.command and before.told and old.when(before) <= now
                )
                if abs(old.when(before) - at) <= MOMENT:
                    step.told = before.told
            elif step.at <= now:
                step.done = True
            if at > now:
                step.done = False  # It has to happen again.
        if old and not old.lasting:
            move.entry = old.entry
        move.steps.sort(key=lambda step: (step.at, step.command is not None))

    def _reopen(self, entry: FppConfigEntry, plan: Plan) -> None:
        """Take requests again if they were turned off for the usual end."""
        now, move = timestamp(), plan.move
        if not plan.playing or move.end <= move.usual_end + (
            plan.old.end - plan.old.usual_end if plan.old else 0
        ):
            return
        show = entry.runtime_data.show
        if (
            show is None
            or not show.last_update_success
            or show.data.viewer_control
            or CMD_VIEWER_CONTROL_ON not in entry.runtime_data.system.data.commands
        ):
            return
        if any(
            step.command
            and step.command.command == CMD_VIEWER_CONTROL_OFF
            and move.when(step) > now
            and step.at <= now
            for step in move.steps
        ):
            plan.reopen = True
            return
        for item in plan.look.commands:
            # What ran is gone from the list. The one of tomorrow is there.
            at = (local(item.start) - timedelta(days=1)).timestamp()
            if item.command == CMD_VIEWER_CONTROL_OFF and now - JUST < at <= now:
                step = Step(describe(item), at, END, command=replace(item, start=at))
                move.steps.append(step)
                move.steps.sort(key=lambda step: step.at)
                plan.reopen = True
                return

    async def async_preview(
        self,
        entry: FppConfigEntry,
        start: float | None = None,
        end: float | None = None,
        on_card: Iterable[str] = (),
        lasting: bool = False,
    ) -> dict[str, Any]:
        """Tell what would happen when, or why that is not possible."""
        try:
            plan = await self._async_plan(entry, start, end, on_card, lasting)
        except HomeAssistantError as err:
            return {"problem": str(err)}
        move, old, now = plan.move, plan.old, timestamp()
        if old and old.lasting:
            old = None
        there = plan.look.status is not None
        rows = [
            {
                "name": step.name,
                "from": step.at,
                "to": max(move.when(step), now),
                # It happened, and does not happen again.
                "done": step.done or step in plan.past,
                "automation": step.entity_id,
                # What tells the card which trigger to change
                "trigger": step.trigger and int(step.trigger["idx"]),
                "clocks": step.part
                and [f"{local(at):%H:%M:%S}" for at in (step.at, move.when(step))],
            }
            for step in sorted(
                [*move.steps, *plan.past, *plan.others],
                key=lambda step: (step.at, step.name),
            )
        ]
        on = [
            max(move.when(step), now)
            for step in move.steps
            if step.part == START and step.entity_id and not step.done
        ]
        ready = 0.0 if there else min(on, default=now) + BOOT
        return {
            "show": move.show.removesuffix(".fseq"),
            "playing": plan.playing,
            "usual": [move.usual_start, move.usual_end],
            "current": [
                old.start if old else move.usual_start,
                old.end if old else move.usual_end,
            ],
            "times": [move.start, move.end],
            "off": not there,
            # When it has to wait for controllers that are off now
            "ready": ready if ready > move.start + SLACK else None,
            "stops": plan.stop_type is not None and STOPS.get(plan.stop_type),
            "steps": rows,
        }

    # Doing it

    async def async_change(
        self,
        entry: FppConfigEntry,
        start: float | None = None,
        end: float | None = None,
        on_card: Iterable[str] = (),
        *,
        lasting: bool = False,
        catch_up: Iterable[str] = (),
        extend: float = 0,
    ) -> None:
        """Move the start and the end of a show, for one day or for good.

        With a lasting change, the card has changed the automations already, and
        tells which of them have to run now, because their new time is over.
        """
        key = entry.entry_id
        async with self._skips.lock(key):
            plan = await self._async_plan(
                entry, start, end, () if lasting else on_card, lasting, extend
            )
            move, old = plan.move, plan.old
            known = self._skips.known(entry, create=True)
            if old:
                known.moves.remove(old)
                await self._async_free(old, move)
            same = (move.start, move.end) == (move.usual_start, move.usual_end)
            checks = self._hass.data[DATA_CHECKS]
            if lasting and plan.lasting and not same:
                known.lasting.append(plan.lasting)
                self._settle(move)
                known.moves.append(move)
                checks.async_shift(entry, plan.lasting)
            elif not same:
                known.moves.append(move)
            for time in (old.start if old else move.usual_start, move.usual_start):
                checks.async_move(entry, time, move.start, move.end)
            known.changed, known.again, known.tries = True, 0, 0
            await self._skips.async_save()
            self._skips.async_tell(key)
            self._skips.async_note(entry, False, self._text(move, old, lasting, same))
            for entity_id in catch_up if lasting else ():
                if self._hass.states.is_state(entity_id, STATE_ON):
                    self._skips.async_run(entry, entity_id, None)
        await self._skips.async_work(key)
        if plan.reopen:
            await self._async_reopen(entry)
        self._skips.async_refresh(entry)

    async def async_extend(
        self, entry: FppConfigEntry, minutes: int, on_card: Iterable[str] = ()
    ) -> None:
        """Let the show that runs, or the next one, end later than now planned."""
        await self.async_change(entry, on_card=on_card, extend=minutes * 60)

    async def async_end_early(self, entry: FppConfigEntry, end: float) -> None:
        """Let the running show end sooner."""
        look = await self.async_look(entry)
        _, _, playing = self._choose(entry, look)
        if not playing or not look.status or not look.status.show_end:
            raise move_error("extend_no_show")
        if end > (now_at := look.status.show_end.timestamp()) - SLACK:
            raise move_error("end_not_earlier", time=clock(now_at))
        await self.async_change(entry, end=end)

    @staticmethod
    def _settle(move: Move) -> None:
        """Make the new times the usual ones."""
        steps = []
        for step in move.steps:
            if step.command:
                step.before, step.at = step.at, move.when(step)
                step.entry = None
                steps.append(step)
        move.steps = steps
        move.usual_start, move.usual_end = move.start, move.end
        move.entry, move.lasting = None, True

    @staticmethod
    def _text(move: Move, old: Move | None, lasting: bool, same: bool) -> str:
        show = move.show.removesuffix(".fseq")
        times = f"from {clock(move.start)} to {clock(move.end)}"
        if lasting and not same:
            return f"{show} plays {times} from now on"
        date = local(move.start)
        when = f"{date:%b} {date.day}"
        if same:
            return f"{show} of {when} plays {times} as usual"
        usual = f"{clock(move.usual_start)} to {clock(move.usual_end)}"
        return f"{show} of {when} plays {times} instead of {usual}"

    async def _async_free(self, old: Move, new: Move | None = None) -> None:
        """Turn on the automations that nothing keeps off any more."""
        moved = (
            {step.key for step in new.steps if new.when(step) != step.at}
            if new
            else set()
        )
        for step in old.steps:
            if step.hold == HELD and step.entity_id and step.key not in moved:
                step.hold = FREE
                await async_turn(self._hass, step.entity_id, True)

    async def async_drop(self, known: Known, usual_start: float) -> None:
        """Forget a change, for a show that is skipped."""
        for move in list(known.moves):
            if abs(move.usual_start - usual_start) <= MOMENT:
                known.moves.remove(move)
                await self._async_free(move)

    async def async_forget(self, known: Known) -> None:
        """Leave no automation off."""
        for move in known.moves:
            await self._async_free(move)

    async def _async_reopen(self, entry: FppConfigEntry) -> None:
        try:
            await entry.runtime_data.client.run_command(CMD_VIEWER_CONTROL_ON)
        except FppError as err:
            LOGGER.warning("Could not turn requests on again: %s", err)
        if show := entry.runtime_data.show:
            await show.async_request_refresh()

    # The automations, step by step

    async def async_work(
        self, entry: FppConfigEntry, known: Known
    ) -> list[float | None]:
        """Do what is due. Return when to go on."""
        coming: list[float | None] = []
        now = timestamp()
        for move in list(known.moves):
            for step in move.steps:
                if step.entity_id and move.when(step) != step.at:
                    coming += await self._async_step(entry, known, move, step)
            if now >= move.over:
                known.moves.remove(move)
                known.changed = known.changed or bool(known.patches)
                continue
            coming.append(move.over)
        return coming

    async def _async_step(
        self, entry: FppConfigEntry, known: Known, move: Move, step: Step
    ) -> list[float | None]:
        assert step.entity_id
        coming = [await async_hold(self._hass, step, self._skips.async_save)]
        now, at = timestamp(), move.when(step)
        if step.done:
            return coming
        if now < at:
            return [*coming, at]
        step.done = True
        await self._skips.async_save()
        # Another time of it can be the reason why it is off for a moment.
        on = self._hass.states.is_state(step.entity_id, STATE_ON) or any(
            other.entity_id == step.entity_id and other.hold == HELD
            for some in known.moves
            for other in some.steps
        )
        if now > at + LATE:
            LOGGER.warning("It is too late to run %s", step.entity_id)
            why = f"Home Assistant was off at {clock(at)}, and now it is too late"
            self._skips.async_failed(entry, step.entity_id, why)
        elif on:
            LOGGER.debug("Running %s at its new time", step.entity_id)
            self._skips.async_run(entry, step.entity_id, step.trigger)
        return coming

    # The schedule of FPP

    async def async_catch_up(
        self, entry: FppConfigEntry, known: Known, status: FppStatus
    ) -> None:
        """Run the commands whose new time came before FPP could know it."""
        now = timestamp()
        for move in known.moves:
            for step in sorted(move.steps, key=move.when):
                at = move.when(step)
                if step.command is None or step.done or at > now + MARGIN:
                    continue
                if at == step.at and not move.lasting:
                    continue
                step.done = True
                before = step.before or step.at
                if (step.told and step.told < at) or (
                    # It did so by itself, at the usual time.
                    before <= now and (status.up_since or 0) <= before
                ):
                    continue
                if now > move.end + AFTER:
                    continue
                await self._skips.async_save()
                try:
                    await entry.runtime_data.client.run_scheduled(step.command)
                except FppError as err:
                    text = f"Could not run {step.name} at its new time: {err}"
                    self._skips.async_note(entry, True, text)

    def find_entries(
        self, known: Known, usual: list[Entry], loaded: dict[str, Any]
    ) -> list[float]:
        """Find the entries of what moves. Return when to look again, if ever."""
        items = list(self._items(known, usual, loaded))
        now, waits = timestamp(), []
        for move in known.moves:
            if move.lasting:
                continue
            wanted = [(describe_show(move.show), move.usual_start, move.entry, None)]
            wanted += [
                (step.name, step.at, step.entry, step)
                for step in move.steps
                if step.command and move.when(step) != step.at
            ]
            for name, at, entry, step in wanted:
                if entry is None or entry not in usual:
                    index = self._find(items, usual, name, at)
                    if index is None and step is None:
                        index = self._find_show(items, usual, move.show, move.usual_end)
                    if index is None:
                        if step and move.when(step) <= now:
                            continue
                        raise FppError(f"{name} is not in its schedule")
                    entry = usual[index]
                # It can only begin later when it is through with today.
                first = [
                    end + OVER
                    for _, start, end, index in items
                    if usual[index] == entry
                    and start < at - MOMENT
                    and end > now
                    and not self._is_known(known, usual[index], start)
                ]
                waits += first
                if step:
                    step.entry = None if first else entry
                else:
                    move.entry = None if first else entry
        return waits

    @staticmethod
    def _is_known(known: Known, entry: Entry, at: float) -> bool:
        """Return whether an entry is left out at some time anyway."""
        day = local(at).date().isoformat()
        return any((entry, day) in skip.entries for skip in known.skips) or any(
            local(step_at).date().isoformat() == day and found == entry
            for move in known.moves
            for found, step_at in (
                (move.entry, move.usual_start),
                *((step.entry, step.at) for step in move.steps),
            )
        )

    @staticmethod
    def _items(
        known: Known, usual: list[Entry], loaded: dict[str, Any]
    ) -> Iterator[tuple[str, float, float, int]]:
        """Yield what FPP still does: what, from when to when, and which entry."""
        once = [entry for patch in known.patches for entry in patch.once]
        raw = {
            entry.get("id"): entry
            for entry in loaded.get("entries") or []
            if isinstance(entry, dict)
        }
        shows, scheduled = parse_schedule({"schedule": loaded})
        ends = {
            (show.name, show.start.timestamp()): show.end.timestamp() for show in shows
        }
        for item in scheduled:
            entry = raw.get(item.entry, {})
            if (
                entry.get("startDate") == entry.get("endDate")
                and find_entry(once, {**entry, "id": None}) is not None
            ) or (index := find_entry(usual, entry)) is None:
                continue
            show = item.args[0] if item.is_show and item.args else None
            if show and usual[index].get("playlist") != show:
                continue  # The number is from before the schedule changed.
            name = describe_show(show) if show else describe(item)
            yield (
                name,
                item.start,
                ends.get((show or "", item.start), item.start),
                index,
            )

    @staticmethod
    def _find(
        items: list[tuple[str, float, float, int]],
        usual: list[Entry],
        name: str,
        at: float,
        end: int | None = None,
    ) -> int | None:
        """Find the entry of something that happens at a time, on any day."""
        second = second_of_day(at)
        for other, start, until, index in items:
            if (
                other == name
                and _same_time(second_of_day(start), second)
                and (end is None or _same_time(second_of_day(until), end))
            ):
                return index
        # What ran for the last time is in no list any more.
        text = f"{local(at):%H:%M:%S}"
        for index, entry in enumerate(usual):
            what = (
                describe_show(str(entry["playlist"]))
                if entry.get("playlist")
                else str(entry.get("command"))
                + (" (MultiSync)" if entry.get("multisyncCommand") else "")
            )
            if what == name and entry.get("startTime") == text:
                return index
        return None

    @staticmethod
    def _find_show(
        items: list[tuple[str, float, float, int]],
        usual: list[Entry],
        show: str,
        end: float,
    ) -> int | None:
        """Find the entry of a show by its end.

        For one that someone started early on a page of FPP.
        """
        name, second = describe_show(show), second_of_day(end)
        for other, _, until, index in items:
            if other == name and _same_time(second_of_day(until), second):
                return index
        found = [i for i, entry in enumerate(usual) if entry.get("playlist") == show]
        return found[0] if len(found) == 1 else None

    def apply_lasting(
        self, known: Known, usual: list[Entry], loaded: dict[str, Any]
    ) -> list[Entry]:
        """Return the schedule with the first change that is for good."""
        change = known.lasting[0]
        if not change.entries:
            items = list(self._items(known, usual, loaded))
            midnight = dt_util.start_of_local_day()
            moves = [
                (describe_show(change.show), change.start, change.end, None),
                *((name, second, None, by) for name, second, by in change.commands),
            ]
            for name, second, end, by in moves:
                at = (midnight + timedelta(seconds=second)).timestamp()
                index = self._find(items, usual, name, at, end)
                if index is None and by is None:
                    ends = (midnight + timedelta(seconds=change.end)).timestamp()
                    index = self._find_show(items, usual, change.show, ends)
                if index is None:
                    raise FppError(f"{name} is not in its schedule")
                entry = usual[index]
                if any(entry == before for before, _ in change.entries):
                    continue
                by_start = change.by_start if by is None else by
                by_end = change.by_end if by is None else by
                change.entries.append((entry, shift(entry, by_start, by_end)))
        found = list(usual)
        if all(after in found for _, after in change.entries) and not all(
            before in found for before, _ in change.entries
        ):
            return found  # The answer of FPP got lost.
        places = [
            (found.index(before), after)
            for before, after in change.entries
            if before in found
        ]
        for index, after in places:
            found[index] = after
        return found

    def patches(
        self, known: Known, usual: list[Entry], days: dict[int, list[Any]]
    ) -> dict[int, list[Entry]]:
        """Return the entries for one day. Add which days the usual ones leave out."""
        now = timestamp()
        once: dict[int, list[Entry]] = {}

        def add(
            entry: Entry | None, at: float, start: float, end: float, there: bool
        ) -> None:
            if entry is None or entry not in usual:
                return
            index = usual.index(entry)
            days.setdefault(index, []).append(local(at).date())
            if there:
                once.setdefault(index, []).append(
                    on_day(entry, local(start), local(end))
                )

        for move in sorted(known.moves, key=lambda move: move.start):
            if move.lasting:
                continue
            add(move.entry, move.usual_start, move.start, move.end, True)
            for step in move.steps:
                at = move.when(step)
                if step.command and at != step.at:
                    there = bool(step.told) or (not step.done and at > now + MARGIN)
                    add(step.entry, step.at, at, at, there)
        return once

    @callback
    def async_told(self, known: Known) -> None:
        """Remember that FPP has the new times."""
        now = timestamp()
        for move in known.moves:
            for step in move.steps:
                if (
                    step.command
                    and (step.entry or move.lasting)
                    and not step.done
                    and move.when(step) > now
                ):
                    step.told = step.told or now

    def missing(self, known: Known, loaded: dict[str, Any]) -> set[str]:
        """Return what FPP does not have at its new time."""
        now = timestamp()
        there = [
            (describe(item), item.start)
            for item in parse_schedule({"schedule": loaded})[1]
        ]
        return {
            step.name
            for move in known.moves
            for step in move.steps
            if step.command
            and not step.done
            and (move.lasting or (step.entry and move.when(step) != step.at))
            and move.when(step) > now + MARGIN
            and not any(
                step.name == name and abs(move.when(step) - at) <= MOMENT
                for name, at in there
            )
        }

    async def async_follow(
        self, entry: FppConfigEntry, known: Known, status: FppStatus
    ) -> None:
        """Stop a show that plays too soon, and move the end of one that runs."""
        client = entry.runtime_data.client
        now = timestamp()
        for move in known.moves:
            if not self._plays(move.show, status) or now >= move.over:
                continue
            assert status.show_end_planned
            if now < move.start - MOMENT:
                if abs(status.show_end_planned.timestamp() - move.end) > DAY / 2:
                    continue  # It is the one before.
                # The player came up before it could know the new time.
                await client.run_command(CMD_STOP)
                text = f"Stopped {move.show.removesuffix('.fseq')}, it starts later"
                self._skips.async_note(entry, False, text)
                self._skips.async_refresh(entry)
                continue
            if not status.show_end:
                continue
            left = round(move.end - status.show_end.timestamp())
            while abs(left) > 0:
                seconds = max(left, -MAX_BACK)
                answer = await client.run_command(CMD_EXTEND, seconds, 0)
                # This is no error to FPP.
                if "error" in answer.casefold():
                    raise FppError("the end of the show did not move")
                left -= seconds
                self._skips.async_refresh(entry)

    def change_days(
        self, days: dict[int, list[Any]], usual: list[Entry], loaded: dict[str, Any]
    ) -> dict[int, dict[str, Any]]:
        """Return how the usual entries leave out some days."""
        found = {}
        for index, out in days.items():
            end = next(
                (
                    int(other.get("endDateInt") or 0)
                    for other in loaded.get("entries") or []
                    if other.get("endDate") == usual[index].get("endDate")
                ),
                0,
            )
            found[index] = leave_out(usual[index], end or 20991231, out)
        return found


DATA_TIMES: HassKey[Times] = HassKey(f"{DOMAIN}_times")
