"""Ending a show early, with everything that follows it."""

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import plugins
from custom_components.fpp.extend import DATA_EXTENSIONS, Extensions

from .test_early import CARD, PURGE, Day, at, clock, day, moves

__all__ = ["day"]  # a fixture

PLAYER = "media_player.fpp"
LIGHTS = "automation.lights_on"
CONTROL_OFF = "Remote Falcon - Turn Viewer Control Off"
CONTROL_ON = "Remote Falcon - Turn Viewer Control On"


@pytest.fixture
async def evening(day: Day) -> Day:
    """The show has been running for a while."""
    await day.begin("17:00", power=True)
    await day.until("20:30")
    day.log.clear()
    return day


async def end(day: Day, when: str, more: int = 0) -> None:
    await day.hass.data[DATA_EXTENSIONS].async_extend(
        day.entry, None, CARD, sooner=at(when) + more
    )
    await day.hass.async_block_till_done()


async def preview(day: Day, when: str | None = None) -> dict[str, Any]:
    return await day.hass.data[DATA_EXTENSIONS].async_preview(
        day.entry, 0, CARD, when and at(when)
    )


async def test_end_early(hass: HomeAssistant, evening: Day) -> None:
    plan = await preview(evening, "21:15")
    assert moves(plan) == [
        (PURGE, "21:58:00", "21:14:00"),
        ("The show ends", "21:59:00", "21:15:00"),
        ("Lights on", "22:01:00", "21:17:00"),
        ("Shutdown", "22:15:00", "21:31:00"),
    ]
    assert (plan["usual"], plan["end"], plan["extended"]) == (at("21:59"),) * 2 + (0,)
    assert evening.fpp.show_end == at("21:59")

    await end(evening, "21:15")
    state = hass.states.get("sensor.fpp_scheduled_end")
    assert dt_util.parse_datetime(state.state).timestamp() == at("21:15")
    assert "Show ends early, at 21:15 instead of 21:59" in evening.texts()
    plan = await preview(evening)
    assert (plan["usual"], plan["end"]) == (at("21:59"), at("21:15"))
    assert plan["extended"] == -44

    await evening.until("22:00", 40)
    assert hass.states.get(LIGHTS).state == "off"
    await evening.until("22:02")
    assert hass.states.get(LIGHTS).state == "on"
    await evening.until("23:55")
    # Everything once, and the show does not start again
    assert evening.log == [
        (PURGE, "21:14:00"),
        ("end", "21:15:00"),
        ("Lights on", "21:17:00"),
        ("Shutdown", "21:31:00"),
    ]
    # The next evening is as always.
    evening.log.clear()
    evening.fpp.off = False
    extensions = hass.data[DATA_EXTENSIONS]
    assert evening.fpp.delta
    evening.fpp.load_schedule()
    assert evening.fpp.delta == 0
    assert (PURGE, at("21:58", 1)) in evening.fpp.loaded
    assert ("Christmas", at("17:30", 1), at("21:59", 1)) in evening.fpp.shows
    assert not extensions._known[evening.entry.entry_id].runs


async def test_now(hass: HomeAssistant, evening: Day) -> None:
    """What comes before the end cannot wait, so Home Assistant does it."""
    evening.fpp.entry_args[PURGE] = ["all"]
    evening.fpp.load_schedule()
    plan = await preview(evening, "20:30")
    assert moves(plan)[:2] == [
        (PURGE, "21:58:00", "20:30:00"),
        ("The show ends", "21:59:00", "20:30:10"),
    ]
    await end(evening, "20:30")
    assert (PURGE, ["all"]) in evening.fpp.calls
    await evening.until("23:00")
    assert evening.log == [
        (f"early {PURGE}", "20:30:00"),
        ("end", "20:30:10"),
        ("Lights on", "20:32:10"),
        ("Shutdown", "20:46:10"),
    ]


async def test_not_at_this_moment(hass: HomeAssistant, evening: Day) -> None:
    """FPP could run it a second time, or miss it."""
    await end(evening, "20:31")
    assert evening.fpp.show_end == at("20:31") + 10
    await evening.until("20:33")
    assert evening.log[:2] == [(PURGE, "20:30:10"), ("end", "20:31:10")]


