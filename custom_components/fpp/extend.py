"""Makes the running show longer, for one evening.

What follows a show has to wait as well: turning requests off, shutting the
controllers down, and automations that cut their power or turn the lights of the
house back on.

FPP moves the entries of its own schedule. The automations are those on the
dashboard card that run at a fixed time soon after the show, and those that
someone picked in the options. All others are left alone. Such an automation is
off for a moment around its usual time, and runs later. On every other
evening nothing here touches it, so it does not depend on this integration.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STOP,
    STATE_ON,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FppError, FppScheduled
from .const import (
    CMD_EXTEND,
    CMD_VIEWER_CONTROL_OFF,
    CMD_VIEWER_CONTROL_ON,
    CONF_LATER_AUTOMATIONS,
    DOMAIN,
    LOGGER,
    STATE_PLAYING,
)
from .coordinator import FppConfigEntry
from .early import DATA_EARLY
from .journal import DATA_JOURNALS
from .logs import FPP
from .moves import (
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
)

MAX_MINUTES = 120
# What starts this long after a show still belongs to it.
AFTER = timedelta(hours=2).total_seconds()
# The same for the automations on the card, which can be there for other reasons
SOON_AFTER = timedelta(hours=1).total_seconds()
# FPP needs a moment to load its schedule again.
MARGIN = 10
# How much further than the last entry to tell FPP to look
BEYOND = 30
# How long after its time something still makes sense, when Home Assistant was off
LATE = timedelta(hours=2).total_seconds()
# Requests that were turned off this long ago were turned off for this show.
JUST = timedelta(minutes=30).total_seconds()
# How often, and how many seconds apart, to look whether FPP moved everything
LOOKS = 8
LOOK_DELAY = 1.0

WAITING = "waiting"  # for its usual time
HELD = "held"  # off, around its usual time
DUE = "due"  # on again, and has to run


@dataclass(slots=True)
class Run:
    """An automation that has to run later."""

    entity_id: str
    at: float
    state: str = WAITING
    # Which trigger it is, for an automation that does other things at other times
    trigger: dict[str, Any] | None = None


@dataclass(slots=True)
class Extension:
    """What moved, with the times as they were."""

    # When the schedule ends the show, which also tells which show this is about
    end: float
    seconds: int = 0
    # Entries of FPP's schedule: what each does, and when
    items: list[tuple[str, float]] = field(default_factory=list)
    runs: list[Run] = field(default_factory=list)
    # When requests were turned off, if they are on again
    requests: float | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Extension:
        """Read it back."""
        return cls(
            data["end"],
            data["seconds"],
            [(name, at) for name, at in data["items"]],
            [Run(**run) for run in data["runs"]],
            data["requests"],
        )


@dataclass(slots=True)
class Plan:
    """What an extension would do."""

    known: Extension | None  # what was done before
    seconds: int  # in total
    scheduled: float  # when the show ends according to the schedule
    end: float  # the same, or later when someone used FPP's own page for that
    items: list[tuple[str, float]]
    runs: list[Run]
    requests: float | None
    # Up to when FPP has to move what is in its schedule. 0 for nothing.
    limit: int
    # Whether FPP still remembers the extension of an earlier show
    leftover: bool


class Extensions:
    """Makes shows longer, also over restarts of Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.extend")
        self._known: dict[str, Extension] = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._started = False

    async def async_load(self) -> None:
        """Read what still has to be done."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            self._known[entry_id] = Extension.from_dict(data)

    async def _async_save(self) -> None:
        # At once, because an automation must not stay off after a power cut.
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
            if cancel := self._timers.pop(entry.entry_id, None):
                cancel()
            if known := self._known.pop(entry.entry_id, None):
                for run in known.runs:
                    if run.state == HELD:
                        await async_turn(self._hass, run.entity_id, True)
                await self._async_save()

    # What to do

    async def _async_plan(
        self, entry: FppConfigEntry, minutes: int | None, on_card: Iterable[str]
    ) -> Plan:
        """Find out what has to move. None is for back to normal."""
        self._hass.data[DATA_EARLY].async_check_free(entry)
        if entry.state is not ConfigEntryState.LOADED:
            raise move_error("not_running")
        client = entry.runtime_data.client
        try:
            status, schedule = await asyncio.gather(
                client.get_status(), client.get_schedule()
            )
        except FppError as err:
            raise move_error("update_failed", error=str(err)) from err
        now = timestamp()
        if (
            not status.show_end
            or not status.show_end_planned
            or status.state != STATE_PLAYING
        ):
            raise move_error("extend_no_show")
        end = status.show_end.timestamp()
        if end - now < MARGIN:
            raise move_error("extend_too_late")

        scheduled = status.show_end_planned.timestamp()
        old = known = self._known.get(entry.entry_id)
        # Another show, or FPP forgot about it in a restart.
        if known and (
            known.end != scheduled or not 0 < known.seconds <= end - scheduled
        ):
            known = None
        before = known.seconds if known else 0
        end -= before
        seconds = before + minutes * 60 if minutes is not None else 0
        if seconds > MAX_MINUTES * 60:
            raise move_error("extend_too_long", minutes=str(MAX_MINUTES))

        # Moving another show would not move its end.
        following = min(
            (item.start for item in schedule if item.is_show and item.start > now),
            default=float("inf"),
        )
        until = min(end + AFTER, following - 1)
        if known:
            items = [item for item in known.items if item[1] + before > now]
        else:
            items = [
                (describe(item), item.start)
                for item in schedule
                if now < item.start <= until
            ]
        for _, at in items:
            if known and at <= now + MARGIN:
                # FPP would forget it, and never shut down for example.
                raise move_error(
                    "extend_again_too_late",
                    time=clock(min(when for _, when in known.items)),
                )
            if at <= now + MARGIN:
                raise move_error("extend_in_a_moment")
            if local(at).date() != local(at + seconds).date():
                # FPP forgets what it moved when the date changes.
                raise move_error("extend_midnight")
        last = max([end, *(at for _, at in items)])
        if last + seconds >= following:
            raise move_error("extend_next_show")

        runs = [Run(**asdict(run)) for run in old.runs] if old else []
        chosen = entry.options.get(CONF_LATER_AUTOMATIONS, [])
        listed = {(run.entity_id, run.at) for run in runs}
        for found in (
            *find_runs(self._hass, chosen, now, end + AFTER),
            # Also when it runs at the very moment that the show ends
            *find_runs(self._hass, on_card, max(now, end - 1), end + SOON_AFTER),
        ):
            if (found.entity_id, found.at) not in listed:
                listed.add((found.entity_id, found.at))
                runs.append(Run(found.entity_id, found.at, trigger=found.trigger))
        return Plan(
            known,
            seconds,
            scheduled,
            end,
            items,
            sorted(runs, key=lambda run: run.at),
            known.requests if known else self._just_off(entry, schedule, now),
            int(min(last + BEYOND, following) - now) if items else 0,
            bool(old and not known and old.items and old.seconds),
        )

    def _just_off(
        self, entry: FppConfigEntry, schedule: list[FppScheduled], now: float
    ) -> float | None:
        """Return when the schedule turned requests off for this show, if it did."""
        show = entry.runtime_data.show
        if (
            show is None
            or not show.last_update_success
            or show.data.viewer_control
            or CMD_VIEWER_CONTROL_ON not in entry.runtime_data.system.data.commands
        ):
            return None
        for item in schedule:
            # What ran is gone from the list. The one of tomorrow is there.
            if item.command == CMD_VIEWER_CONTROL_OFF:
                at = (local(item.start) - timedelta(days=1)).timestamp()
                if now - JUST < at <= now:
                    return at
        return None

    async def async_preview(
        self, entry: FppConfigEntry, minutes: int | None, on_card: Iterable[str] = ()
    ) -> dict[str, Any]:
        """Tell what an extension would do, or why there cannot be one."""
        try:
            plan = await self._async_plan(entry, minutes, on_card)
        except HomeAssistantError as err:
            return {"problem": str(err)}
        before = plan.known.seconds if plan.known else 0
        moves = [
            ("The show ends", plan.end, False),
            *((name, at, False) for name, at in plan.items),
            *((name_of(self._hass, run.entity_id), run.at, True) for run in plan.runs),
        ]
        now = timestamp()
        return {
            "extended": before // 60,
            "moves": [
                {
                    "name": name,
                    "from": at + before,
                    "to": max(at + plan.seconds, now),
                    "automation": automation,
                }
                for name, at, automation in sorted(moves, key=lambda move: move[1])
            ],
            # Until when requests that were off are on again
            "requests": plan.requests and max(plan.requests + plan.seconds, now),
        }

    # Doing it

    async def async_extend(
        self, entry: FppConfigEntry, minutes: int | None, on_card: Iterable[str] = ()
    ) -> None:
        """Make the show longer, or let it end at its usual time again."""
        async with self._locks[entry.entry_id]:
            plan = await self._async_plan(entry, minutes, on_card)
            added = plan.seconds - (plan.known.seconds if plan.known else 0)
            if not added:
                return
            if plan.leftover:
                # It would count twice. Loading the schedule clears it.
                await self._async_clear(entry)
            await self._async_tell_fpp(entry, plan, added)

            LOGGER.debug("The show of %s changed by %s seconds", entry.title, added)
            back_on = plan.requests is not None and not plan.known
            self._known[entry.entry_id] = Extension(
                plan.scheduled, plan.seconds, plan.items, plan.runs, plan.requests
            )
            await self._async_save()
            text = (
                f"Show extended by {plan.seconds // 60} minutes, "
                f"until {clock(plan.end + plan.seconds)}"
                if plan.seconds
                else f"Show ends at {clock(plan.end)} again"
            )
            self._hass.data[DATA_JOURNALS].async_add(entry, FPP, False, text)
        await self._async_work(entry.entry_id)

        if back_on:
            try:
                await self._async_requests(entry, CMD_VIEWER_CONTROL_ON)
            except HomeAssistantError as err:
                LOGGER.warning("Could not turn requests on again: %s", err)
        missing = await self._async_missing(entry, plan) if plan.items else []
        data = entry.runtime_data
        await data.status.async_refresh()
        await data.system.async_request_refresh()
        if missing:
            text = f"FPP did not move: {', '.join(missing)}"
            self._hass.data[DATA_JOURNALS].async_add(entry, FPP, True, text)
            raise move_error("extend_not_moved", names=", ".join(missing))

    async def _async_clear(self, entry: FppConfigEntry) -> None:
        try:
            await entry.runtime_data.client.reload_schedule()
        except FppError as err:
            raise move_error("update_failed", error=str(err)) from err
        await asyncio.sleep(2 * LOOK_DELAY)

    async def _async_tell_fpp(
        self, entry: FppConfigEntry, plan: Plan, added: int
    ) -> None:
        client = entry.runtime_data.client
        try:
            answer = await client.run_command(CMD_EXTEND, added, plan.limit)
        except FppError as err:
            # The answer may have got lost, and doing it twice would be wrong.
            try:
                end = (await client.get_status()).show_end
            except FppError:
                end = None
            if end is None or abs(end.timestamp() - plan.end - plan.seconds) > 2:
                raise move_error(
                    "command_not_sent", command=CMD_EXTEND, error=str(err)
                ) from err
            return
        # This is no error to FPP.
        if "error" in answer.casefold():
            raise move_error("extend_no_show")

    async def _async_missing(self, entry: FppConfigEntry, plan: Plan) -> list[str]:
        """Return what FPP did not move."""
        missing = [name for name, _ in plan.items]
        for _ in range(LOOKS):
            await asyncio.sleep(LOOK_DELAY)
            try:
                schedule = await entry.runtime_data.client.get_schedule()
            except FppError as err:
                LOGGER.debug("Could not read the schedule: %s", err)
                continue
            there = [(describe(item), item.start) for item in schedule]
            missing = [
                name
                for name, at in plan.items
                if not any(
                    name == other and abs(at + plan.seconds - start) <= 2
                    for other, start in there
                )
            ]
            if not missing:
                break
        return missing

    async def _async_requests(self, entry: FppConfigEntry, command: str) -> None:
        await entry.runtime_data.status.async_command(command)
        if show := entry.runtime_data.show:
            await show.async_request_refresh()

    # Later

    async def _async_work(self, entry_id: str) -> None:
        """Do what is due, and wait for the next thing."""
        if not self._started:
            return
        async with self._locks[entry_id]:
            if cancel := self._timers.pop(entry_id, None):
                cancel()
            if (known := self._known.get(entry_id)) is None:
                return
            for run in list(known.runs):
                try:
                    await self._async_step(known, run)
                except HomeAssistantError as err:
                    LOGGER.error("Could not run %s later: %s", run.entity_id, err)
                    if run in known.runs and run.state == DUE:
                        known.runs.remove(run)
            await self._async_requests_off(entry_id, known)

            now = timestamp()
            coming = [self._next(known, run) for run in known.runs]
            if known.requests:
                coming.append(known.requests + known.seconds)
            if not coming:
                # FPP remembers an extension until the date changes.
                coming.append(
                    dt_util.start_of_local_day(
                        local(known.end).date() + timedelta(days=1)
                    ).timestamp()
                )
                if coming[0] <= now:
                    del self._known[entry_id]
                    coming = []
            await self._async_save()
            if coming and self._started:
                self._async_wait(entry_id, max(min(coming), now + 1))

    @callback
    def _async_wait(self, entry_id: str, until: float) -> None:
        @callback
        def work(_: datetime) -> None:
            self._timers.pop(entry_id, None)
            self._hass.async_create_task(
                self._async_work(entry_id), f"fpp extension {entry_id}"
            )

        self._timers[entry_id] = async_track_point_in_utc_time(
            self._hass, work, dt_util.utc_from_timestamp(until)
        )

    @staticmethod
    def _next(known: Extension, run: Run) -> float:
        if run.state == WAITING:
            return run.at - HOLD
        if run.state == HELD:
            return run.at + HOLD
        return run.at + known.seconds

    async def _async_step(self, known: Extension, run: Run) -> None:
        """Take an automation as far as it can go now."""
        now = timestamp()
        on = self._hass.states.is_state(run.entity_id, STATE_ON)
        if run.state == WAITING and now >= run.at - HOLD:
            if not known.seconds or not on:
                # Back to normal, or someone turned it off.
                known.runs.remove(run)
                return
            # When Home Assistant was off at that time, there is nothing to hold.
            run.state = HELD if now < run.at + HOLD else DUE
            await self._async_save()
            if run.state == HELD:
                await async_turn(self._hass, run.entity_id, False)
        elif run.state == HELD and now < run.at + HOLD and on:
            await async_turn(self._hass, run.entity_id, False)
        if run.state == HELD and now >= run.at + HOLD:
            await async_turn(self._hass, run.entity_id, True)
            run.state = DUE
            await self._async_save()
        if run.state == DUE and now >= run.at + known.seconds:
            known.runs.remove(run)
            await self._async_save()
            if now > run.at + known.seconds + LATE:
                LOGGER.warning("It is too late to run %s", run.entity_id)
            elif self._hass.states.is_state(run.entity_id, STATE_ON):
                LOGGER.debug("Running %s now", run.entity_id)
                async_run(self._hass, run.entity_id, run.trigger)

    async def _async_requests_off(self, entry_id: str, known: Extension) -> None:
        if not known.requests or timestamp() < known.requests + known.seconds:
            return
        known.requests = None
        entry = self._hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            return
        try:
            await self._async_requests(entry, CMD_VIEWER_CONTROL_OFF)
        except HomeAssistantError as err:
            LOGGER.warning("Could not turn requests off: %s", err)


DATA_EXTENSIONS: HassKey[Extensions] = HassKey(f"{DOMAIN}_extensions")


async def async_setup_extensions(hass: HomeAssistant) -> None:
    """Read what still has to be done, and go on with it."""
    extensions = hass.data[DATA_EXTENSIONS] = Extensions(hass)
    await extensions.async_load()

    async def started(_: HomeAssistant) -> None:
        await extensions.async_start()

    async_at_started(hass, started)
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, extensions.async_stop)
