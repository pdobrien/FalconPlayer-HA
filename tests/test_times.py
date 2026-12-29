"""Changing when a show starts and ends, with everything around it."""

import copy
from datetime import datetime
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.fpp import plugins
from custom_components.fpp.api import FppError
from custom_components.fpp.check import DATA_CHECKS
from custom_components.fpp.schedule import Patch, make_changes, on_day, put_back, shift
from custom_components.fpp.skip import DATA_SKIPS, Known
from custom_components.fpp.times import DATA_TIMES

from .evening import (
    CARD,
    CONTROL_OFF,
    EVENING,
    OFF,
    ON,
    PURGE,
    SHOW,
    Day,
    Scheduler,
    at,
    automation,
    clock,
    day,
    entry,
)
from .test_alerts import PHONE, sent

__all__ = ["day", "sent"]  # fixtures

PLAYER = "media_player.fpp"
CONTROL_ON = "Remote Falcon - Turn Viewer Control On"
EARLY = [
    ("Outlets", "16:15:00"),
    (OFF, "16:23:00"),
    (PURGE, "16:24:00"),
    (ON, "16:25:00"),
    ("Lights", "16:29:30"),
    ("show", "16:30:00"),
]
USUAL_END = EVENING[6:]
LONGER = [
    (PURGE, "22:28:00"),
    ("end", "22:29:00"),
    ("Lights on", "22:31:00"),
    ("Shutdown", "22:45:00"),
]


async def change(day: Day, start: str | None, end: str | None, **more: Any) -> None:
    card = more.pop("card", CARD)
    await day.hass.data[DATA_TIMES].async_change(
        day.entry, start and at(start), end and at(end), card, **more
    )
    await day.hass.async_block_till_done()


async def preview(
    day: Day, start: str | None = None, end: str | None = None, lasting: bool = False
) -> dict[str, Any]:
    return await day.hass.data[DATA_TIMES].async_preview(
        day.entry, start and at(start), end and at(end), CARD, lasting
    )


def log(day: Day) -> list[tuple[str, str]]:
    # One automation is not on the card, and does what it always does.
    return [(name, when) for name, when in day.log if name != "Doors"]


def steps(plan: dict[str, Any]) -> list[tuple[str, str, str | None]]:
    return [
        (step["name"], clock(step["from"]), None if step["done"] else clock(step["to"]))
        for step in plan["steps"]
    ]


def known(day: Day) -> Known:
    return day.hass.data[DATA_SKIPS].known(day.entry)


async def usual_day(day: Day, days: int = 1) -> None:
    """Go to the next evening, and see that everything is as always."""
    day.log.clear()
    for hours in range(24):
        await day.until("00:00", (days * 24 + hours) * 3600)
    assert log(day)[: len(EVENING)] == EVENING


@pytest.mark.parametrize("power", [True, False])
async def test_both(hass: HomeAssistant, day: Day, power: bool) -> None:
    """The power is off, or on all day."""
    await day.begin("14:00", power=power)
    usual = copy.deepcopy(day.fpp.file)
    day.log.clear()
    plan = await preview(day, "16:30", "22:29")
    assert plan["usual"] == plan["current"] == [at("17:30"), at("21:59")]
    assert plan["times"] == [at("16:30"), at("22:29")]
    assert (plan["off"], plan["playing"], plan["ready"]) == (not power, False, None)
    assert steps(plan) == [
        ("Outlets", "17:15:00", "16:15:00"),
        (OFF, "17:23:00", "16:23:00"),
        (PURGE, "17:24:00", "16:24:00"),
        (ON, "17:25:00", "16:25:00"),
        ("Lights", "17:29:30", "16:29:30"),
        (PURGE, "21:58:00", "22:28:00"),
        ("Lights on", "22:01:00", "22:31:00"),
        ("Shutdown", "22:15:00", "22:45:00"),
    ]
    await change(day, "16:30", "22:29")
    checks = hass.data[DATA_CHECKS]
    following = checks.next_show(day.entry)
    assert [following.start.timestamp(), following.end.timestamp()] == plan["times"]
    times = checks.async_describe(day.entry)["times"][0]
    assert times["usual_start"] != times["start"]
    assert (await preview(day))["current"] == plan["times"]
    await day.until("23:59")
    assert log(day) == EARLY + LONGER
    if not power:
        day.fpp.switch(False)
        await day.until("23:59", 600)
        # Nobody can put it back, and the next evening is as usual anyway.
    await usual_day(day)
    assert day.fpp.file == usual
    assert not known(day).moves
    assert hass.states.is_state("automation.outlets", "on")


