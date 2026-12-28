"""An evening with a show, on a player that only has power sometimes."""

from collections.abc import AsyncGenerator
import copy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import time
from typing import Any
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, callback
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp.journal import DATA_JOURNALS
from custom_components.fpp.schedule import is_in_range
from custom_components.fpp.skip import Skips

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import async_fire_time_changed

ZONE = ZoneInfo("US/Pacific")  # of Home Assistant in tests
CARD = ["automation.outlets", "automation.lights", "automation.lights_on"]
OFF, PURGE, ON = "Interrupt Off", "Purge", "Control On"
CONTROL_OFF = "Remote Falcon - Turn Viewer Control Off"
SHOW = "Christmas"
BOOT = 180
# A usual evening, in the order in which it happens
EVENING = [
    ("Outlets", "17:15:00"),
    (OFF, "17:23:00"),
    (PURGE, "17:24:00"),
    (ON, "17:25:00"),
    ("Lights", "17:29:30"),
    ("show", "17:30:00"),
    (PURGE, "21:58:00"),
    ("end", "21:59:00"),
    ("Lights on", "22:01:00"),
    ("Shutdown", "22:15:00"),
]


def at(clock: str, days: int = 0) -> int:
    """Return a time on the day of the tests."""
    parts = [*map(int, clock.split(":")), 0]
    day = datetime(2026, 12, 27, *parts[:3], tzinfo=ZONE)
    return int((day + timedelta(days=days)).timestamp())


def clock(when: float) -> str:
    return f"{dt_util.as_local(dt_util.utc_from_timestamp(when)):%H:%M:%S}"


def entry(what: str, start: str, end: str | None = None, **more: Any) -> dict[str, Any]:
    """Return an entry of schedule.json."""
    return {
        "enabled": 1,
        "playlist": what if end else "",
        "command": "" if end else what,
        "args": [],
        "day": 7,
        "startTime": f"{start}:00",
        "startTimeOffset": 0,
        "endTime": f"{end or start}:00",
        "endTimeOffset": 0,
        "startDate": "2026-11-27",
        "endDate": "2027-01-06",
        "repeat": 1 if end else 0,
        **more,
    }


def number(text: str) -> int:
    return int(text.replace("-", ""))


@dataclass
class Item:
    """An occurrence of an entry, as Scheduler.cpp has them."""

    name: str
    start: int
    end: int
    is_show: bool
    entry: int


