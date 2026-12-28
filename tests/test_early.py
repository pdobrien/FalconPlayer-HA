"""Starting a show early, with everything that comes before it."""

from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
import time
from typing import Any
from zoneinfo import ZoneInfo

from aiohttp import web
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp.check import DATA_CHECKS
from custom_components.fpp.early import DATA_EARLY, EarlyStarts
from custom_components.fpp.extend import DATA_EXTENSIONS, Extensions
from custom_components.fpp.journal import DATA_JOURNALS
from custom_components.fpp.skip import Skips

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import async_fire_time_changed

ZONE = ZoneInfo("US/Pacific")  # of Home Assistant in tests
CARD = ["automation.outlets", "automation.lights", "automation.lights_on"]
OFF, PURGE, ON = "Interrupt Off", "Purge", "Control On"
BOOT = 180


def at(clock: str, days: int = 0) -> int:
    """Return a time on the day of the tests."""
    parts = [*map(int, clock.split(":")), 0]
    day = datetime(2026, 12, 27, *parts[:3], tzinfo=ZONE)
    return int((day + timedelta(days=days)).timestamp())


def clock(when: float) -> str:
    return f"{dt_util.as_local(dt_util.utc_from_timestamp(when)):%H:%M:%S}"


class Player(FakeFpp):
    """Runs its schedule as Scheduler.cpp does. It only has power sometimes."""

    def __init__(self) -> None:
        super().__init__()
        self.extra_commands = [OFF, PURGE, ON, "Start Next Scheduled Item"]
        self.shows = [
            ("Christmas", at("17:30", day), at("21:59", day)) for day in (0, 1, 2)
        ]
        self.entries = [
            (name, at(when, day))
            for day in (0, 1, 2)
            for name, when in (
                (OFF, "17:23"),
                (PURGE, "17:24"),
                (ON, "17:25"),
                (PURGE, "21:58"),
                ("Shutdown", "22:15"),
            )
        ]
        self.usual = list(self.shows)
        self.log: list[tuple[str, str]] = []
        self.done: set[int] = set()  # shows that ran, by their start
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
        super().load_schedule()
        now = time.time()
        self.shows = []
        for name, start, end in self.usual:
            if end > now:
                begin = start
                if self.delta and self.threshold > start > now:
                    begin += self.delta
                if self.delta and self.threshold > end:
                    end += self.delta
                self.shows.append((name, begin, end))

    def coming(self) -> list[tuple[str, int, int]]:
        return [show for show in self.shows if show[1] not in self.done]

    def tick(self) -> None:
        """Do what the schedule does by now."""
        now = time.time()
        if self.off and self.power and now >= self.up_at:
            self.off, self.done, self.delta = False, set(), 0
            self.last = now
            self.load_schedule()
        if self.off:
            return
        for name, when in self.loaded or []:
            if self.last < when <= now:
                self.log.append((name, clock(now)))
        if self.state != "idle" and self.show_end and now >= self.show_end:
            self.log.append(("end", clock(now)))
            self.idle()
            for _, start, end in self.shows:
                if start <= now < end:
                    self.done.discard(start)  # The schedule still wants it.
        for name, start, end in self.coming():
            if start > now:
                break
            if self.state == "idle" and end > now:
                self.begin(name, end)
            if self.playlist == name and self.show_planned == end:
                self.done.add(start)
        self.last = now

    def begin(self, name: str, end: int) -> None:
        self.play(name)
        self.show_end = self.show_planned = end
        self.log.append(("show", clock(time.time())))

    def extend(self, seconds: int, limit: int) -> str:
        if not -3 * 3600 <= seconds <= 12 * 3600:
            return "Error extending Schedule"
        return super().extend(seconds, limit)

    def _command(self, body: dict[str, Any]) -> web.Response:
        if body["command"] in (OFF, PURGE, ON):
            self.log.append((f"early {body['command']}", clock(time.time())))
        if body["command"] == "Start Next Scheduled Item":
            name, _, end = self.coming()[0]
            self.begin(name, end)
        return super()._command(body)

    def status(self) -> dict[str, Any]:
        data = super().status()
        coming = self.coming()
        data["uptimeTotalSeconds"] = int(time.time() - self.up_at)
        data["scheduler"]["nextPlaylist"] = {
            "playlistName": coming[0][0] if coming else "None",
            "scheduledStartTime": coming[0][1] if coming else 0,
        }
        if playing := data["scheduler"].get("currentPlaylist"):
            playing["currentTime"] = int(time.time())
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
        self.player = Player
        self.polls = False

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
                *(item[1] for item in (fpp.loaded or [])),
                *(second for show in fpp.shows for second in show[1:]),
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

    @property
    def early(self) -> EarlyStarts:
        return self.hass.data[DATA_EARLY]

    async def start(self, when: str) -> None:
        await self.early.async_start_early(self.entry, at(when), CARD)
        await self.hass.async_block_till_done()

    async def preview(self, when: str | None = None) -> dict[str, Any]:
        return await self.early.async_preview(self.entry, when and at(when), CARD)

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
    monkeypatch.setattr("custom_components.fpp.early.LOOK_DELAY", 0)
    # Before a test asks for a token, which is only good for half an hour
    freezer.move_to(dt_util.utc_from_timestamp(at("13:55")))
    monkeypatch.setattr("custom_components.fpp.extend.LOOK_DELAY", 0)
    new = Day(hass, freezer)

    monkeypatch.setattr("custom_components.fpp.skip.LOOK_DELAY", 0)

    def listen(kind: type[EarlyStarts | Extensions | Skips]) -> None:
        wait = kind._async_wait

        def tell(self: Any, entry_id: str, until: float) -> None:
            new.waits.append(until)
            wait(self, entry_id, until)

        monkeypatch.setattr(kind, "_async_wait", tell)

    listen(EarlyStarts)
    listen(Extensions)
    listen(Skips)
    monkeypatch.setattr("custom_components.fpp.coordinator.RETRY_DELAY", 0)
    yield new
    # Their timers would outlast the test.
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "all"}, blocking=True
    )
    await new.fpp.stop()