async def test_far(hass: HomeAssistant, day: Day) -> None:
    """FPP takes three hours at once."""
    await day.begin("17:00", power=True)
    await day.until("17:40")
    day.log.clear()
    await end(day, "17:45")
    assert [args[0] for name, args in day.fpp.calls if name == "Extend Schedule"] == [
        "-10800",
        "-4440",
    ]
    await day.until("23:00")
    assert day.log == [
        (PURGE, "17:44:00"),
        ("end", "17:45:00"),
        ("Lights on", "17:47:00"),
        ("Shutdown", "18:01:00"),
    ]


async def test_change_of_mind(hass: HomeAssistant, evening: Day) -> None:
    extensions = hass.data[DATA_EXTENSIONS]
    await end(evening, "21:15")
    await end(evening, "21:00")
    assert evening.fpp.show_end == at("21:00")
    # From there, 15 minutes more
    await extensions.async_extend(evening.entry, 15, CARD)
    assert evening.fpp.show_end == at("21:15")
    await extensions.async_extend(evening.entry, None, CARD)
    assert evening.fpp.show_end == at("21:59")
    assert evening.fpp.delta == 0
    await extensions.async_extend(evening.entry, 30, CARD)
    await end(evening, "22:10")
    await end(evening, "21:30")
    await evening.until("23:00")
    assert evening.log == [
        (PURGE, "21:29:00"),
        ("end", "21:30:00"),
        ("Lights on", "21:32:00"),
        ("Shutdown", "21:46:00"),
    ]


async def test_nothing_follows(hass: HomeAssistant, evening: Day) -> None:
    """The schedule must not start the show again, also after an extension."""
    extensions = hass.data[DATA_EXTENSIONS]
    evening.fpp.entries = []
    evening.fpp.load_schedule()
    await extensions.async_extend(evening.entry, 30, CARD)
    assert evening.fpp.delta == 0
    await end(evening, "21:00")
    assert evening.fpp.shows[0][2] == evening.fpp.show_end == at("21:00")
    await extensions.async_extend(evening.entry, 90, CARD)
    assert evening.fpp.shows[0][2] == at("21:59")
    assert evening.fpp.show_end == at("22:30")
    await end(evening, "21:00")
    await evening.until("22:30")
    assert evening.log == [("end", "21:00:00"), ("Lights on", "21:02:00")]