class Scheduler(FakeFpp):
    """Runs its schedule as Scheduler.cpp does. It only has power sometimes."""

    usual_file = [
        entry(OFF, "17:23"),
        entry(PURGE, "17:24"),
        entry(ON, "17:25"),
        entry(SHOW, "17:30", "21:59"),
        entry(PURGE, "21:58"),
        entry("Shutdown", "22:15"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.extra_commands = [OFF, PURGE, ON]
        self.file = copy.deepcopy(self.usual_file)
        self.log: list[tuple[str, str]] = []
        self.ran: set[tuple[int, int]] = set()  # shows, by their times
        self.stopped: int | None = None  # the start of one that was stopped by hand
        self.origin: tuple[int, int] = (0, 0)  # the times of what plays
        self.origin_entry = 0
        self.up_at = 0.0  # when FPP started
        self.last = time.time()
        self.power = True
        self.load_schedule()

    def switch(self, on: bool) -> None:
        """Give it power, or cut it off."""
        if on and not self.power:
            self.up_at = time.time() + BOOT
        if not on:
            self.off = True
            self.idle()
        self.power = on

    def load_schedule(self) -> None:
        now = time.time()
        today = datetime.fromtimestamp(now, ZONE).date()
        self.runs: list[Item] = []
        self.file_entries = []
        for index, item in enumerate(
            item for item in getattr(self, "file", []) if "bad" not in item
        ):
            self.file_entries.append(
                {
                    **item,
                    "id": index,
                    "startTimeStr": item["startTime"],
                    "endTimeStr": item["endTime"],
                    "startDateInt": number(item["startDate"]),
                    "endDateInt": number(item["endDate"]),
                }
            )
            for more in range(-1, 9):
                on = today + timedelta(days=more)
                if not item["enabled"] or not is_in_range(
                    number(on.isoformat()),
                    number(item["startDate"]),
                    number(item["endDate"]),
                ):
                    continue
                ahead = (on - date(2026, 12, 27)).days
                start, end = at(item["startTime"], ahead), at(item["endTime"], ahead)
                if end < start:
                    end = at(item["endTime"], ahead + 1)
                if end < now:
                    continue
                name = item["playlist"] or item["command"]
                self.runs.append(Item(name, start, end, bool(item["playlist"]), index))
        self.runs.sort(key=lambda item: (item.start, item.entry))

    def listed(self) -> list[dict[str, Any]]:
        """Return what /api/fppd/schedule has."""
        now = time.time()
        found = [
            {
                "command": "Start Playlist" if item.is_show else item.name,
                "args": [item.name, "true", "false"] if item.is_show else [],
                "startTime": item.start,
                "endTime": item.end,
                "id": item.entry,
            }
            for item in self.runs
            if (
                (item.start, item.end) not in self.ran
                if item.is_show
                else item.start > now
            )
        ]
        if self.state != "idle" and self.show_planned:
            assert self.playlist
            args = [self.playlist]
            times = {"startTime": self.origin[0], "endTime": self.show_end}
            found.insert(
                0,
                {
                    "command": "Start Playlist",
                    "args": args,
                    "id": self.origin_entry,
                    **times,
                },
            )
        return found

    def tick(self) -> None:
        """Do what the schedule does by now."""
        now = time.time()
        if self.off and self.power and now >= self.up_at:
            self.off, self.ran, self.stopped = False, set(), None
            self.last = now
            self.load_schedule()
        if self.off:
            return
        for item in self.runs:
            if not item.is_show and self.last < item.start <= now:
                self.log.append((item.name, clock(now)))
        if self.state != "idle" and self.show_end and now >= self.show_end:
            self.log.append(("end", clock(now)))
            self.idle()
            # The schedule still wants what is not over.
            self.ran = {times for times in self.ran if times[1] <= now}
        for item in self.runs:
            if not item.is_show or item.start > now:
                continue
            times = item.start, item.end
            if times in self.ran:
                continue
            if item.end <= now or self.stopped == item.start:
                self.ran.add(times)
            elif self.state != "idle":
                if self.playlist == item.name and item.end in (
                    self.show_planned,
                    self.show_end,
                ):
                    self.ran.add(times)
            else:
                self.play(item.name)
                self.show_end = self.show_planned = item.end
                self.origin, self.origin_entry = times, item.entry
                self.ran.add(times)
                self.log.append(("show", clock(now)))
        self.last = now

    def extend(self, seconds: int, limit: int) -> str:
        if not -3 * 3600 <= seconds <= 12 * 3600:
            return "Error extending Schedule"
        return super().extend(seconds, limit)

    def _command(self, body: dict[str, Any]) -> Any:
        now = clock(time.time())
        if body["command"] == "Stop Now":
            self.log.append(("stopped", now))
            self.stopped = self.origin[0]
            self.idle()
        elif body["command"] in (OFF, PURGE, ON, CONTROL_OFF, "Shutdown"):
            self.log.append((f"early {body['command']}", now))
        return super()._command(body)

    def status(self) -> dict[str, Any]:
        data = super().status()
        now = time.time()
        coming = [
            item
            for item in self.runs
            if item.is_show and (item.start, item.end) not in self.ran
        ]
        data["uptimeTotalSeconds"] = int(now - self.up_at)
        data["scheduler"]["nextPlaylist"] = {
            "playlistName": coming[0].name if coming else "None",
            "scheduledStartTime": coming[0].start if coming else 0,
        }
        if playing := data["scheduler"].get("currentPlaylist"):
            playing["currentTime"] = int(now)
        return data


def automation(alias: str, clock: str) -> dict[str, Any]:
    return {
        "id": alias,
        "alias": alias,
        "triggers": [{"trigger": "time", "at": clock}],
        "actions": [{"event": "ran", "event_data": {"what": alias}}],
    }


class Day:
    """Lets the time of a day pass."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass = hass
        self.freezer = freezer
        self.log: list[tuple[str, str]] = []
        self.waits: list[float] = []
        self.player = Scheduler
        self.polls = True

    async def begin(self, when: str, power: bool, **options: Any) -> Any:
        self.freezer.move_to(dt_util.utc_from_timestamp(at(when)))
        self.fpp = self.player()
        await self.fpp.start()
        assert await async_setup_component(
            self.hass,
            "automation",
            {
                "automation": [
                    automation("Outlets", "17:15:00"),
                    automation("Lights", "17:29:30"),
                    automation("Lights on", "22:01:00"),
                    automation("Doors", "17:10:00"),
                ]
            },
        )

        @callback
        def ran(event: Any) -> None:
            what = event.data["what"]
            self.log.append((what, clock(time.time())))
            if what == "Outlets":
                self.fpp.switch(True)

        self.hass.bus.async_listen("ran", ran)
        self.entry = await add(
            self.hass, self.fpp, options={"check_minutes": 0, **options}
        )
        if not power:
            self.fpp.switch(False)
            await self.until(when, 40)
        self.fpp.log = self.log
        return self

    async def until(self, when: str, more: int = 0) -> None:
        """Go from one thing that happens to the next."""
        end = at(when) + more
        while (now := time.time()) < end:
            fpp = self.fpp
            coming = [
                end,
                now + (900 if self.polls else 300),
                *self.waits,
                fpp.up_at,
                *(
                    at(clock, days)
                    for clock in ("17:10", "17:15", "17:29:30", "22:01")
                    for days in range(3)
                ),
                *(second for item in fpp.runs for second in (item.start, item.end)),
                fpp.show_end or 0,
            ]
            then = max(min(at for at in coming if at > now), now + 1)
            self.freezer.move_to(dt_util.utc_from_timestamp(then))
            fpp.tick()
            async_fire_time_changed(self.hass)
            if self.polls:
                # Timers of coordinators do not follow the time of a test.
                await self.entry.runtime_data.status.async_refresh()
            await self.hass.async_block_till_done()
            fpp.tick()

    def texts(self) -> list[str]:
        return [
            item.text
            for item in self.hass.data[DATA_JOURNALS].get(self.entry).happenings
        ]


@pytest.fixture
async def day(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[Day]:
    # Before a test asks for a token, which is only good for half an hour
    freezer.move_to(dt_util.utc_from_timestamp(at("13:55")))
    new = Day(hass, freezer)

    monkeypatch.setattr("custom_components.fpp.skip.LOOK_DELAY", 0)

    wait = Skips._async_wait

    def tell(self: Any, entry_id: str, until: float) -> None:
        new.waits.append(until)
        wait(self, entry_id, until)

    monkeypatch.setattr(Skips, "_async_wait", tell)
    monkeypatch.setattr("custom_components.fpp.coordinator.RETRY_DELAY", 0)
    yield new
    # Their timers would outlast the test.
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "all"}, blocking=True
    )
    await new.fpp.stop()