def moves(preview: dict[str, Any]) -> list[tuple[str, str, str | None]]:
    return [
        (item["name"], clock(item["from"]), item["to"] and clock(item["to"]))
        for item in preview["moves"]
    ]


async def test_whole_day(hass: HomeAssistant, day: Day) -> None:
    """The controllers have no power until an automation turns it on."""
    await day.begin("14:00", power=False)
    preview = await day.preview("16:00")
    assert moves(preview) == [
        ("Outlets", "17:15:00", "15:45:00"),
        (OFF, "17:23:00", "15:53:00"),
        (PURGE, "17:24:00", "15:54:00"),
        (ON, "17:25:00", "15:55:00"),
        ("Lights", "17:29:30", "15:59:30"),
        ("The show starts", "17:30:00", "16:00:00"),
    ]
    assert preview["off"]
    assert not preview["late"]
    assert preview["start"] is None

    await day.start("16:00")
    check = hass.states.get("sensor.fpp_show_check").attributes
    assert dt_util.parse_datetime(check["next_start"]).timestamp() == at("16:00")
    assert dt_util.parse_datetime(check["usual_start"]).timestamp() == at("17:30")
    assert (await day.preview())["start"] == at("16:00")

    await day.until("15:53:30")
    # The player is there, and everything else knows the new time as well.
    state = hass.states.get("sensor.fpp_next_scheduled_start")
    assert dt_util.parse_datetime(state.state).timestamp() == at("16:00")
    events = hass.states.get("calendar.fpp_shows").attributes
    assert events["start_time"] == "2026-12-27 16:00:00"

    await day.until("17:14", 40)
    assert hass.states.get("automation.outlets").state == "off"
    await day.until("17:16")
    assert hass.states.get("automation.outlets").state == "on"
    with pytest.raises(HomeAssistantError, match="started early"):
        await hass.data[DATA_EXTENSIONS].async_extend(day.entry, 30)
    await day.until("17:32")
    # Everything once, and only once
    assert [(name, when[:5]) for name, when in day.log] == [
        ("Outlets", "15:45"),
        (f"early {OFF}", "15:53"),
        (f"early {PURGE}", "15:54"),
        (f"early {ON}", "15:55"),
        ("Lights", "15:59"),
        ("show", "16:00"),
        ("Doors", "17:10"),
    ]
    assert day.fpp.show_end == day.fpp.show_planned == at("21:59")
    assert day.fpp.delta == 0  # and FPP is back to normal
    assert day.early._known == {}
    assert hass.states.get("automation.lights").state == "on"
    state = hass.states.get("sensor.fpp_next_scheduled_start")
    assert dt_util.parse_datetime(state.state).timestamp() == at("17:30", 1)
    assert "Christmas starts at 16:00 today instead of 17:30" in day.texts()

    await hass.data[DATA_EXTENSIONS].async_extend(day.entry, 30)
    assert day.fpp.show_end == at("22:29")
    await day.until("22:32")
    assert [(name, when[:5]) for name, when in day.log[7:]] == [
        ("Lights on", "22:01"),
        (PURGE, "22:28"),
        ("end", "22:29"),
    ]


