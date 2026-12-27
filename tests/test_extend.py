"""Making a show longer, with everything that follows it."""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import plugins
from custom_components.fpp.extend import DATA_EXTENSIONS, Extensions

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import async_fire_time_changed

ZONE = ZoneInfo("US/Pacific")  # of Home Assistant in tests
PLAYER = "media_player.fpp"
LIGHTS = "automation.house_lights"
OUTLETS = "automation.outlets"
OFF = "Remote Falcon - Turn Viewer Control Off"
ON = "Remote Falcon - Turn Viewer Control On"


def at(clock: str, days: int = 0) -> int:
    """Return a time on the evening of the tests."""
    hour, minute = map(int, clock.split(":"))
    evening = datetime(2026, 12, 27, hour, minute, tzinfo=ZONE)
    return int((evening + timedelta(days=days)).timestamp())


def automation(alias: str, clock: Any, **more: Any) -> dict[str, Any]:
    return {
        "id": alias,
        "alias": alias,
        "triggers": [{"trigger": "time", "at": clock}],
        "actions": [{"event": "ran", "event_data": {"what": alias}}],
        **more,
    }


@pytest.fixture
async def evening(hass: HomeAssistant, fpp: FakeFpp, freezer: FrozenDateTimeFactory):
    """A show until 21:59, and what comes after it."""
    freezer.move_to(dt_util.utc_from_timestamp(at("21:30")))
    fpp.play("Christmas Show")
    fpp.show_end = at("21:59")
    fpp.entries = [
        ("Purge", at("21:58")),
        ("All Lights Off", at("22:05")),
        ("Shutdown", at("22:15")),
        ("Purge", at("17:24", 1)),
        ("Shutdown", at("22:15", 1)),
    ]
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": [
                automation("House lights", "22:01:00"),
                automation("Outlets", ["17:15:00", "22:30:00"]),
                automation("Other", "22:20:00"),
                automation(
                    "Weekdays",
                    None,
                    triggers=[
                        {
                            "platform": "time",
                            "at": "input_datetime.late",
                            "weekday": ["mon", "sun"],
                        },
                        {"platform": "time", "at": "22:40:00", "weekday": "mon"},
                    ],
                ),
                automation("Early", "21:50:00", actions=[]),
                automation("Late", "23:05:00", actions=[]),
                automation(
                    "Both",
                    None,
                    triggers=[
                        {"trigger": "time", "at": "17:15:00", "id": "on"},
                        {"trigger": "time", "at": "22:15:00", "id": "off"},
                    ],
                    actions=[
                        {
                            "choose": [
                                {
                                    "conditions": {"condition": "trigger", "id": what},
                                    "sequence": {
                                        "event": "did",
                                        "event_data": {"what": what},
                                    },
                                }
                                for what in ("on", "off")
                            ]
                        }
                    ],
                ),
                automation(
                    "Sun", None, triggers=[{"trigger": "sun", "event": "sunset"}]
                ),
            ]
        },
    )
    ran: list[tuple[str, str]] = []
    hass.bus.async_listen(
        "ran",
        lambda event: ran.append(
            (event.data["what"], f"{dt_util.as_local(dt_util.utcnow()):%H:%M}")
        ),
    )
    hass.states.async_set("input_datetime.late", "22:08:00", {"has_time": True})
    entry = await add(hass, fpp, options={"later_automations": [LIGHTS, OUTLETS]})

    async def until(clock: str, days: int = 0, step: int = 30) -> None:
        """Let the time pass, in steps as long as what is held."""
        while (now := dt_util.utcnow().timestamp()) < at(clock, days):
            freezer.move_to(
                dt_util.utc_from_timestamp(min(now + step, at(clock, days)))
            )
            async_fire_time_changed(hass)
            await hass.async_block_till_done()

    until.ran, until.entry = ran, entry
    yield until
    # Their timers would outlast the test.
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "all"}, blocking=True
    )


async def extend(hass: HomeAssistant, minutes: int) -> None:
    await hass.services.async_call(
        "fpp",
        "extend_show",
        {"entity_id": PLAYER, "minutes": minutes},
        blocking=True,
    )


def tonight(fpp: FakeFpp) -> list[tuple[str, int]]:
    assert fpp.loaded is not None
    return [item for item in fpp.loaded if item[1] < at("12:00", 1)]


