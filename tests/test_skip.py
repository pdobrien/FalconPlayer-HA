"""Skipping the next show, with everything that belongs to it."""

import copy
from datetime import date, datetime, timedelta
import time
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import plugins
from custom_components.fpp.check import DATA_CHECKS
from custom_components.fpp.early import DATA_EARLY
from custom_components.fpp.extend import DATA_EXTENSIONS
from custom_components.fpp.schedule import (
    Patch,
    find_entry,
    is_in_range,
    leave_out,
    put_back,
)
from custom_components.fpp.skip import DATA_SKIPS, Skips

from .test_early import CARD, OFF, ON, PURGE, ZONE, Day, Player, at, clock, day

__all__ = ["day"]  # a fixture

PLAYER = "media_player.fpp"
CHECK = "sensor.fpp_show_check"
CONTROL_OFF = "Remote Falcon - Turn Viewer Control Off"
SHOW = "Christmas"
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


class Scheduler(Player):
    """Reads the schedule from its file, as Scheduler.cpp does."""

    usual_file = [
        entry(OFF, "17:23"),
        entry(PURGE, "17:24"),
        entry(ON, "17:25"),
        entry(SHOW, "17:30", "21:59"),
        entry("Purge ", "21:58"),
        entry("Shutdown", "22:15"),
    ]

    def __init__(self) -> None:
        self.stopped: set[int] = set()
        super().__init__()
        self.file = copy.deepcopy(self.usual_file)
        self.entries = []
        self.load_schedule()

    def load_schedule(self) -> None:
        file = getattr(self, "file", [])
        if not file:
            return super().load_schedule()
        now = time.time()
        today = datetime.fromtimestamp(now, ZONE).date()
        self.usual, self.entries, self.file_entries = [], [], []
        for index, item in enumerate(item for item in file if "bad" not in item):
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
            name = item["playlist"] or item["command"]
            self.entry_ids[name] = index
            for more in range(4):
                on = today + timedelta(days=more)
                if not item["enabled"] or not is_in_range(
                    number(on.isoformat()),
                    number(item["startDate"]),
                    number(item["endDate"]),
                ):
                    continue
                ahead = (on - date(2026, 12, 27)).days
                start, end = at(item["startTime"], ahead), at(item["endTime"], ahead)
                if item["playlist"]:
                    self.usual.append((name, start, end))
                else:
                    self.entries.append((name, start))
        self.usual.sort(key=lambda show: show[1])
        super().load_schedule()
        return None

    def _command(self, body: dict[str, Any]) -> Any:
        if body["command"] == "Stop Now":
            self.log.append(("stopped", clock(time.time())))
            self.idle()
        elif body["command"] in ("Purge ", CONTROL_OFF):
            self.log.append((f"early {body['command']}", clock(time.time())))
        return super()._command(body)


@pytest.fixture
def evening(day: Day) -> Day:
    day.player, day.polls = Scheduler, True
    return day


def skips(day: Day) -> Skips:
    return day.hass.data[DATA_SKIPS]


async def skip(day: Day) -> None:
    await skips(day).async_skip(day.entry, CARD)
    await day.hass.async_block_till_done()


async def play(day: Day) -> None:
    await skips(day).async_play_after_all(day.entry)
    await day.hass.async_block_till_done()


async def preview(day: Day) -> dict[str, Any]:
    return await skips(day).async_preview(day.entry, CARD)


def listed(plan: dict[str, Any]) -> list[tuple[str, str]]:
    return [(item["name"].strip(), clock(item["at"])) for item in plan["items"]]


def log(day: Day) -> list[tuple[str, str]]:
    # One automation is not on the card, and does what it always does.
    return [(name.strip(), when) for name, when in day.log if name != "Doors"]


async def usual_day(day: Day, days: int) -> None:
    """Go to the next evening, and see that everything happens."""
    day.log.clear()
    for hours in range(1, 24):
        await day.until("00:00", (days * 24 + hours) * 3600)
        if hours == 12:
            assert log(day) == []
        if not day.fpp.power and hours == 16:
            assert day.fpp.off
    assert log(day)[: len(EVENING)] == EVENING