async def test_later_and_shorter(day: Day) -> None:
    await day.begin("14:00", power=False)
    day.log.clear()
    await change(day, "18:00", "21:00")
    await day.until("23:59")
    assert log(day) == [
        ("Outlets", "17:45:00"),
        # It cannot know better when it comes up.
        ("show", "17:48:00"),
        ("stopped", "17:48:00"),
        (OFF, "17:53:00"),
        (PURGE, "17:54:00"),
        (ON, "17:55:00"),
        ("Lights", "17:59:30"),
        ("show", "18:00:00"),
        (PURGE, "20:59:00"),
        ("end", "21:00:00"),
        ("Lights on", "21:02:00"),
        ("Shutdown", "21:16:00"),
    ]


async def test_power_too_late(day: Day) -> None:
    """The power comes when the show would start, with the usual schedule."""
    await day.begin("14:00", power=False)
    await change(day, "18:00", None, card=[])
    day.log.clear()
    await day.until("17:16")
    day.fpp.switch(False)
    await day.until("17:40")
    day.log.clear()
    day.fpp.switch(True)
    await day.until("18:30")
    assert log(day) == [
        ("show", "17:43:00"),
        ("stopped", "17:43:00"),
        (OFF, "17:53:00"),
        (PURGE, "17:54:00"),
        (ON, "17:55:00"),
        ("show", "18:00:00"),
    ]


async def test_right_now(day: Day) -> None:
    """The controllers need a while to start, and then catch up."""
    await day.begin("15:00", power=False)
    day.log.clear()
    plan = await preview(day, "15:00")
    assert plan["off"]
    assert plan["ready"] > at("15:03")
    await change(day, "15:00", None)
    await day.until("15:10")
    found = log(day)
    assert {name for name, _ in found[:2]} == {"Outlets", "Lights"}
    assert [name for name, _ in found[2:]] == [
        f"early {OFF}",
        f"early {PURGE}",
        f"early {ON}",
        "show",
    ]
    await day.until("23:59")
    assert log(day)[6:] == USUAL_END


async def test_change_again_and_take_back(day: Day) -> None:
    await day.begin("14:00", power=True)
    usual = copy.deepcopy(day.fpp.file)
    day.log.clear()
    await change(day, "16:30", "22:29")
    await change(day, "16:45", None)
    assert (await preview(day))["current"] == [at("16:45"), at("22:29")]
    await day.until("16:35")
    assert [name for name, _ in log(day)] == ["Outlets"]
    await change(day, "17:30", "21:59")
    assert day.fpp.file == usual
    assert day.texts()[-1] == "Christmas of Dec 27 plays from 17:30 to 21:59 as usual"
    await day.until("23:59")
    assert log(day)[1:] == EVENING


async def test_during_the_show(day: Day) -> None:
    await day.begin("14:00", power=True)
    await day.until("20:00")
    day.log.clear()
    plan = await preview(day, None, "22:29")
    assert (plan["playing"], plan["stops"]) == (True, "after_item")
    assert steps(plan)[0] == ("Outlets", "17:15:00", None)
    assert ("Shutdown", "22:15:00", "22:45:00") in steps(plan)
    times = day.hass.data[DATA_TIMES]
    await times.async_extend(day.entry, 30, CARD)
    assert day.fpp.show_end == at("22:29")
    await times.async_extend(day.entry, 30, CARD)
    assert day.fpp.show_end == at("22:59")
    # FPP has the show twice for a moment, and this only once.
    ends = [
        [datetime.fromisoformat(show[key]).timestamp() for key in ("usual_end", "end")]
        for show in times.describe(day.entry)["times"]
    ]
    assert ends == [[at("21:59"), at("22:59")], [at("21:59", 1)] * 2]
    await change(day, None, "22:29")
    # Loading the schedule does not end or start it again.
    day.fpp.load_schedule()
    await day.until("23:59")
    assert log(day) == LONGER
    await usual_day(day)