async def extend_later(hass: HomeAssistant, evening, minutes: int) -> None:
    """Without the entity, which is gone for a while after a jump in time."""
    await hass.data[DATA_EXTENSIONS].async_extend(evening.entry, minutes)


async def test_extend(hass: HomeAssistant, fpp: FakeFpp, evening) -> None:
    await extend(hass, 30)
    # Up to just after the last one that belongs to the show
    assert ("Extend Schedule", ["1800", str(45 * 60 + 30)]) in fpp.calls
    assert fpp.show_end == at("22:29")
    assert tonight(fpp) == [
        ("Purge", at("22:28")),
        ("All Lights Off", at("22:35")),
        ("Shutdown", at("22:45")),
    ]
    state = hass.states.get("sensor.fpp_scheduled_end")
    assert dt_util.parse_datetime(state.state).timestamp() == at("22:29")

    await evening("22:00")
    assert hass.states.get(LIGHTS).state == "on"
    freeze = "22:01"
    await evening(freeze)
    assert hass.states.get(LIGHTS).state == "off"
    await evening("22:02")
    assert hass.states.get(LIGHTS).state == "on"
    # The controllers are off by now.
    fpp.off = True
    await evening("23:30")
    # Those that nobody chose are left alone.
    assert evening.ran == [
        ("Other", "22:20"),
        ("House lights", "22:31"),
        ("Outlets", "23:00"),
    ]
    # The next evening is as always.
    evening.ran.clear()
    await evening("22:00", 1, step=1800)
    await evening("23:00", 1)
    assert evening.ran == [
        ("Sun", "17:00"),
        ("Outlets", "17:30"),
        ("House lights", "22:01"),
        ("Other", "22:20"),
        ("Outlets", "22:30"),
        ("Weekdays", "22:40"),
    ]
    assert not hass.data[DATA_EXTENSIONS]._known


async def test_without_extending(hass: HomeAssistant, evening) -> None:
    await evening("23:30")
    assert evening.ran == [
        ("House lights", "22:01"),
        ("Other", "22:20"),
        ("Outlets", "22:30"),
    ]


async def test_twice_and_back(hass: HomeAssistant, fpp: FakeFpp, evening) -> None:
    await extend(hass, 30)
    await extend(hass, 15)
    assert tonight(fpp)[-1] == ("Shutdown", at("23:00"))
    extensions = hass.data[DATA_EXTENSIONS]
    preview = await extensions.async_preview(evening.entry, None)
    assert preview["extended"] == 45
    await extensions.async_extend(evening.entry, None)
    assert fpp.show_end == at("21:59")
    assert tonight(fpp)[-1] == ("Shutdown", at("22:15"))
    await evening("23:30")
    assert ("House lights", "22:01") in evening.ran
    assert ("Outlets", "22:30") in evening.ran
    assert len(evening.ran) == 3


async def test_too_late_to_extend_again(
    hass: HomeAssistant, fpp: FakeFpp, evening
) -> None:
    await extend(hass, 30)
    await evening("22:10")
    # FPP would forget to shut down.
    with pytest.raises(HomeAssistantError, match="until 21:58"):
        await extend_later(hass, evening, 15)
    assert tonight(fpp)[-1] == ("Shutdown", at("22:45"))
    assert fpp.show_end == at("22:29")


@pytest.mark.parametrize(
    ("change", "minutes", "message"),
    [
        ({"show_end": None}, 30, "Only a show"),
        ({"state": "stopping gracefully"}, 30, "Only a show"),
        ({"show_end": at("21:30") + 5}, 30, "about to end"),
        ({"entries": [("Shutdown", at("21:30") + 5)]}, 30, "in a few seconds"),
        ({"entries": [("Shutdown", at("23:20"))]}, 60, "midnight"),
        ({"shows": [("Late show", at("22:20"), at("23:00"))]}, 30, "another playlist"),
    ],
)
async def test_cannot_extend(
    hass: HomeAssistant,
    fpp: FakeFpp,
    evening,
    change: dict[str, Any],
    minutes: int,
    message: str,
) -> None:
    for key, value in change.items():
        setattr(fpp, key, value)
    with pytest.raises(HomeAssistantError, match=message):
        await extend(hass, minutes)
    preview = await hass.data[DATA_EXTENSIONS].async_preview(evening.entry, minutes)
    assert message in preview["problem"]
    assert "Extend Schedule" not in [name for name, _ in fpp.calls]
    assert not hass.data[DATA_EXTENSIONS]._known