async def test_now(hass: HomeAssistant, day: Day) -> None:
    """The controllers need a while to start."""
    await day.begin("16:00", power=False)
    now = clock(time.time())[:5]
    preview = await day.preview(now)
    assert preview["late"]
    assert moves(preview)[-1] == ("The show starts", "17:30:00", "16:04:40")
    await day.start(now)
    await day.until("17:35")
    assert [name for name, _ in day.log] == [
        "Outlets",
        f"early {OFF}",
        f"early {PURGE}",
        f"early {ON}",
        "Lights",
        "show",
        "Doors",
    ]
    assert day.log[5][1] < "16:04:30"
    assert day.fpp.delta == 0


async def test_a_few_minutes(day: Day) -> None:
    """What FPP runs before the show anyway keeps its time, and the order."""
    await day.begin("17:16", power=True)
    preview = await day.preview("17:24")
    assert moves(preview) == [
        (OFF, "17:23:00", "17:23:00"),
        (PURGE, "17:24:00", "17:24:00"),
        (ON, "17:25:00", "17:24:00"),
        ("Lights", "17:29:30", "17:24:00"),
        ("The show starts", "17:30:00", "17:24:00"),
    ]
    await day.start("17:24")
    await day.until("17:35")
    assert day.log == [
        (OFF, "17:23:00"),
        (PURGE, "17:24:00"),
        (f"early {ON}", "17:24:02"),
        ("Lights", "17:24:02"),
        ("show", "17:24:02"),
    ]


async def test_left_to_fpp_but_not_there(day: Day) -> None:
    """FPP starts too late to do it at the usual time."""
    await day.begin("17:20:30", power=False)
    day.fpp.power, day.fpp.up_at = True, at("17:23:30")
    await day.start("17:24")
    await day.until("17:35")
    assert [name for name, _ in day.log] == [
        f"early {OFF}",
        PURGE,
        f"early {ON}",
        "Lights",
        "show",
    ]


async def test_change_and_cancel(hass: HomeAssistant, day: Day) -> None:
    await day.begin("14:00", power=False)
    await day.start("16:00")
    await day.until("15:46")
    await day.start("16:30")
    # What is done stays done.
    assert moves(await day.preview())[0] == ("Outlets", "17:15:00", None)
    check = hass.states.get("sensor.fpp_show_check").attributes
    assert dt_util.parse_datetime(check["next_start"]).timestamp() == at("16:30")
    await day.until("16:23:30")
    assert day.log == [("Outlets", "15:45:00"), (f"early {OFF}", "16:23:00")]

    await day.early.async_cancel(day.entry)
    await day.early.async_cancel(day.entry)
    await day.until("17:31")
    # As on any other day
    assert [(name, when[:5]) for name, when in day.log[2:]] == [
        ("Doors", "17:10"),
        ("Outlets", "17:15"),
        (OFF, "17:23"),
        (PURGE, "17:24"),
        (ON, "17:25"),
        ("Lights", "17:29"),
        ("show", "17:30"),
    ]
    assert "usual_start" in check
    check = hass.states.get("sensor.fpp_show_check").attributes
    assert check["usual_start"] is None