async def test_without_power(hass: HomeAssistant, evening: Day) -> None:
    """As at home: an automation turns the power on, and now does not."""
    await evening.begin("14:00", power=True)
    evening.fpp.switch(False)
    await evening.until("14:05")
    evening.log.clear()
    plan = await preview(evening)
    assert (plan["show"], plan["start"]) == (SHOW, at("17:30"))
    assert plan["off"]
    assert not plan["begun"]
    assert plan["other"] is None
    assert listed(plan) == [
        ("Outlets", "17:15:00"),
        (OFF, "17:23:00"),
        (PURGE, "17:24:00"),
        (ON, "17:25:00"),
        ("Lights", "17:29:30"),
        ("The show starts", "17:30:00"),
        (PURGE, "21:58:00"),
        ("Lights on", "22:01:00"),
        ("Shutdown", "22:15:00"),
    ]
    assert hass.states.get(CHECK).attributes["skipped"] == []

    await skip(evening)
    attributes = hass.states.get(CHECK).attributes
    assert [show["name"] for show in attributes["skipped"]] == [SHOW]
    following = dt_util.parse_datetime(attributes["next_start"])
    assert following.timestamp() == at("17:30", 1)
    await evening.until("17:15", 5)
    assert hass.states.get("automation.outlets").state == "off"
    await evening.until("17:16")
    assert hass.states.get("automation.outlets").state == "on"
    await evening.until("23:59", 1200)
    assert log(evening) == []
    assert evening.fpp.saves == 0
    assert hass.states.get(CHECK).attributes["skipped"] == []
    assert skips(evening)._known == {}
    assert "Christmas of Dec 27 at 17:30 will be skipped" in evening.texts()
    await usual_day(evening, 1)


async def test_with_power(hass: HomeAssistant, evening: Day) -> None:
    """Then its schedule leaves this day out, and is as before afterwards."""
    await evening.begin("14:00", power=True)
    evening.log.clear()
    fpp = evening.fpp
    before = copy.deepcopy(fpp.file)
    assert not (await preview(evening))["off"]
    await skip(evening)
    assert {item["startDate"] for item in fpp.file} == {"2026-12-28"}
    assert fpp.shows[0][1] == at("17:30", 1)
    await evening.until("14:01")
    state = hass.states.get("sensor.fpp_next_scheduled_start")
    assert dt_util.parse_datetime(state.state).timestamp() == at("17:30", 1)
    await evening.until("23:59")
    assert log(evening) == []
    assert fpp.saves == 1
    await evening.until("23:59", 1200)
    assert fpp.file == before
    assert skips(evening)._known == {}
    await usual_day(evening, 1)


async def test_nobody_puts_it_back(hass: HomeAssistant, evening: Day) -> None:
    """Without Home Assistant, the next evening is still as usual."""
    await evening.begin("14:00", power=True)
    await skip(evening)
    skips(evening).async_stop(None)
    await evening.until("23:59", 3600)
    assert {item["startDate"] for item in evening.fpp.file} == {"2026-12-28"}
    await usual_day(evening, 1)


@pytest.mark.parametrize(
    ("when", "expected"),
    [("17:00", []), ("18:00", [("show", "18:03:00"), ("stopped", "18:03:00")])],
)
async def test_power_comes_anyway(
    hass: HomeAssistant, evening: Day, when: str, expected: list[tuple[str, str]]
) -> None:
    """Before the show, and while it would already play."""
    await evening.begin("14:00", power=True)
    before = copy.deepcopy(evening.fpp.file)
    evening.fpp.switch(False)
    await evening.until("14:05")
    await skip(evening)
    evening.log.clear()
    await evening.until(when)
    evening.fpp.switch(True)
    await evening.until(when, 2400)
    assert log(evening) == expected
    # FPP does not list what was before it came up, and will not do it.
    assert {item["startDate"] for item in evening.fpp.file[3:]} == {"2026-12-28"}
    await evening.until("23:59", 1200)
    assert log(evening) == expected
    assert evening.fpp.file == before


async def test_edited_during_the_show(hass: HomeAssistant, evening: Day) -> None:
    await evening.begin("14:00", power=True)
    evening.log.clear()
    await skip(evening)
    await evening.until("19:00")
    evening.fpp.file = copy.deepcopy(Scheduler.usual_file)
    evening.fpp.load_schedule()
    await evening.until("23:59")
    assert [name for name, _ in log(evening)] == ["show", "stopped"]