@pytest.mark.parametrize("lasting", [False, True])
async def test_started_by_fpp(day: Day, lasting: bool) -> None:
    """Someone had FPP start the next show early, so its start is another one."""
    await day.begin("14:00", power=True)
    await day.until("17:20")
    fpp = day.fpp
    show = next(item for item in fpp.runs if item.is_show)
    fpp.play(SHOW)
    fpp.show_end = fpp.show_planned = show.end
    fpp.origin = at("17:20"), show.end
    fpp.ran.add((show.start, show.end))
    await day.until("18:00")
    day.log.clear()
    await change(day, None, "22:29", lasting=lasting)
    assert fpp.show_end == at("22:29")
    # The right entry has changed.
    assert next(item["endTime"] for item in fpp.file if item["playlist"]) == "22:29:00"
    assert fpp.file[0] == Scheduler.usual_file[0]
    await day.until("23:59")
    found = [item for item in log(day) if item[0] != "Lights on"]
    assert found == [LONGER[0], LONGER[1], LONGER[3]]
    assert not [text for text in day.texts() if "Could not" in text]
    assert fpp.file[3]["startTime"] == "17:30:00"
    assert fpp.file[0] == Scheduler.usual_file[0]


async def test_end_early(day: Day) -> None:
    await day.begin("14:00", power=True)
    await day.until("20:00")
    day.log.clear()
    await day.hass.data[DATA_TIMES].async_end_early(day.entry, at("20:00"))
    # Only those from the options move without a card.
    await day.until("20:30")
    assert log(day) == [
        (f"early {PURGE}", "20:00:00"),
        ("end", "20:00:10"),
        ("Shutdown", "20:16:10"),
    ]
    await day.until("23:59")
    assert log(day)[3:] == [("Lights on", "22:01:00")]


async def test_many_hours(day: Day) -> None:
    await day.begin("08:00", power=True)
    await change(day, "08:30", None)
    await day.until("08:45")
    day.log.clear()
    await change(day, None, "09:00")
    await day.until("09:30")
    assert log(day) == [
        (PURGE, "08:59:00"),
        ("end", "09:00:00"),
        ("Lights on", "09:02:00"),
        ("Shutdown", "09:16:00"),
    ]


async def test_past_midnight(day: Day) -> None:
    await day.begin("14:00", power=True)
    day.log.clear()
    await change(day, None, "23:50")
    await day.until("23:59", 1800)
    assert log(day)[6:] == [
        (PURGE, "23:49:00"),
        ("end", "23:50:00"),
        ("Lights on", "23:52:00"),
        ("Shutdown", "00:06:00"),
    ]