async def test_never_there(hass: HomeAssistant, day: Day) -> None:
    """Nothing turns the controllers on, so the show cannot start."""
    messages: list[str] = []
    hass.services.async_register(
        "notify",
        "send_message",
        lambda call: messages.append(call.data["message"]),
    )
    await day.begin("14:00", power=False, notify=["notify.phone"])
    await day.early.async_start_early(day.entry, at("15:00"), CARD[1:])
    await day.until("15:06")
    assert "Christmas still has to wait: FPP does not answer" in day.texts()
    await day.until("15:31")
    assert messages == [
        "Christmas did not start early.\n"
        + "FPP does not answer.\nThe schedule starts it at 17:30."
    ]
    assert day.log == []
    assert day.early._known == {}
    await day.until("17:31")
    assert [name for name, _ in day.log][:3] == ["Doors", "Outlets", OFF]
    assert ("show", "17:30:00") in day.log


async def test_not_ready_in_time(day: Day) -> None:
    await day.begin("17:12", power=False)
    await day.early.async_start_early(day.entry, at("17:20"), [])
    day.fpp.power = False
    await hass_off(day)
    await day.until("17:31")
    assert day.early._known == {}
    assert any("was not ready in time" in text for text in day.texts())


async def hass_off(day: Day) -> None:
    """Keep the outlets from giving power."""
    await day.hass.services.async_call(
        "automation", "turn_off", {"entity_id": "automation.outlets"}, blocking=True
    )


async def test_restart(hass: HomeAssistant, day: Day) -> None:
    """Home Assistant restarts between two steps, and again during the show."""
    await day.begin("15:00", power=True)
    await day.start("16:00")

    async def restart() -> None:
        day.early.async_stop(None)
        new = hass.data[DATA_EARLY] = EarlyStarts(hass)
        await new.async_load()
        await new.async_start()

    await day.until("15:54", 30)
    await restart()
    await day.until("17:14", 40)
    assert hass.states.get("automation.outlets").state == "off"
    await restart()
    await day.until("17:32")
    assert [name for name, _ in day.log] == [
        "Outlets",
        f"early {OFF}",
        f"early {PURGE}",
        f"early {ON}",
        "Lights",
        "show",
        "Doors",
    ]
    assert hass.states.get("automation.outlets").state == "on"


async def test_many_hours(day: Day) -> None:
    """FPP moves its schedule back by three hours at most at once."""
    await day.begin("09:00", power=True)
    await day.start("09:30")
    await day.until("17:32")
    assert [name for name, _ in day.log] == [
        "Outlets",
        f"early {OFF}",
        f"early {PURGE}",
        f"early {ON}",
        "Lights",
        "show",
        "Doors",
    ]
    assert day.fpp.show_end == at("21:59")
    back = [args for name, args in day.fpp.calls if name == "Extend Schedule"]
    assert len(back) == 4
    assert sum(int(seconds) for seconds, _ in back) == 0


async def test_stopped(hass: HomeAssistant, day: Day) -> None:
    """A show that someone stops does not start again at its usual time."""
    await day.begin("15:00", power=True)
    await day.start("16:00")
    await day.until("16:30")
    day.fpp.idle()
    await day.until("17:45")
    assert [name for name, _ in day.log].count("show") == 1
    await day.until("22:00")
    assert day.fpp.delta == 0
    assert day.early._known == {}


async def test_repeating_and_other_controllers(day: Day) -> None:
    """What repeats all day is left alone. The rest goes where it usually goes."""
    await day.begin("15:00", power=True)
    day.fpp.extra_commands.append("Ping")
    day.fpp.entries += [("Ping", at(f"{hour}:50")) for hour in (15, 16, 17, 18)]
    day.fpp.entry_ids = {"Ping": 9, OFF: 1}
    day.fpp.entry_args = {OFF: ["a", True, 5]}
    day.fpp.entry_hosts = {OFF: "10.0.0.1,10.0.0.2"}
    day.fpp.load_schedule()
    bodies: list[dict[str, Any]] = []
    run = day.fpp._command
    day.fpp._command = lambda body: bodies.append(body) or run(body)  # type: ignore[method-assign]
    await day.start("16:00")
    assert "Ping" not in [name for name, _, _ in moves(await day.preview())]
    await day.until("15:53:30")
    assert bodies == [
        {
            "command": OFF,
            "args": ["a", "true", "5"],
            "multisyncCommand": True,
            "multisyncHosts": "10.0.0.1,10.0.0.2",
        }
    ]