@pytest.mark.parametrize("power", [True, False])
@pytest.mark.parametrize("when", ["15:00", "17:24", "18:00"])
async def test_play_after_all(
    hass: HomeAssistant, evening: Day, when: str, power: bool
) -> None:
    """What was missed happens now, and the rest as usual."""
    await evening.begin("14:00", power=True)
    before = copy.deepcopy(evening.fpp.file)
    if not power:
        evening.fpp.switch(False)
        await evening.until("14:05")
    await skip(evening)
    await evening.until(when, 20)
    evening.log.clear()
    await play(evening)
    assert hass.states.get(CHECK).attributes["skipped"] == []
    await evening.until("23:59", 3600)
    assert evening.fpp.file == before
    names = [name.removeprefix("early ").strip() for name, _ in log(evening)]
    if when == "15:00":
        assert log(evening) == EVENING
    else:
        assert sorted(names) == sorted(name for name, _ in EVENING)
        assert names.index("show") < names.index("end")
        assert names[-4:] == [PURGE, "end", "Lights on", "Shutdown"]
    assert skips(evening)._known == {}
    with pytest.raises(HomeAssistantError, match="No show"):
        await play(evening)


async def test_already_begun(hass: HomeAssistant, evening: Day) -> None:
    """Then the power has to go off again, and the lights of the house on."""
    await evening.begin("14:00", power=False)
    await evening.until("17:24", 10)
    evening.log.clear()
    plan = await preview(evening)
    assert plan["begun"]
    assert listed(plan) == [
        (ON, "17:25:00"),
        ("Lights", "17:29:30"),
        ("The show starts", "17:30:00"),
    ]
    await skip(evening)
    await evening.until("23:59")
    assert log(evening) == EVENING[-4:-3] + EVENING[-2:]


async def test_tomorrow_while_a_show_plays(hass: HomeAssistant, evening: Day) -> None:
    """The same entries still have to do their work this evening."""
    await evening.begin("14:00", power=True)
    await evening.until("20:00")
    before = copy.deepcopy(evening.fpp.file)
    await skip(evening)
    skipped = hass.states.get(CHECK).attributes["skipped"][0]
    assert dt_util.parse_datetime(skipped["start"]).timestamp() == at("17:30", 1)
    assert evening.fpp.file == before
    await evening.until("23:00")
    assert log(evening) == EVENING
    assert {item["startDate"] for item in evening.fpp.file} == {"2026-12-29"}
    evening.log.clear()
    await evening.until("23:59", 24 * 3600)
    assert log(evening) == []
    await evening.until("03:00", 48 * 3600)
    assert evening.fpp.file == before
    await usual_day(evening, 2)


async def test_two_evenings(hass: HomeAssistant, evening: Day) -> None:
    await evening.begin("14:00", power=True)
    before = copy.deepcopy(evening.fpp.file)
    evening.log.clear()
    await skip(evening)
    await skip(evening)
    assert {item["startDate"] for item in evening.fpp.file} == {"2026-12-29"}
    assert len(hass.states.get(CHECK).attributes["skipped"]) == 2
    # The first one, but not the second
    await play(evening)
    assert [item["startDate"] for item in evening.fpp.file] == ["2026-11-27"] * 6
    await evening.until("23:30")
    assert log(evening) == EVENING
    assert {item["startDate"] for item in evening.fpp.file} == {"2026-12-29"}
    evening.log.clear()
    await evening.until("03:00", 48 * 3600)
    assert log(evening) == []
    assert evening.fpp.file == before


async def test_two_shows(hass: HomeAssistant, evening: Day) -> None:
    """The one that plays needs the power, so only the other show goes."""
    await evening.begin("14:00", power=True)
    evening.fpp.file.insert(0, entry("Kids", "16:00", "17:00"))
    evening.fpp.load_schedule()
    evening.log.clear()
    plan = await preview(evening)
    assert (plan["show"], plan["other"]["name"]) == ("Kids", SHOW)
    assert listed(plan) == [("The show starts", "16:00:00")]
    await skip(evening)
    # Without the first, nothing is left that needs the power.
    plan = await preview(evening)
    assert (plan["show"], plan["other"]) == (SHOW, None)
    assert len(plan["items"]) == 9
    await evening.until("23:59")
    assert log(evening) == EVENING


async def test_restart(hass: HomeAssistant, evening: Day) -> None:
    """An automation is off for a moment, and must not stay off."""
    await evening.begin("14:00", power=True)
    before = copy.deepcopy(evening.fpp.file)
    evening.log.clear()
    await skip(evening)
    await evening.until("17:15", 5)
    skips(evening).async_stop(None)
    assert hass.states.get("automation.outlets").state == "off"
    await evening.until("17:20")
    again = hass.data[DATA_SKIPS] = Skips(hass)
    await again.async_load()
    assert len(again.skipped(evening.entry)) == 1
    await again.async_start()
    assert hass.states.get("automation.outlets").state == "on"
    await evening.until("23:59", 1200)
    assert log(evening) == []
    assert evening.fpp.file == before


