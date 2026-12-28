"""Starts a show early, for one day, with everything that comes before it.

Before a show, automations turn on the power of the controllers or turn the
lights of the house off, and FPP's schedule prepares things, such as opening
Remote Falcon for requests. When the show starts earlier, all of that has to
happen earlier too, by the same time and in the same order.

FPP cannot move the start of a show, only the end of one that plays. So this
runs those commands itself, and then has FPP start the next show of its
schedule, which still ends as usual. Later, the usual time of each comes. An
automation is off for a moment then. FPP leaves its own commands out: it
moves what the schedule still does before the usual start into the past.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, astuple, dataclass, field
from datetime import datetime, timedelta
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
from .api import FppClient, FppCommandError, FppError, FppScheduled, FppShow, FppStatus
from .check import DATA_CHECKS
from .const import (
    CMD_EXTEND,
    CMD_NEXT_SCHEDULED,
    CMD_SHUTDOWN,
    CONF_ALERT_PROBLEMS,
    DOMAIN,
    LOGGER,
    STATE_IDLE,
)
from .coordinator import FppConfigEntry
from .journal import DATA_JOURNALS
from .logs import FPP
from .moves import (
    DATA_MOVED,
    HOLD,
    async_run,
    async_turn,
    clock,
    describe,
    find_runs,
    local,
    move_error,
    name_of,
    timestamp,
    without_repeating,
)

# FPP can shift its schedule by 12 hours at most.
MAX_EARLY = timedelta(hours=11).total_seconds()
# Moving it by less than this is not worth it.
MIN_EARLY = 60
# FPP takes an end that is this much earlier in one command
MAX_BACK = 3 * 60 * 60
# How far into the past to move what must not run again
PAST = 90
# FPP runs a command itself if its usual time is up to this long after the new
# start, because only then it can be told to leave something out.
SOON = 15
# When FPP must have run a command of its schedule
MOMENT = 2
# What follows a show belongs to that one for this long
AFTER = timedelta(hours=2).total_seconds()
# How long controllers take to start, for telling when the show can begin
BOOT = 4 * 60
# Ask a controller that does not answer again after this,
RETRY = 10
# say that the show has to wait for it after this,
PATIENCE = timedelta(minutes=5).total_seconds()
# and give up after this.
GIVE_UP = timedelta(minutes=30).total_seconds()
# Home Assistant itself tries less and less often to set up a controller.
SETUP_PAUSE = 30
# Commands of a plugin can be missing for a moment after FPP starts.
TRIES = 4
# The usual start is so close that the schedule can do it.
CLOSE = 5
# When the shift of FPP's schedule is surely over
CLEAR = 30
# A show can take a moment to start.
START_TRIES = 10

# How far it is
PLANNED = "planned"
STARTED = "started"  # FPP was told to start
CLEAN = "clean"  # it plays, and FPP forgets earlier shifts
AHEAD = "ahead"  # the end is later for a moment
SKIPPED = "skipped"  # the commands of the schedule are in the past
OVER = "over"  # stopped before its usual time
DONE = "done"  # and FPP is back to normal

# Whether an automation still has to be off around its usual time
WAITING = "waiting"
HELD = "held"
FREE = "free"


@dataclass(slots=True)
class Step:
    """Something that happens before the show."""

    name: str
    at: float  # the usual time
    entity_id: str | None = None
    trigger: dict[str, Any] | None = None
    # Or a command of FPP's schedule
    command: FppScheduled | None = None
    done: bool = False
    hold: str = WAITING
    tries: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Step:
        """Read it back."""
        if data["command"]:
            data["command"] = FppScheduled(
                **{**data["command"], "args": tuple(data["command"]["args"])}
            )
        return cls(**data)

    @property
    def key(self) -> tuple[str, float]:
        """Return what makes it the same."""
        return self.entity_id or self.name, self.at


@dataclass(slots=True)
class Early:
    """A show that starts early."""

    show: str
    usual: float
    start: float
    end: float
    steps: list[Step] = field(default_factory=list)
    phase: str = PLANNED
    tries: int = 0
    # Since when it waits for the controller, and whether someone was told
    since: float | None = None
    told: bool = False
    set_up: float = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Early:
        """Read it back."""
        return cls(
            **{**data, "steps": [Step.from_dict(step) for step in data["steps"]]}
        )

    def is_left_to_fpp(self, step: Step) -> bool:
        """Return whether FPP runs a command before the show anyway."""
        return step.command is not None and step.at <= self.start + SOON

    def when(self, step: Step) -> float:
        """Return when something happens instead."""
        if self.is_left_to_fpp(step):
            return step.at
        return step.at - (self.usual - self.start)


class EarlyStarts:
    """Starts shows early, also over restarts of Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.early")
        self._known: dict[str, Early] = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._moved = hass.data.setdefault(DATA_MOVED, {})
        self._started = False

    async def async_load(self) -> None:
        """Read what still has to be done."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            known = self._known[entry_id] = Early.from_dict(data)
            self._moved[entry_id] = known.usual, known.start

    async def _async_save(self) -> None:
        # At once: nothing may happen twice, and no automation may stay off.
        await self._store.async_save(
            {key: asdict(known) for key, known in self._known.items()}
        )

    async def async_start(self) -> None:
        """Go on, once the automations are there."""
        self._started = True
        for entry_id in list(self._known):
            await self._async_work(entry_id)

    @callback
    def async_stop(self, _: Event) -> None:
        """End with Home Assistant."""
        self._started = False
        while self._timers:
            self._timers.popitem()[1]()

    async def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed, but no automation."""
        async with self._locks[entry.entry_id]:
            if known := self._known.get(entry.entry_id):
                await self._async_drop(entry.entry_id, known)

    def usual_start(self, entry: FppConfigEntry) -> datetime | None:
        """Return when the schedule starts a show that starts early."""
        known = self._known.get(entry.entry_id)
        if known is None or known.phase != PLANNED:
            return None
        return dt_util.utc_from_timestamp(known.usual)

    @callback
    def async_check_free(self, entry: FppConfigEntry) -> None:
        """Raise an error while FPP leaves out what comes before the usual start.

        FPP adds up shifts of its schedule, so there can only be one.
        """
        known = self._known.get(entry.entry_id)
        if known and known.phase not in (PLANNED, OVER, DONE):
            at = known.usual + CLEAR + 60
            raise move_error("extend_started_early", time=clock(at))

    # What to do

    async def _async_plan(
        self, entry: FppConfigEntry, start: float | None, on_card: Iterable[str]
    ) -> tuple[Early, bool]:
        """Find out what comes before the show, and if the player is there."""
        now = timestamp()
        old = self._known.get(entry.entry_id)
        if old and old.phase != PLANNED:
            raise move_error("early_playing")
        checks = self._hass.data[DATA_CHECKS].get(entry)
        shows, commands = checks.shows, checks.commands
        there = False
        if entry.state is ConfigEntryState.LOADED:
            client = entry.runtime_data.client
            try:
                status = await client.get_status()
                if status.running:
                    shows, scheduled = await client.get_shows()
                    commands = without_repeating(scheduled)
                    there = True
            except FppError as err:
                LOGGER.debug("Planning without %s: %s", entry.title, err)
            if there and status.state != STATE_IDLE:
                raise move_error("early_playing")
        show = min(
            (self._as_scheduled(old, show) for show in shows),
            key=lambda show: (show.start.timestamp() <= now, show.start),
            default=None,
        )
        if (
            show is None
            or (usual := show.start.timestamp()) <= now
            or local(usual).date() != local(now).date()
        ):
            raise move_error("early_no_show")
        if commands is None:
            raise move_error("early_unknown", name=entry.title)

        if start is None:
            start = old.start if old else usual
        elif start < now - MIN_EARLY:
            raise move_error("early_past")
        elif start > usual - MIN_EARLY:
            raise move_error("early_not_earlier", time=clock(usual))
        elif usual - start > MAX_EARLY:
            raise move_error("early_too_early", hours=str(round(MAX_EARLY / 3600)))
        else:
            start = max(start, now)

        steps = [
            Step(
                name_of(self._hass, found.entity_id),
                found.at,
                entity_id=found.entity_id,
                trigger=found.trigger,
            )
            for found in find_runs(self._hass, on_card, now, usual)
        ]
        steps += [
            Step(describe(item), item.start, command=item)
            for item in commands
            # Never before a show
            if now < item.start <= usual and item.command != CMD_SHUTDOWN
        ]
        self._check_last_show(checks.ended, usual, now, steps)
        # What was done for this show before someone chose another time
        done = (
            [step for step in old.steps if step.done]
            if old and abs(old.usual - usual) <= MOMENT
            else []
        )
        keys = {step.key for step in done}
        steps = [*done, *(step for step in steps if step.key not in keys)]
        steps.sort(key=lambda step: (step.at, step.command is not None))
        name = show.name.removesuffix(".fseq")
        return Early(name, usual, start, show.end.timestamp(), steps), there

    @staticmethod
    def _as_scheduled(old: Early | None, show: FppShow) -> FppShow:
        """Undo a new start in what is remembered of the schedule."""
        if old and abs(show.start.timestamp() - old.start) <= MOMENT:
            return FppShow(show.name, dt_util.utc_from_timestamp(old.usual), show.end)
        return show

    @staticmethod
    def _check_last_show(
        ended: float | None, usual: float, now: float, steps: list[Step]
    ) -> None:
        """Raise an error if something still follows the last show.

        Such as turning off the power: that must not happen before this one.
        """
        if not ended:
            return
        until = min(ended + AFTER, (ended + usual) / 2)
        if left := [step for step in steps if step.at <= until]:
            raise move_error(
                "early_last_show",
                name=left[0].name,
                time=clock(max(step.at for step in left) + 60),
            )

    async def async_preview(
        self, entry: FppConfigEntry, start: float | None, on_card: Iterable[str] = ()
    ) -> dict[str, Any]:
        """Tell what would happen before the show, or why it cannot be early."""
        planned = self._known.get(entry.entry_id)
        try:
            plan, there = await self._async_plan(entry, start, on_card)
        except HomeAssistantError as err:
            return {"problem": str(err)}
        now = timestamp()
        # One after the other, and commands only once the player is up
        at, ready = 0.0, 0.0 if there else None
        moves = []
        for step in plan.steps:
            if not step.done:
                at = max(at, plan.when(step), now)
                if ready is None:
                    ready = at + BOOT
                if step.command:
                    at = max(at, ready)
            moves.append(
                {
                    "name": step.name,
                    "from": step.at,
                    "to": None if step.done else at,
                    "automation": step.entity_id is not None,
                }
            )
        begins = max(at, plan.start, now + BOOT if ready is None else ready)
        moves.append(
            {
                "name": "The show starts",
                "from": plan.usual,
                "to": begins,
                "automation": False,
            }
        )
        return {
            "show": plan.show,
            "usual": plan.usual,
            "end": plan.end,
            "start": planned.start if planned else None,
            "off": not there,
            # When it has to wait for controllers that are off now
            "late": begins > plan.start + MIN_EARLY,
            "moves": moves,
        }

    # Doing it

    async def async_start_early(
        self, entry: FppConfigEntry, start: float, on_card: Iterable[str] = ()
    ) -> None:
        """Start the next show at another time, today only."""
        key = entry.entry_id
        async with self._locks[key]:
            plan, _ = await self._async_plan(entry, start, on_card)
            old = self._known.get(key)
            self._known[key] = plan
            await self._async_save()
            self._move(entry, old.start if old else plan.usual, plan.start, plan.usual)
            self._note(
                entry,
                False,
                f"{plan.show} starts at {clock(plan.start)} today"
                f" instead of {clock(plan.usual)}",
            )
        await self._async_work(key)
        self._refresh(entry)

    async def async_cancel(self, entry: FppConfigEntry) -> None:
        """Let the show start at its usual time."""
        key = entry.entry_id
        async with self._locks[key]:
            if (known := self._known.get(key)) is None:
                return
            if known.phase != PLANNED:
                raise move_error("early_playing")
            await self._async_drop(key, known)
            text = f"{known.show} starts at {clock(known.usual)} again"
            self._note(entry, False, text)
        self._refresh(entry)

    @callback
    def _move(
        self, entry: FppConfigEntry, before: float, start: float, usual: float
    ) -> None:
        """Have everything else expect the show at another time."""
        if start == usual:
            self._moved.pop(entry.entry_id, None)
        else:
            self._moved[entry.entry_id] = usual, start
        self._hass.data[DATA_CHECKS].async_move(
            entry,
            dt_util.utc_from_timestamp(before),
            dt_util.utc_from_timestamp(start),
        )

    @callback
    def _refresh(self, entry: FppConfigEntry) -> None:
        if entry.state is not ConfigEntryState.LOADED:
            return
        data = entry.runtime_data
        for coordinator in (data.status, data.system):
            entry.async_create_task(self._hass, coordinator.async_request_refresh())

    @callback
    def _note(self, entry: FppConfigEntry, problem: bool, text: str) -> None:
        self._hass.data[DATA_JOURNALS].async_add(entry, FPP, problem, text)

    async def _async_drop(self, entry_id: str, known: Early) -> None:
        """End it, whatever is left of it."""
        if cancel := self._timers.pop(entry_id, None):
            cancel()
        for step in known.steps:
            if step.hold == HELD and step.entity_id:
                await async_turn(self._hass, step.entity_id, True)
        del self._known[entry_id]
        self._moved.pop(entry_id, None)
        await self._async_save()
        if entry := self._hass.config_entries.async_get_entry(entry_id):
            self._move(entry, known.start, known.usual, known.usual)

    async def _async_fail(
        self, entry: FppConfigEntry, known: Early, reason: str
    ) -> None:
        """Give up. The schedule starts the show at its usual time."""
        await self._async_drop(entry.entry_id, known)
        self._note(entry, True, f"{known.show} did not start early: {reason}")
        lines = [f"{known.show} did not start early.", f"{reason}."]
        if timestamp() < known.usual:
            lines.append(f"The schedule starts it at {clock(known.usual)}.")
        async_send(self._hass, entry, CONF_ALERT_PROBLEMS, "Light show problem", lines)
        self._refresh(entry)

    # Step by step

    async def _async_work(self, entry_id: str) -> None:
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
            coming = [await self._async_go_on(entry, known)]
            if self._known.get(entry_id) is not known:
                return  # It gave up.
            coming += [await self._async_hold(step) for step in known.steps]
            await self._async_save()
            if times := [at for at in coming if at is not None]:
                self._async_wait(entry_id, max(min(times), timestamp() + 1))
            else:
                await self._async_drop(entry_id, known)

    @callback
    def _async_wait(self, entry_id: str, until: float) -> None:
        if not self._started:
            return

        @callback
        def work(_: datetime) -> None:
            self._timers.pop(entry_id, None)
            self._hass.async_create_task(
                self._async_work(entry_id), f"fpp early show {entry_id}"
            )

        self._timers[entry_id] = async_track_point_in_utc_time(
            self._hass, work, dt_util.utc_from_timestamp(until)
        )

    async def _async_hold(self, step: Step) -> float | None:
        """Keep an automation that ran early from running at its usual time."""
        if step.entity_id is None or not step.done or step.hold == FREE:
            return None
        now = timestamp()
        if now < step.at - HOLD:
            return step.at - HOLD
        try:
            if now < step.at + HOLD:
                if self._hass.states.is_state(step.entity_id, STATE_ON):
                    step.hold = HELD
                    await self._async_save()
                    await async_turn(self._hass, step.entity_id, False)
                elif step.hold == WAITING:
                    step.hold = FREE  # Someone turned it off.
                    return None
                return step.at + HOLD
            if step.hold == HELD:
                await async_turn(self._hass, step.entity_id, True)
        except HomeAssistantError as err:
            LOGGER.error("Could not hold %s: %s", step.entity_id, err)
        step.hold = FREE
        return None

    async def _async_go_on(self, entry: FppConfigEntry, known: Early) -> float | None:
        """Take the show as far as it can go now. Return when to look again."""
        if known.phase == PLANNED:
            return await self._async_prepare(entry, known)
        now = timestamp()
        if known.phase == DONE:
            return None
        if known.phase == OVER:
            if now < known.end + CLOSE:
                return known.end + CLOSE
        elif known.phase == SKIPPED and now < known.usual + CLEAR:
            return known.usual + CLEAR
        if now > known.end + GIVE_UP:
            return None
        if (status := await self._async_ask(entry)) is None:
            return now + RETRY
        try:
            return await self._async_leave_out(entry, known, status)
        except FppError as err:
            LOGGER.debug("Asking %s again: %s", entry.title, err)
            known.tries += 1
            if known.tries == TRIES and now < known.usual:
                self._note(
                    entry,
                    True,
                    "FPP may run again what usually comes before the show, because"
                    f" its schedule could not be moved: {err}",
                )
            return now + RETRY

    async def _async_ask(self, entry: FppConfigEntry) -> FppStatus | None:
        """Return the state of the player, if FPP runs."""
        if entry.state is not ConfigEntryState.LOADED:
            return None
        try:
            status = await entry.runtime_data.client.get_status()
        except FppError:
            return None
        if not status.running:
            return None
        if not entry.runtime_data.status.last_update_success:
            # It just came up, and everyone else can know that too.
            self._refresh(entry)
        return status

    async def _async_prepare(self, entry: FppConfigEntry, known: Early) -> float | None:
        """Do what comes before the show, one after the other, and start it."""
        for step in known.steps:
            now = timestamp()
            if now >= known.usual - CLOSE:
                break
            if step.done:
                continue
            at = known.when(step)
            if known.is_left_to_fpp(step):
                at += MOMENT
            if now < at:
                return at
            if step.entity_id:
                step.done = True
                if now >= step.at:
                    step.hold = FREE  # It just ran by itself.
                    continue
                await self._async_save()
                if self._hass.states.is_state(step.entity_id, STATE_ON):
                    async_run(self._hass, step.entity_id, step.trigger)
                    self._note(entry, False, f"Ran {step.name} early")
                else:
                    step.hold = FREE
                continue
            if (status := await self._async_ask(entry)) is None:
                return await self._async_be_patient(entry, known)
            known.since = None
            if not (
                known.is_left_to_fpp(step)
                and (status.up_since is None or status.up_since < step.at - 1)
            ):
                try:
                    await self._async_command(entry, step)
                except FppError as err:
                    step.tries += 1
                    if step.tries < TRIES:
                        return now + RETRY
                    self._note(entry, True, f"Could not run {step.name} early: {err}")
            step.done = True
            await self._async_save()

        now = timestamp()
        if now >= known.usual - CLOSE:
            await self._async_fail(entry, known, f"{entry.title} was not ready in time")
            return None
        if now < known.start:
            return known.start
        status = await self._async_ask(entry)
        if status is None:
            return await self._async_be_patient(entry, known)
        if not self._is_it(known, status):
            coming = status.next_start and status.next_start.timestamp()
            if coming is None or abs(coming - known.usual) > MOMENT:
                # Right after FPP starts, its clock can be wrong.
                return await self._async_be_patient(
                    entry, known, "The schedule of FPP has changed"
                )
            client = entry.runtime_data.client
            try:
                for show in (await client.get_shows())[0]:
                    if show.start == status.next_start:
                        known.end = show.end.timestamp()
                await client.run_command(CMD_NEXT_SCHEDULED)
            except FppError as err:
                LOGGER.debug("%s may not have started the show: %s", entry.title, err)
                return await self._async_be_patient(entry, known, str(err))
        known.phase, known.tries = STARTED, 0
        return now + MOMENT

    @staticmethod
    def _is_it(known: Early, status: FppStatus) -> bool:
        """Return whether the show plays, started by the schedule."""
        return (
            status.show_end_planned is not None
            and abs(status.show_end_planned.timestamp() - known.end) <= MOMENT
        )

    async def _async_command(self, entry: FppConfigEntry, step: Step) -> None:
        assert step.command
        await entry.runtime_data.client.run_scheduled(step.command)

    async def _async_be_patient(
        self, entry: FppConfigEntry, known: Early, reason: str | None = None
    ) -> float | None:
        """Wait for the controller, but not forever."""
        now = timestamp()
        known.since = known.since or now
        waited = now - max(known.since, known.start)
        reason = reason or f"{entry.title} does not answer"
        if waited > GIVE_UP:
            await self._async_fail(entry, known, reason)
            return None
        if waited > PATIENCE and not known.told:
            known.told = True
            self._note(entry, True, f"{known.show} still has to wait: {reason}")
        if (
            entry.state is ConfigEntryState.SETUP_RETRY
            and now - known.set_up >= SETUP_PAUSE
        ):
            known.set_up = now
            self._hass.config_entries.async_schedule_reload(entry.entry_id)
        return now + RETRY

    async def _async_leave_out(
        self, entry: FppConfigEntry, known: Early, status: FppStatus
    ) -> float | None:
        """Have FPP leave out what its schedule still does before the usual start.

        FPP can move the end of a show together with all that its schedule does
        up to some time. So first only the end moves, to be later, and then
        both move back. The end is as before, and the commands are in the past.
        """
        client = entry.runtime_data.client
        now = timestamp()
        if known.phase in (SKIPPED, OVER):
            # The shift is still there, and would count for the next one.
            if known.phase == SKIPPED and not self._is_it(known, status):
                # Loading the schedule would start the show once more.
                known.phase = OVER
                return known.end + CLOSE
            await client.reload_schedule()
            known.phase = DONE
            return None
        if not self._is_it(known, status):
            known.tries += 1
            if known.tries < (START_TRIES if known.phase == STARTED else TRIES):
                return now + MOMENT
            if known.phase == STARTED:
                await self._async_fail(entry, known, "FPP did not start it")
                return None
            known.phase = OVER  # stopped right away
            return known.end + CLOSE
        if known.phase == STARTED:
            self._refresh(entry)
            await client.reload_schedule()
            known.phase, known.tries = CLEAN, 0
            return now + MOMENT + 1

        assert status.show_end and status.show_end_planned
        # By the clock of FPP, which can be a little different
        there = status.clock or now
        ahead = round((status.show_end - status.show_end_planned).total_seconds())
        if known.phase == CLEAN and there >= known.usual:
            known.phase = DONE  # Nothing is left to leave out.
            return None
        if known.phase == CLEAN and ahead <= 0:
            seconds = round(known.usual - there + PAST)
            await self._async_shift(client, seconds, 0)
            known.phase = AHEAD
            await self._async_save()
            status = await client.get_status()
            if not status.show_end or not status.show_end_planned:
                return now + MOMENT
            ahead = round((status.show_end - status.show_end_planned).total_seconds())
        known.phase = AHEAD
        while ahead > 0:
            back = min(ahead, MAX_BACK)
            limit = max(round(known.usual - there) + 1, 0)
            await self._async_shift(client, -back, limit)
            ahead -= back
        known.phase = SKIPPED
        await self._async_save()
        await self._async_look(entry, known)
        return known.usual + CLEAR

    @staticmethod
    async def _async_shift(client: FppClient, seconds: int, limit: int) -> None:
        answer = await client.run_command(CMD_EXTEND, seconds, limit)
        # This is no error to FPP.
        if "error" in answer.casefold():
            raise FppCommandError(answer)

    async def _async_look(self, entry: FppConfigEntry, known: Early) -> None:
        """Tell if FPP runs something again."""
        await asyncio.sleep(LOOK_DELAY)
        client = entry.runtime_data.client
        try:
            _, scheduled = await client.get_shows()
        except FppError as err:
            LOGGER.debug("Could not read the schedule: %s", err)
            return
        ran = {astuple(step.command)[:3] for step in known.steps if step.command}
        again = [
            describe(item)
            for item in without_repeating(scheduled)
            if timestamp() < item.start and astuple(item)[:3] in ran
        ]
        if again:
            self._note(entry, True, f"FPP will run this again: {', '.join(again)}")
        self._refresh(entry)


# FPP loads its schedule within a second or two.
LOOK_DELAY = 2.0

DATA_EARLY: HassKey[EarlyStarts] = HassKey(f"{DOMAIN}_early")


async def async_setup_early(hass: HomeAssistant) -> None:
    """Read what still has to be done, and go on with it."""
    early = hass.data[DATA_EARLY] = EarlyStarts(hass)
    await early.async_load()

    async def started(_: HomeAssistant) -> None:
        await early.async_start()

    async_at_started(hass, started)
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, early.async_stop)