async def test_too_long(hass: HomeAssistant, fpp: FakeFpp, evening) -> None:
    fpp.entries = []
    await extend(hass, 90)
    # Nothing follows in FPP, so its schedule can stay as it is.
    assert ("Extend Schedule", ["5400", "0"]) in fpp.calls
    with pytest.raises(HomeAssistantError, match="at most 120"):
        await extend(hass, 31)


async def test_requests(
    hass: HomeAssistant, fpp: FakeFpp, evening, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They were turned off a moment ago, but the show goes on."""
    monkeypatch.setattr(plugins, "REMOTE_FALCON_URL", f"{fpp.url}/rf")
    fpp.show_details = {"preferences": {"viewerControlEnabled": False}}
    fpp.entries += [(OFF, at("21:25")), (OFF, at("21:25", 1))]
    hass.config_entries.async_update_entry(
        evening.entry,
        options={"remote_falcon_token": "t", "remote_falcon_secret": "s" * 32},
    )
    await hass.config_entries.async_reload(evening.entry.entry_id)
    extensions = hass.data[DATA_EXTENSIONS]
    preview = await extensions.async_preview(evening.entry, 30)
    assert preview["requests"] == at("21:55")
    await extensions.async_extend(evening.entry, 30)
    assert fpp.calls[-1] == (ON, [])
    # Everything again, but the requests are on already.
    await extensions.async_extend(evening.entry, 5)
    assert [name for name, _ in fpp.calls].count(ON) == 1
    await evening("21:59")
    assert OFF not in [name for name, _ in fpp.calls]
    await evening("22:01")
    assert [name for name, _ in fpp.calls].count(OFF) == 1


async def test_not_moved(hass: HomeAssistant, fpp: FakeFpp, evening) -> None:
    fpp.stuck = True
    with pytest.raises(HomeAssistantError, match="Purge, All Lights Off, Shutdown"):
        await extend(hass, 30)
    # The show does run longer, so the rest has to wait.
    await evening("23:30")
    assert ("House lights", "22:31") in evening.ran


async def test_lost_answer(
    hass: HomeAssistant, fpp: FakeFpp, evening, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = fpp._command
    fails = True

    def command(body):
        if fails or body["command"] != "Extend Schedule":
            answer = real(body)
        answer.set_status(500)
        return answer

    monkeypatch.setattr(fpp, "_command", command)
    await extend(hass, 30)
    assert fpp.show_end == at("22:29")
    assert [name for name, _ in fpp.calls].count("Extend Schedule") == 1


async def test_second_show(hass: HomeAssistant, fpp: FakeFpp, evening) -> None:
    await extend(hass, 15)
    await evening("22:40")
    # FPP still remembers the 15 minutes.
    fpp.show_end, fpp.show_planned = at("23:00"), None
    fpp.entries.append(("Late", at("23:05")))
    fpp.loaded = None
    await extend_later(hass, evening, 20)
    assert ("POST", "schedule/reload") in fpp.requests
    assert ("Late", at("23:25")) in fpp.loaded


@pytest.mark.parametrize(
    ("down", "up", "ran"),
    [
        # While it was held
        ("22:01", "22:05", "22:31"),
        # Over the time that it should have run
        ("22:10", "22:50", "22:50"),
        ("21:50", "22:10", "22:31"),
    ],
)
async def test_restart(
    hass: HomeAssistant,
    fpp: FakeFpp,
    evening,
    freezer: FrozenDateTimeFactory,
    down: str,
    up: str,
    ran: str,
) -> None:
    await extend(hass, 30)
    await evening(down)
    hass.data[DATA_EXTENSIONS].async_stop(None)
    evening.ran.clear()
    freezer.move_to(dt_util.utc_from_timestamp(at(up)))
    extensions = Extensions(hass)
    await extensions.async_load()
    await extensions.async_start()
    await hass.async_block_till_done()
    assert hass.states.get(LIGHTS).state == "on"
    # Nothing here comes from a time that was missed.
    await evening("23:30")
    assert ("House lights", ran) in evening.ran
    assert ("Outlets", "23:00") in evening.ran
    extensions.async_stop(None)


async def test_turned_off_by_hand(hass: HomeAssistant, evening) -> None:
    await extend(hass, 30)
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": LIGHTS}, blocking=True
    )
    await evening("23:30")
    assert hass.states.get(LIGHTS).state == "off"
    assert "House lights" not in [name for name, _ in evening.ran]


async def test_weekdays(hass: HomeAssistant, evening) -> None:
    hass.config_entries.async_update_entry(
        evening.entry, options={"later_automations": ["automation.weekdays"]}
    )
    preview = await hass.data[DATA_EXTENSIONS].async_preview(evening.entry, 30)
    # It is a Sunday.
    assert [move["from"] for move in preview["moves"] if move["automation"]] == [
        at("22:08")
    ]


async def test_removed_while_held(hass: HomeAssistant, evening) -> None:
    await extend(hass, 30)
    await evening("22:01")
    assert hass.states.get(LIGHTS).state == "off"
    await hass.config_entries.async_remove(evening.entry.entry_id)
    assert hass.states.get(LIGHTS).state == "on"


async def test_card(hass: HomeAssistant, fpp: FakeFpp, evening, hass_ws_client) -> None:
    client = await hass_ws_client(hass)

    async def ask(**data: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": "fpp/extend", "entity_id": PLAYER, **data}
        )
        return await client.receive_json()

    result = (await ask(minutes=30))["result"]
    assert result["extended"] == 0
    assert [
        (move["name"], move["from"], move["to"], move["automation"])
        for move in result["moves"]
    ] == [
        ("Purge", at("21:58"), at("22:28"), False),
        ("The show ends", at("21:59"), at("22:29"), False),
        ("House lights", at("22:01"), at("22:31"), True),
        ("All Lights Off", at("22:05"), at("22:35"), False),
        ("Shutdown", at("22:15"), at("22:45"), False),
        ("Outlets", at("22:30"), at("23:00"), True),
    ]
    assert fpp.show_end == at("21:59")
    assert (await ask(minutes=30, do=True))["success"]
    assert fpp.show_end == at("22:29")
    assert (await ask(minutes=0))["result"]["extended"] == 30
    assert not (await ask(minutes=100, do=True))["success"]


async def test_options(hass: HomeAssistant, evening) -> None:
    options = hass.config_entries.options

    async def choose(*chosen: str) -> dict[str, Any]:
        flow = await options.async_init(evening.entry.entry_id)
        flow = await options.async_configure(
            flow["flow_id"], {"next_step_id": "after_show"}
        )
        return await options.async_configure(
            flow["flow_id"], {"later_automations": list(chosen)}
        )

    flow = await choose(LIGHTS, "automation.sun")
    assert flow["errors"] == {"later_automations": "no_fixed_time"}
    assert flow["description_placeholders"]["names"] == "Sun"
    flow = await choose(LIGHTS)
    assert flow["data"]["later_automations"] == [LIGHTS]
    await hass.async_block_till_done()


async def test_on_the_card(
    hass: HomeAssistant, fpp: FakeFpp, evening, hass_ws_client
) -> None:
    """Those on the card move, if they run within an hour after the show."""
    hass.config_entries.async_update_entry(evening.entry, options={})
    client = await hass_ws_client(hass)

    async def ask(automations: list[str], **more: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {
                "type": "fpp/extend",
                "entity_id": PLAYER,
                "minutes": 30,
                "automations": automations,
                **more,
            }
        )
        return await client.receive_json()

    every = [LIGHTS, OUTLETS, "automation.sun", "automation.late", "automation.early"]
    moves = (await ask(every))["result"]["moves"]
    assert [move["name"] for move in moves if move["automation"]] == [
        "House lights",
        "Outlets",
    ]
    assert not any(m["automation"] for m in (await ask([]))["result"]["moves"])
    assert (await ask(["light.porch"]))["error"]["code"] == "invalid_format"
    assert (await ask(every, do=True))["success"]
    # Again, from somewhere that does not know them
    await extend(hass, 15)
    await evening("23:20")
    assert [item for item in evening.ran if item[0] != "Weekdays"] == [
        ("Other", "22:20"),
        ("House lights", "22:46"),
        ("Outlets", "23:15"),
    ]


async def test_which_trigger(hass: HomeAssistant, evening) -> None:
    """An automation can do other things at other times."""
    hass.config_entries.async_update_entry(
        evening.entry, options={"later_automations": ["automation.both"]}
    )
    did: list[str] = []
    hass.bus.async_listen("did", lambda event: did.append(event.data["what"]))
    await extend(hass, 30)
    await evening("22:44")
    assert did == []
    await evening("22:50")
    assert did == ["off"]