async def test_command_fails(day: Day) -> None:
    """One command that does not work does not keep the show from starting."""
    await day.begin("15:00", power=True)
    day.fpp.extra_commands.remove(PURGE)
    await day.start("16:00")
    await day.until("16:01")
    assert [name for name, _ in day.log][-1] == "show"
    assert any(text.startswith("Could not run Purge early") for text in day.texts())


async def test_schedule_changed(day: Day) -> None:
    await day.begin("15:00", power=True)
    await day.start("16:00")
    day.fpp.usual = [("Christmas", at("18:00"), at("21:59"))]
    day.fpp.load_schedule()
    await day.until("16:31")
    assert "show" not in [name for name, _ in day.log]
    assert any("The schedule of FPP has changed" in text for text in day.texts())


async def test_lost_answers(day: Day) -> None:
    """The network fails at the worst moments."""
    await day.begin("15:00", power=True)
    run = day.fpp._command
    lost: set[str] = set()

    def drop(body: dict[str, Any]) -> web.Response:
        answer = run(body)
        name = f"{body['command']} {body['args'][:1]}"
        critical = body["command"] in ("Start Next Scheduled Item", "Extend Schedule")
        if critical and name not in lost:
            lost.add(name)
            return web.Response(status=500, text="lost")
        return answer

    day.fpp._command = drop  # type: ignore[method-assign]
    await day.start("16:00")
    await day.until("17:32")
    assert len(lost) >= 3
    assert [name for name, _ in day.log].count("show") == 1
    assert not {OFF, PURGE, ON} & {name for name, _ in day.log}
    assert day.fpp.show_end == at("21:59")


async def test_problems(hass: HomeAssistant, day: Day) -> None:
    await day.begin("15:00", power=True)
    problem = (await day.preview("14:30"))["problem"]
    assert problem.startswith("This time is over")
    assert "starts at 17:30 anyway" in (await day.preview("17:45"))["problem"]
    # The last show is over, and something follows it.
    known = hass.data[DATA_CHECKS].get(day.entry)
    known.ended = at("14:58")
    day.fpp.entries.append((PURGE, at("15:10")))
    day.fpp.load_schedule()
    problem = (await day.preview("16:00"))["problem"]
    assert problem.endswith("such as Purge. Try again at 15:11")
    known.ended = None
    day.fpp.off = True
    commands, known.commands = known.commands, None
    assert "is not known yet" in (await day.preview("16:00"))["problem"]
    known.commands = commands
    assert (await day.preview("16:00"))["off"]
    day.fpp.off = False
    day.fpp.play("Other")
    assert "is playing now" in (await day.preview("16:00"))["problem"]
    with pytest.raises(HomeAssistantError):
        await day.start("16:00")
    day.fpp.idle()
    day.fpp.usual = day.fpp.usual[1:]
    day.fpp.load_schedule()
    problem = (await day.preview("16:00"))["problem"]
    assert problem == "The schedule does not start another show today"
    assert day.early._known == {}


async def test_player_was_never_there(
    hass: HomeAssistant, day: Day, hass_ws_client: Any
) -> None:
    """Home Assistant restarted while the controllers had no power."""
    await day.begin("14:00", power=False)
    await hass.config_entries.async_reload(day.entry.entry_id)
    assert day.entry.state is ConfigEntryState.SETUP_RETRY
    client = await hass_ws_client(hass)
    ask = {"type": "fpp/early", "entity_id": "media_player.fpp", "automations": CARD}

    async def call(**more: Any) -> Any:
        await client.send_json_auto_id({**ask, **more})
        answer = await client.receive_json()
        assert answer["success"], answer
        return answer["result"]

    assert (await call(start=at("16:00")))["off"]
    await call(start=at("16:00"), do=True)
    assert (await call())["start"] == at("16:00")
    await call(start=None, do=True)
    assert (await call())["start"] is None
    await call(start=at("16:00"), do=True)
    await day.until("16:01")
    assert day.log[-1][0] == "show"
    assert day.entry.state is ConfigEntryState.LOADED


async def test_remove(hass: HomeAssistant, day: Day) -> None:
    await day.begin("15:00", power=True)
    await day.start("16:00")
    await hass.config_entries.async_remove(day.entry.entry_id)
    assert day.early._known == {}