async def test_requests(
    hass: HomeAssistant, day: Day, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They were turned off for the usual end, and go on."""
    monkeypatch.setattr(
        Scheduler,
        "usual_file",
        [*Scheduler.usual_file, entry(CONTROL_OFF, "21:50")],
    )
    await day.begin(
        "14:00", power=True, remote_falcon_token="t", remote_falcon_secret="s" * 32
    )
    fpp = day.fpp
    monkeypatch.setattr(plugins, "REMOTE_FALCON_URL", f"{fpp.url}/rf")
    fpp.extra_commands += [CONTROL_OFF, CONTROL_ON]
    fpp.show_details = {"preferences": {"viewerControlEnabled": False}}
    data = day.entry.runtime_data
    await data.system.async_refresh()
    await day.until("21:55")
    await data.show.async_refresh()
    fpp.calls.clear()
    day.log.clear()
    await day.hass.data[DATA_TIMES].async_extend(day.entry, 30, CARD)
    assert (CONTROL_ON, []) in fpp.calls
    await day.until("23:59")
    assert log(day) == [(CONTROL_OFF, "22:20:00"), *LONGER]


async def test_restart(hass: HomeAssistant, day: Day) -> None:
    await day.begin("14:00", power=False)
    day.log.clear()
    await change(day, "16:30", "22:29")
    skips = hass.data[DATA_SKIPS]
    before = copy.deepcopy(known(day))
    skips._known.clear()
    await skips.async_load()
    assert known(day) == before
    await day.until("23:59")
    assert log(day) == EARLY + LONGER


async def test_removed_while_held(hass: HomeAssistant, day: Day) -> None:
    await day.begin("14:00", power=True)
    await change(day, "18:00", None)
    await day.until("17:15")
    assert hass.states.is_state("automation.outlets", "off")
    await hass.config_entries.async_remove(day.entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.is_state("automation.outlets", "on")


async def test_turned_off_by_hand(hass: HomeAssistant, day: Day) -> None:
    await day.begin("14:00", power=True)
    await change(day, "18:00", None)
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "automation.lights"}, blocking=True
    )
    day.log.clear()
    await day.until("18:30")
    assert "Lights" not in [name for name, _ in log(day)]
    assert hass.states.is_state("automation.lights", "off")


async def test_failed(hass: HomeAssistant, day: Day, sent) -> None:
    """Nobody would see that an automation did not do its part."""
    await day.begin("16:00", power=True, notify=[PHONE])
    lights = {
        **automation("Lights on", "22:01:00"),
        "actions": [
            {"action": "test.shaky", "continue_on_error": True},
            {"repeat": {"count": 1, "sequence": [{"action": "test.broken"}]}},
            {"event": "ran", "event_data": {"what": "Lights on"}},
        ],
    }

    async def broken(_: Any) -> None:
        raise HomeAssistantError("The lights do not answer.")

    async def shaky(_: Any) -> None:
        raise HomeAssistantError("One of them does not answer")

    hass.services.async_register("test", "broken", broken)
    hass.services.async_register("test", "shaky", shaky)
    outlets = automation("Outlets", "17:15:00")
    # With a condition, it is right that nothing happens.
    doors = {
        **automation("Doors", "17:10:00"),
        "conditions": [{"condition": "template", "value_template": "{{ false }}"}],
    }
    with patch(
        "homeassistant.config.load_yaml_config_file",
        return_value={"automation": [outlets, doors, lights]},
    ):
        await hass.services.async_call("automation", "reload", blocking=True)
    await change(day, "17:20", "22:14")
    await day.until("18:00")
    assert not any(" failed: " in text for text in day.texts())
    await day.until("23:30")
    text = "Lights on failed: The lights do not answer"
    assert text in day.texts()
    assert (PHONE, "Light show problem", text) in sent
    assert "Lights on" not in [what for what, _ in day.log]


async def test_two_shows(day: Day, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        Scheduler,
        "usual_file",
        [entry("Kids", "16:00", "17:00"), *Scheduler.usual_file],
    )
    await day.begin("14:00", power=True)
    day.log.clear()
    assert (await preview(day))["show"] == "Kids"
    assert "another show" in (await preview(day, None, "17:45"))["problem"]
    await change(day, "15:30", "16:30")
    await day.until("16:45")
    assert log(day) == [("show", "15:30:00"), ("end", "16:30:00")]
    # What prepares the second one stayed, and can move now.
    await change(day, "17:40", None)
    await day.until("17:45")
    assert log(day)[2:] == [
        ("Outlets", "17:25:00"),
        (OFF, "17:33:00"),
        (PURGE, "17:34:00"),
        (ON, "17:35:00"),
        ("Lights", "17:39:30"),
        ("show", "17:40:00"),
    ]


async def test_cannot(hass: HomeAssistant, day: Day) -> None:
    await day.begin("14:00", power=True)

    async def problem(*wanted: Any) -> str:
        return (await preview(day, *wanted))["problem"]

    assert "is over" in await problem("13:00")
    assert "after it starts" in await problem(None, "17:00")
    assert "after it starts" in await problem("22:00")
    with pytest.raises(HomeAssistantError, match="playing now"):
        await day.hass.data[DATA_TIMES].async_end_early(day.entry, at("20:00"))
    await day.until("20:00")
    assert "only its end" in await problem("21:00")
    day.fpp.state, day.fpp.status_code = "paused", 3
    assert "Resume" in await problem(None, "22:30")
    day.fpp.state, day.fpp.status_code = "playing", 1
    with pytest.raises(HomeAssistantError, match="anyway"):
        await day.hass.data[DATA_TIMES].async_end_early(day.entry, at("22:00"))


async def test_unknown(hass: HomeAssistant, day: Day) -> None:
    await day.begin("14:00", power=False)
    hass.data[DATA_CHECKS].get(day.entry).commands = None
    assert "Turn on FPP once" in (await preview(day))["problem"]
    day.fpp.file = []


async def test_repeats(day: Day, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        Scheduler,
        "usual_file",
        [entry(SHOW, "17:30", "18:30"), entry(SHOW, "18:30", "19:30")],
    )
    await day.begin("14:00", power=True)
    assert "again and again" in (await preview(day, "17:00"))["problem"]


# For good


@pytest.mark.parametrize("power", [True, False])
async def test_lasting(hass: HomeAssistant, day: Day, power: bool) -> None:
    await day.begin("14:00", power=power)
    plan = await preview(day, "16:30", "22:29", True)
    assert steps(plan)[0] == ("Outlets", "17:15:00", "16:15:00")
    assert plan["steps"][0]["clocks"] == ["17:15:00", "16:15:00"]
    assert plan["steps"][0]["trigger"] == 0
    # This is what the card does.
    for entity_id, at_ in (
        ("outlets", "16:15:00"),
        ("lights", "16:29:30"),
        ("lights_on", "22:31:00"),
    ):
        item = hass.data["automation"].get_entity(f"automation.{entity_id}")
        item.raw_config["triggers"] = [{"trigger": "time", "at": at_}]
    await change(day, "16:30", "22:29", lasting=True)
    shows = hass.data[DATA_CHECKS].get(day.entry).shows
    assert {clock(show.start.timestamp()) for show in shows} == {"16:30:00"}
    day.fpp.switch(True)
    day.log.clear()
    await day.until("23:59")
    expected = [item for item in EARLY + LONGER if item[0][0] not in "LO"]
    assert [item for item in log(day) if item[0][0] not in "LO"] == expected
    assert [
        (item["startTime"], item["endTime"], item["startDate"]) for item in day.fpp.file
    ] == [
        ("16:23:00", "16:23:00", "2026-11-27"),
        ("16:24:00", "16:24:00", "2026-11-27"),
        ("16:25:00", "16:25:00", "2026-11-27"),
        ("16:30:00", "22:29:00", "2026-11-27"),
        ("22:28:00", "22:28:00", "2026-11-27"),
        ("22:45:00", "22:45:00", "2026-11-27"),
    ]
    assert not known(day).lasting


async def test_lasting_twice_and_once(hass: HomeAssistant, day: Day) -> None:
    """All while the power is off."""
    await day.begin("14:00", power=False)
    await change(day, "17:00", None)
    await change(day, "17:15", None, lasting=True)
    assert (await preview(day))["usual"] == [at("17:15"), at("21:59")]
    await change(day, "17:20", None, lasting=True)
    await change(day, "17:40", None, card=[])
    day.log.clear()
    day.fpp.switch(True)
    await day.until("18:00")
    assert [item for item in log(day) if item[0] in (OFF, "show")] == [
        (OFF, "17:33:00"),
        ("show", "17:40:00"),
    ]
    await day.until("23:59")
    assert [item["startTime"] for item in day.fpp.file[:4]] == [
        "17:13:00",
        "17:14:00",
        "17:15:00",
        "17:20:00",
    ]


async def test_lasting_during_the_show(day: Day) -> None:
    await day.begin("14:00", power=True)
    await day.until("20:00")
    day.log.clear()
    await change(day, None, "22:29", lasting=True)
    assert day.fpp.show_end == at("22:29")
    await day.until("23:59")
    assert [item for item in log(day) if item[0] != "Lights on"] == [
        LONGER[0],
        LONGER[1],
        LONGER[3],
    ]
    assert day.fpp.file[3]["endTime"] == "22:29:00"


async def test_lasting_lost_answer(day: Day, monkeypatch: pytest.MonkeyPatch) -> None:
    """FPP saves it, but nobody hears about it."""
    await day.begin("14:00", power=True)
    client = day.entry.runtime_data.client
    save, answers = client.save_schedule_entries, []

    async def lose(entries: list[dict[str, Any]]) -> None:
        await save(entries)
        if not answers:
            answers.append(1)
            raise FppError("no answer")

    monkeypatch.setattr(client, "save_schedule_entries", lose)
    await change(day, "16:30", None, lasting=True)
    await day.until("14:05")
    assert [item["startTime"] for item in day.fpp.file[:4]] == [
        "16:23:00",
        "16:24:00",
        "16:25:00",
        "16:30:00",
    ]


async def test_lasting_not_past_midnight(day: Day) -> None:
    await day.begin("14:00", power=True)
    assert "one evening" in (await preview(day, None, "23:50", True))["problem"]


async def test_other_days(day: Day, monkeypatch: pytest.MonkeyPatch) -> None:
    """A command that only runs on another day moves with the show of that day."""
    monday = entry("Snow", "17:00") | {
        "startDate": "2026-12-28",
        "endDate": "2026-12-28",
    }
    monkeypatch.setattr(Scheduler, "usual_file", [*Scheduler.usual_file, monday])
    await day.begin("14:00", power=True)
    assert "Snow" not in [name for name, *_ in steps(await preview(day, "16:30"))]
    plan = await preview(day, "16:30", None, True)
    assert ("Snow", "17:00:00", "16:00:00") in steps(plan)
    await change(day, "16:30", None, lasting=True)
    assert day.fpp.file[-1]["startTime"] == "16:00:00"


# The card


async def test_card(hass: HomeAssistant, day: Day, hass_ws_client) -> None:
    await day.begin("14:00", power=True)
    client = await hass_ws_client(hass)

    async def ask(kind: str = "times", **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": f"fpp/{kind}", "entity_id": PLAYER, "automations": CARD, **data}
        )
        return await client.receive_json()

    plan = (await ask(start=at("17:00")))["result"]
    assert plan["steps"][0]["to"] == at("16:45")
    assert (await ask(start=at("17:00"), do=True))["success"]
    assert (await ask("extend", minutes=30))["success"]
    assert (await ask())["result"]["current"] == [at("17:00"), at("22:29")]
    day.log.clear()
    assert (await ask(start=at("17:30"), lasting=True, do=True, catch_up=CARD[:1]))[
        "success"
    ]
    await hass.async_block_till_done()
    assert [name for name, _ in day.log] == ["Outlets"]


async def test_old_store(hass: HomeAssistant, day: Day, hass_storage) -> None:
    """An older version was in the middle of something."""
    held = {"entity_id": "automation.lights"}
    for name, key, state in (
        ("early", "steps", {"hold": "held"}),
        ("extend", "runs", {"state": "held"}),
    ):
        hass_storage[f"fpp.{name}"] = {
            "version": 1,
            "minor_version": 1,
            "key": f"fpp.{name}",
            "data": {"x": {key: [held | state]}},
        }
    calls: list[Any] = []
    hass.bus.async_listen("call_service", lambda event: calls.append(event.data))
    await day.begin("14:00", power=True)
    turned = [call for call in calls if call["service"] == "turn_on"]
    assert len(turned) == 2
    assert "fpp.early" not in hass_storage


# How the entries change


def test_make_and_put_back() -> None:
    usual = [entry(OFF, "17:23"), entry(SHOW, "17:30", "21:59"), entry("Late", "22:00")]
    after = {"startDate": "2026-12-28"}
    first = on_day(usual[1], _time("17:00"), _time("21:59"))
    second = on_day(usual[1], _time("17:10"), _time("21:59"))
    patch, other = Patch(usual[1], after, [first]), Patch(usual[1], after, [second])
    changed = make_changes(usual, [patch])
    # Its place tells FPP how important it is.
    assert [item["startTime"] for item in changed] == [
        "17:23:00",
        "17:00:00",
        "22:00:00",
        "17:30:00",
    ]
    for patches in (
        [patch],
        [patch, other],
        [other, patch],
        [Patch(usual[1], after), patch],
    ):
        assert put_back(changed, patches) == usual
        assert put_back(usual, patches) == usual
    # Someone changed the usual one, or deleted it.
    changed[3] = changed[3] | {"endTime": "21:00:00"}
    assert put_back(changed, [patch])[1] == usual[1] | {"endTime": "21:00:00"}
    assert put_back(changed[:3], [patch]) == [usual[0], usual[2]]


def _time(text: str) -> Any:
    from homeassistant.util import dt as dt_util

    from .evening import ZONE

    return dt_util.utc_from_timestamp(at(text)).astimezone(ZONE)


def test_shift() -> None:
    show = entry(SHOW, "17:30", "23:45")
    assert shift(show, -1800, 1800) == show | {
        "startTime": "17:00:00",
        "endTime": "00:15:00",
    }
    sun = show | {"startTime": "SunSet", "startTimeOffset": 10}
    assert shift(sun, 1800, 0) == sun | {"startTimeOffset": 40}