async def test_schedule_was_edited(hass: HomeAssistant, evening: Day) -> None:
    await evening.begin("14:00", power=True)
    evening.log.clear()
    fpp = evening.fpp
    await skip(evening)
    # Someone had the page open and saves the schedule as it was, but shorter.
    fpp.file = copy.deepcopy(Scheduler.usual_file)
    fpp.file[3]["endTime"] = "21:00:00"
    fpp.load_schedule()
    await evening.until("17:29")
    assert fpp.file[3]["startDate"] == "2026-12-28"
    # And someone changes an entry that begins later
    fpp.file[5]["endTime"] = "22:16:00"
    await evening.until("23:59", 1200)
    assert "show" not in [name for name, _ in evening.log]
    assert {item["startDate"] for item in fpp.file} == {"2026-11-27"}
    assert fpp.file[3]["endTime"] == "21:00:00"
    assert fpp.file[5]["endTime"] == "22:16:00"


async def test_cannot_save(hass: HomeAssistant, evening: Day) -> None:
    await evening.begin("14:00", power=True)
    evening.fpp.stuck = True
    await skip(evening)
    await evening.until("14:10")
    text = [text for text in evening.texts() if text.startswith("Could not change")]
    assert len(text) == 1
    evening.fpp.stuck = False
    await evening.until("14:12")
    assert {item["startDate"] for item in evening.fpp.file} == {"2026-12-28"}


async def test_starts_early_or_is_skipped(hass: HomeAssistant, evening: Day) -> None:
    await evening.begin("14:00", power=True)
    evening.log.clear()
    await evening.start("16:30")
    plan = await preview(evening)
    assert plan["start"] == at("17:30")
    await skip(evening)
    assert hass.data[DATA_EARLY].usual_start(evening.entry) is None
    with pytest.raises(HomeAssistantError):
        await evening.start("16:30")
    await evening.until("23:59")
    assert log(evening) == []


async def test_extended_show_before(hass: HomeAssistant, evening: Day) -> None:
    await evening.begin("14:00", power=True)
    await evening.until("20:00")
    await skip(evening)
    extensions = hass.data[DATA_EXTENSIONS]
    await extensions.async_extend(evening.entry, 30, CARD)
    evening.log.clear()
    await evening.until("23:59")
    assert log(evening) == [
        (PURGE, "22:28:00"),
        ("end", "22:29:00"),
        ("Lights on", "22:31:00"),
        ("Shutdown", "22:45:00"),
    ]
    assert {item["startDate"] for item in evening.fpp.file} == {"2026-12-29"}