async def test_requests_again(
    hass: HomeAssistant, day: Day, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They are off for the earlier end, and then the show goes on."""
    await day.begin(
        "17:00",
        power=True,
        remote_falcon_token="t",
        remote_falcon_secret="s" * 32,
    )
    fpp = day.fpp
    monkeypatch.setattr(plugins, "REMOTE_FALCON_URL", f"{fpp.url}/rf")
    fpp.extra_commands += [CONTROL_OFF, CONTROL_ON]
    fpp.entries = [(CONTROL_OFF, at("21:50")), ("Shutdown", at("22:15"))]
    fpp.show_details = {"preferences": {"viewerControlEnabled": False}}
    fpp.load_schedule()
    await hass.config_entries.async_reload(day.entry.entry_id)
    await day.until("20:30")
    await end(day, "20:45")
    await day.until("20:40")
    assert (CONTROL_OFF, "20:36:00") in day.log
    extensions = hass.data[DATA_EXTENSIONS]
    # Not that much later
    plan = await extensions.async_preview(day.entry, 1, CARD)
    assert plan["requests"] is None
    assert CONTROL_OFF not in [move["name"] for move in plan["moves"]]
    plan = await extensions.async_preview(day.entry, 30, CARD)
    assert plan["requests"] == at("21:06")
    await extensions.async_extend(day.entry, None, CARD)
    assert (CONTROL_ON, []) in fpp.calls
    await day.until("23:00")
    assert day.log.count((CONTROL_OFF, "21:50:00")) == 1


@pytest.mark.parametrize("up", ["21:40", "22:00", "22:10"])
async def test_restart(hass: HomeAssistant, evening: Day, up: str) -> None:
    await end(evening, "21:15")
    await evening.until("21:16")
    hass.data[DATA_EXTENSIONS].async_stop(None)
    await hass.services.async_call("automation", "turn_off", {"entity_id": LIGHTS})
    await evening.until(up)
    await hass.services.async_call("automation", "turn_on", {"entity_id": LIGHTS})
    extensions = Extensions(hass)
    await extensions.async_load()
    await extensions.async_start()
    await evening.until("23:00")
    # Late, but once
    assert [when for name, when in evening.log if name == "Lights on"] == [f"{up}:00"]
    assert hass.states.get(LIGHTS).state == "on"
    extensions.async_stop(None)


async def test_turned_off_by_hand(hass: HomeAssistant, evening: Day) -> None:
    await end(evening, "21:15")
    await hass.services.async_call("automation", "turn_off", {"entity_id": LIGHTS})
    await evening.until("23:00")
    assert hass.states.get(LIGHTS).state == "off"
    assert "Lights on" not in [name for name, _ in evening.log]


@pytest.mark.parametrize(
    ("when", "message"),
    [
        ("20:15", "This time is over"),
        ("21:59", "ends at 21:59 anyway"),
        ("22:30", "ends at 21:59 anyway"),
    ],
)
async def test_cannot(evening: Day, when: str, message: str) -> None:
    assert message in (await preview(evening, when))["problem"]
    with pytest.raises(HomeAssistantError, match=message):
        await end(evening, when)
    assert "Extend Schedule" not in [name for name, _ in evening.fpp.calls]


async def test_another_show_follows(evening: Day) -> None:
    evening.fpp.usual.append(("Late", at("21:59"), at("22:30")))
    evening.fpp.load_schedule()
    assert "right after" in (await preview(evening, "21:00"))["problem"]


async def test_another_show_later(evening: Day) -> None:
    """It starts as always."""
    evening.fpp.usual.insert(1, ("Late", at("22:20"), at("22:50")))
    evening.fpp.load_schedule()
    await end(evening, "21:15")
    await evening.until("23:00")
    assert evening.log[-3:] == [
        ("Shutdown", "21:31:00"),
        ("show", "22:20:00"),
        ("end", "22:50:00"),
    ]


async def test_lost_halfway(
    hass: HomeAssistant, evening: Day, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What FPP did is what the rest goes by."""
    fpp = evening.fpp
    fpp.usual[0] = ("Christmas", at("17:30"), at("23:59"))
    fpp.show_end = fpp.show_planned = at("23:59")
    fpp.entries = []
    fpp.load_schedule()
    real = fpp.extend
    monkeypatch.setattr(
        fpp, "extend", lambda *a: real(*a) if a[0] == -10800 else "Error"
    )
    with pytest.raises(HomeAssistantError, match="Only a show"):
        await end(evening, "20:45")
    assert fpp.show_end == at("20:59")
    assert clock((await preview(evening))["end"]) == "20:59:00"


async def test_card(hass: HomeAssistant, evening: Day, hass_ws_client) -> None:
    client = await hass_ws_client(hass)

    async def ask(kind: str = "end_early", **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": f"fpp/{kind}", "entity_id": PLAYER, "automations": CARD, **data}
        )
        return await client.receive_json()

    assert (await ask())["result"]["end"] == at("21:59")
    assert len((await ask(end=at("21:15")))["result"]["moves"]) == 4
    assert evening.fpp.show_end == at("21:59")
    assert (await ask(end=at("21:15"), do=True))["success"]
    assert evening.fpp.show_end == at("21:15")
    assert (await ask("extend", minutes=0))["result"]["extended"] == -44
    assert (await ask("extend", minutes=None, do=True))["success"]
    assert evening.fpp.show_end == at("21:59")
    assert not (await ask(end=at("22:15"), do=True))["success"]


async def test_action(hass: HomeAssistant, evening: Day) -> None:
    """It does not know the card, so only what is in the options moves."""

    # After a jump in time, the entity is gone for a while.
    await evening.entry.runtime_data.status.async_refresh()

    async def act(**data: Any) -> None:
        await hass.services.async_call(
            "fpp", "end_show_early", {"entity_id": PLAYER, **data}, blocking=True
        )

    await act(time="21:15:00")
    assert evening.fpp.show_end == at("21:15")
    with pytest.raises(HomeAssistantError, match="This time is over"):
        await act(time="20:00:00")
    await act()
    assert evening.fpp.show_end == at("20:30") + 10
    await evening.until("23:00")
    assert ("Lights on", "22:01:00") in evening.log