async def test_requests(
    hass: HomeAssistant, evening: Day, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody can ask for a song that will not play."""
    await evening.begin(
        "14:00",
        power=False,
        remote_falcon_token="t",
        remote_falcon_secret="s" * 32,
    )
    fpp = evening.fpp
    monkeypatch.setattr(plugins, "REMOTE_FALCON_URL", f"{fpp.url}/rf")
    fpp.extra_commands += [CONTROL_OFF]
    fpp.show_details = {"preferences": {"viewerControlEnabled": True}}
    await evening.until("17:26")
    await skip(evening)
    assert (CONTROL_OFF, []) in fpp.calls


async def test_sun(hass: HomeAssistant, evening: Day) -> None:
    await evening.begin("14:00", power=True)
    automation = hass.data["automation"].get_entity("automation.lights")
    automation.raw_config["triggers"] = [
        {"trigger": "sun", "event": "sunset", "offset": "-00:10:00"}
    ]
    plan = await preview(evening)
    assert "Lights" in [name for name, _ in listed(plan)]


async def test_calendar(hass: HomeAssistant, evening: Day) -> None:
    """While the entries still have to wait, too"""
    await evening.begin("14:00", power=True)
    await evening.until("20:00")
    await skip(evening)

    async def starts() -> list[str]:
        found = await hass.services.async_call(
            "calendar",
            "get_events",
            {"entity_id": "calendar.fpp_shows", "duration": {"hours": 60}},
            blocking=True,
            return_response=True,
        )
        events = found["calendar.fpp_shows"]["events"]
        return [event["start"][:10] for event in events]

    assert "2026-12-28" not in await starts()
    assert "2026-12-29" in await starts()
    checks = hass.data[DATA_CHECKS]
    assert checks.next_show(evening.entry).start.timestamp() == at("17:30", 2)


async def test_card(hass: HomeAssistant, evening: Day, hass_ws_client) -> None:
    await evening.begin("14:00", power=True)
    client = await hass_ws_client(hass)

    async def ask(**data: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": "fpp/skip", "entity_id": PLAYER, "automations": CARD, **data}
        )
        return await client.receive_json()

    assert len((await ask())["result"]["items"]) == 9
    answer = await ask(skip=True, start=at("17:30", 1))
    assert "another one" in answer["error"]["message"]
    assert (await ask(skip=True, start=at("17:30")))["success"]
    assert evening.fpp.saves == 1
    assert (await ask())["result"]["start"] == at("17:30", 1)
    assert (await ask(skip=False, start=at("17:30")))["success"]
    assert evening.fpp.saves == 2


async def test_action(hass: HomeAssistant, evening: Day) -> None:
    await evening.begin("14:00", power=True)
    evening.log.clear()

    async def act(**data: Any) -> None:
        await hass.services.async_call(
            "fpp", "skip_next_show", {"entity_id": PLAYER, **data}, blocking=True
        )

    await act()
    await act(skip=False)
    await act(automations=CARD[:1])
    await evening.until("23:59")
    assert [name for name, _ in log(evening)] == ["Lights", "Lights on"]


async def test_no_show(hass: HomeAssistant, evening: Day) -> None:
    await evening.begin("14:00", power=True)
    evening.fpp.file = [entry(PURGE, "17:24")]
    evening.fpp.load_schedule()
    assert "no next show" in (await preview(evening))["problem"]


# How the entries change

FROM_27 = {"startDate": "2026-12-28"}


@pytest.mark.parametrize(
    ("start", "end", "number", "days", "after"),
    [
        ("2026-11-27", "2027-01-06", 20270106, [27], FROM_27),
        ("2026-11-27", "2027-01-06", 20270106, [27, 28], {"startDate": "2026-12-29"}),
        ("2026-11-27", "2099-12-31", 20991231, [31], {"startDate": "2027-01-01"}),
        # The last evening of all
        ("2026-11-27", "2026-12-27", 20261227, [27], {"enabled": 0}),
        # Every year, also beyond the end of one
        ("0000-11-27", "0000-01-06", 106, [27], {"startDate": "0000-12-28"}),
        ("0000-11-27", "0000-01-06", 106, [31], {"startDate": "0000-01-01"}),
        ("0000-11-27", "0000-12-27", 1227, [27], {"enabled": 0}),
        # The whole year begins again right after its last day.
        ("0000-01-01", "0000-12-31", 1231, [31], {"enabled": 0}),
        ("Thanksgiving", "Epiphany", 106, [27], {"startDate": "0000-12-28"}),
        ("2026-11-27", "Epiphany", 106, [27], FROM_27),
        (None, None, 20991231, [27], FROM_27),
    ],
)
def test_leave_out(
    start: str | None, end: str | None, number: int, days: list[int], after: dict
) -> None:
    item = {"enabled": 1, "startDate": start, "endDate": end}
    assert leave_out(item, number, [date(2026, 12, day) for day in days]) == after


def test_put_back() -> None:
    first, second = entry(PURGE, "17:24"), entry(PURGE, "21:58")
    patches = [Patch(item, FROM_27) for item in (first, second)]
    changed = [item | FROM_27 for item in (first, second)]
    assert put_back(changed, patches) == [first, second]
    assert put_back([first, second], patches) == [first, second]
    # An entry that never had a first day
    bare = {key: value for key, value in first.items() if key != "startDate"}
    assert put_back([bare | FROM_27], [Patch(bare, FROM_27)]) == [bare]
    # Someone gave it another first day, or took it away
    other = first | {"startDate": "2026-12-30"}
    assert put_back([other], patches) == [other]
    assert put_back([], patches) == []


def test_find_entry() -> None:
    file = [entry(PURGE, "17:24"), entry(PURGE, "21:58"), entry(PURGE, "21:58")]

    def loaded(index: int, number: int) -> dict[str, Any]:
        item = file[index]
        return {
            **item,
            "id": number,
            "startTimeStr": item["startTime"],
            "endTimeStr": item["endTime"],
        }

    assert find_entry(file, loaded(1, 1)) == 1
    assert find_entry(file, loaded(0, 1)) == 0  # FPP left one out before it.
    assert find_entry(file, loaded(1, 0)) is None  # It could be either.
    assert find_entry(file, {}) is None
