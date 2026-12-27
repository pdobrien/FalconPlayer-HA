"""Brightness that follows the daylight."""

from collections.abc import AsyncGenerator
from datetime import timedelta
from itertools import pairwise
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import daylight
from custom_components.fpp.daylight import DATA_DAYLIGHT, share_of_day

from .conftest import add
from .fake_fpp import FakeFpp

SWITCH = "switch.fpp_brightness_by_daylight"
LUX = "sensor.outside"
SENSOR = {
    "daylight": "sensor",
    "daylight_sensor": LUX,
    "daylight_dark": 5,
    "daylight_dark_brightness": 40,
    "daylight_light": 1000,
    "daylight_light_brightness": 100,
}
SUN = {
    **SENSOR,
    "daylight": "sun",
    "daylight_dark": -6,
    "daylight_light": 6,
}


class Outside:
    """The sky, which these tests decide on."""

    height = 20.0
    rising = False

    def __call__(self, _: HomeAssistant, when: Any = None) -> float:
        later = when is not None and when > dt_util.utcnow() + timedelta(seconds=30)
        return self.height + (later and (0.2 if self.rising else -0.2))


@pytest.fixture
async def sky(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[Outside]:
    outside = Outside()
    monkeypatch.setattr(daylight, "sun_height", outside)
    yield outside
    # The last change asks for a refresh a little later.
    for entry in hass.config_entries.async_entries("fpp"):
        await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def shine(hass: HomeAssistant, value: Any, unit: str | None = "lx") -> None:
    hass.states.async_set(LUX, str(value), {"unit_of_measurement": unit})


async def look(hass: HomeAssistant, entry: Any, times: int = 1) -> None:
    """Let some time pass, without waiting for it."""
    for _ in range(times):
        await hass.data[DATA_DAYLIGHT].get(entry).async_look()
    await hass.async_block_till_done()


async def refresh(hass: HomeAssistant, entry: Any) -> None:
    await entry.runtime_data.status.async_refresh()
    await entry.runtime_data.hardware.async_refresh()
    await hass.async_block_till_done()


async def move(hass: HomeAssistant, service: str, entity_id: str, **data: Any) -> None:
    await hass.services.async_call(
        entity_id.split(".")[0], service, {"entity_id": entity_id, **data}, True
    )
    await hass.async_block_till_done()


def told(fpp: FakeFpp) -> list[int]:
    return [int(args[0]) for name, args in fpp.calls if name == "Brightness"]


@pytest.mark.parametrize(
    ("value", "dark", "light", "lux", "share"),
    [
        (0, -6, 6, False, 0.5),
        (-20, -6, 6, False, 0),
        (50, -6, 6, False, 1),
        # Lower can also be brighter.
        (900, 1000, 0, False, 0.1),
        (2000, 1000, 0, False, 0),
        # Ten times more light is as much of a step everywhere.
        (99, 9, 999, True, 0.5),
        (-1, 0, 999, True, 0),
        (5, 5, 5, False, 1),
    ],
)
def test_share_of_day(
    value: float, dark: float, light: float, lux: bool, share: float
) -> None:
    assert share_of_day(value, dark, light, lux) == pytest.approx(share)


async def test_dusk(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, sky: Outside
) -> None:
    """The lights dim with the light outside, and keep their difference."""
    fpp.brightness, second.brightness = 100, 50
    shine(hass, 20000)
    await add(hass, second)
    entry = await add(hass, fpp, options=SENSOR)
    assert hass.states.get(SWITCH).state == "on"
    # Nothing plays, and nothing is about to.
    await look(hass, entry, 3)
    assert told(fpp) == []

    fpp.play("Christmas Show")
    await refresh(hass, entry)
    assert (fpp.brightness, second.brightness) == (100, 50)
    # A car passes, or a cloud: the middle one of the last readings counts.
    await look(hass, entry, 10)
    shine(hass, 1)
    await look(hass, entry, 4)
    assert fpp.brightness == 100

    shine(hass, 70)
    await look(hass, entry, 40)
    half = fpp.brightness
    assert 65 < half < 75
    assert second.brightness == pytest.approx(half / 2, abs=1)
    # Never much at a time
    steps = told(fpp)
    assert max(a - b for a, b in pairwise(steps)) == 3
    # Before sunset, it also gets brighter again.
    shine(hass, 5000)
    await look(hass, entry, 30)
    assert fpp.brightness == 100

    shine(hass, 0)
    sky.height = -8
    await look(hass, entry, 40)
    assert (fpp.brightness, second.brightness) == (40, 20)
    # After sunset, only the lights of others make it brighter.
    shine(hass, 5000)
    await look(hass, entry, 40)
    assert fpp.brightness == 40
    # Until dawn
    sky.rising = True
    sky.height = -30
    await look(hass, entry, 20)
    assert fpp.brightness == 40
    sky.height = -5
    await look(hass, entry, 40)
    assert fpp.brightness == 100
    # A sensor that is gone changes nothing.
    fpp.calls.clear()
    shine(hass, "unavailable")
    await look(hass, entry, 20)
    assert told(fpp) == []


@pytest.mark.parametrize(
    ("height", "looks", "lowest", "after"),
    [
        # A shadow for two minutes, and for five
        (3, 4, 86, 86),
        (3, 10, 56, 86),
        # After sunset it has to last longer, and what is dimmed stays dimmed.
        (-1, 10, 86, 86),
        (-1, 14, 86, 86),
        (-1, 16, 68, 68),
        (-1, 20, 56, 56),
    ],
)
async def test_shadow(
    hass: HomeAssistant,
    fpp: FakeFpp,
    sky: Outside,
    height: float,
    looks: int,
    lowest: int,
    after: int,
) -> None:
    fpp.brightness = 100
    sky.height = height
    shine(hass, 300)
    entry = await add(hass, fpp, options=SENSOR)
    fpp.play("Christmas Show")
    await refresh(hass, entry)
    await look(hass, entry, 40)
    assert fpp.brightness == 86
    shine(hass, 5)
    await look(hass, entry, looks)
    shine(hass, 300)
    await look(hass, entry, 60)
    assert (min(told(fpp)), fpp.brightness) == (lowest, after)


async def test_more_when_dark(hass: HomeAssistant, fpp: FakeFpp, sky: Outside) -> None:
    """The other way around works too."""
    options = SENSOR | {
        "daylight_dark_brightness": 100,
        "daylight_light_brightness": 50,
    }
    fpp.brightness = 100
    sky.height = -1
    shine(hass, 5000)
    entry = await add(hass, fpp, options=options)
    fpp.play("Christmas Show")
    await refresh(hass, entry)
    assert fpp.brightness == 50
    shine(hass, 1)
    await look(hass, entry, 60)
    assert fpp.brightness == 100
    shine(hass, 5000)
    await look(hass, entry, 60)
    assert fpp.brightness == 100


async def test_sun(hass: HomeAssistant, fpp: FakeFpp, sky: Outside, freezer) -> None:
    """Without a sensor, and with nothing but a player."""
    fpp.brightness = 100
    sky.height = 0
    entry = await add(hass, fpp, options=SUN)
    # Ready when the schedule starts it
    fpp.scheduled = int((dt_util.utcnow() + timedelta(minutes=20)).timestamp())
    await refresh(hass, entry)
    await look(hass, entry)
    assert told(fpp) == []
    freezer.tick(timedelta(minutes=16))
    await refresh(hass, entry)
    await look(hass, entry)
    assert told(fpp) == [70]
    assert hass.states.get(SWITCH).attributes["goal"] == 70

    fpp.play("Christmas Show")
    await refresh(hass, entry)
    sky.height = -9
    await look(hass, entry, 20)
    assert fpp.brightness == 40

    # Once it is over, a test is as bright as always.
    fpp.idle()
    fpp.scheduled += 86400
    await refresh(hass, entry)
    await look(hass, entry)
    assert fpp.brightness == 40
    freezer.tick(timedelta(minutes=6))
    await refresh(hass, entry)
    await look(hass, entry)
    assert fpp.brightness == 100
    fpp.calls.clear()
    await look(hass, entry, 5)
    assert told(fpp) == []


async def test_by_hand(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, sky: Outside, freezer
) -> None:
    """A person decides, until the show is over."""
    fpp.brightness = second.brightness = 100
    await add(hass, second)
    fpp.play("Christmas Show")
    entry = await add(hass, fpp, options=SUN)
    every = "number.fpp_brightness_of_all_controllers"
    await move(hass, "set_value", every, value=80)
    state = hass.states.get(SWITCH)
    assert (state.state, state.attributes["paused"]) == ("off", True)
    sky.height = -9
    await look(hass, entry, 30)
    assert fpp.brightness == 80

    # Unless someone wants it to go on
    await move(hass, "turn_on", SWITCH)
    assert (fpp.brightness, second.brightness) == (40, 40)
    # A new difference is no reason to stop.
    await move(hass, "set_value", "number.garage_brightness", value=20)
    sky.height = 0
    sky.rising = True
    await look(hass, entry, 30)
    assert (fpp.brightness, second.brightness) == (70, 35)
    assert hass.states.get(SWITCH).state == "on"

    # Someone changes it in FPP, which does the same to all.
    fpp.brightness = second.brightness = 90
    for each in hass.config_entries.async_entries("fpp"):
        await each.runtime_data.hardware.async_refresh()
    await look(hass, entry, 3)
    assert hass.states.get(SWITCH).state == "on"
    await look(hass, entry, 3)
    assert hass.states.get(SWITCH).attributes["paused"]
    assert fpp.brightness == 90

    # The next show starts over.
    fpp.idle()
    await refresh(hass, entry)
    await look(hass, entry)
    freezer.tick(timedelta(minutes=6))
    await refresh(hass, entry)
    await look(hass, entry)
    assert fpp.brightness == 90
    assert hass.states.get(SWITCH).state == "on"
    fpp.play("Christmas Show")
    await refresh(hass, entry)
    assert fpp.brightness == 70

    # Off is off.
    await move(hass, "turn_off", SWITCH)
    sky.height = 20
    await look(hass, entry, 30)
    assert fpp.brightness == 70


async def test_stored_by_others(hass: HomeAssistant, hass_storage) -> None:
    """Something that this version does not know is no reason to fail."""
    known = {"on": False, "paused": False, "since": None, "level": 5, "share": 0.5}
    hass_storage["fpp.daylight"] = {"version": 1, "data": {"entry": known}}
    store = daylight.DaylightStore(hass)
    await store.async_load()
    assert store._known["entry"] == daylight.Following(on=False, level=5)


async def test_restart(hass: HomeAssistant, fpp: FakeFpp, sky: Outside) -> None:
    fpp.brightness = 100
    fpp.play("Christmas Show")
    entry = await add(hass, fpp, options=SUN)
    await move(hass, "set_value", "number.fpp_brightness", value=55)
    assert hass.states.get(SWITCH).attributes["paused"]
    sky.height = -9
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    await look(hass, entry, 3)
    assert fpp.brightness == 55
    # Someone does not want it any more.
    hass.config_entries.async_update_entry(entry, options={"daylight": "off"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(SWITCH) is None


async def test_new_controller(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, sky: Outside
) -> None:
    """One that comes later does not take the brightness from the others."""
    fpp.brightness = second.brightness = 100
    sky.height = -9
    fpp.play("Christmas Show")
    entry = await add(hass, fpp, options=SUN)
    assert fpp.brightness == 40
    await add(hass, second)
    await look(hass, entry, 6)
    sky.height, sky.rising = -5, True
    await look(hass, entry, 6)
    assert fpp.brightness == second.brightness == 45


async def test_options(hass: HomeAssistant, fpp: FakeFpp, sky: Outside) -> None:
    fpp.brightness = 100
    entry = await add(hass, fpp)
    options = hass.config_entries.options

    async def start(**data: Any) -> dict[str, Any]:
        flow = await options.async_init(entry.entry_id)
        flow = await options.async_configure(
            flow["flow_id"], {"next_step_id": "daylight"}
        )
        return await options.async_configure(flow["flow_id"], data)

    def suggested(flow: dict[str, Any]) -> dict[str, Any]:
        return {
            str(key): (key.description or {}).get("suggested_value")
            for key in flow["data_schema"].schema
        }

    shine(hass, 312)
    hass.states.async_set("sensor.word", "sunny")
    hass.states.async_set("sensor.raw", "700")
    flow = await start(daylight="sensor")
    assert flow["errors"] == {"daylight_sensor": "no_light_sensor"}
    flow = await start(daylight="sensor", daylight_sensor="sensor.word")
    assert flow["errors"] == {"daylight_sensor": "no_number"}
    # Nobody knows what is usual for this one.
    flow = await start(daylight="sensor", daylight_sensor="sensor.raw")
    assert suggested(flow)["daylight_dark"] is None

    flow = await start(daylight="sensor", daylight_sensor=LUX)
    assert flow["step_id"] == "daylight_sensor"
    assert flow["description_placeholders"]["reading"] == "312 lx"
    assert suggested(flow)["daylight_light"] == 1000
    levels = {key: value for key, value in SENSOR.items() if "daylight_" in key}
    levels.pop("daylight_sensor")
    flow = await options.async_configure(
        flow["flow_id"], levels | {"daylight_light": 5}
    )
    assert flow["errors"] == {"daylight_light": "same_light"}
    flow = await options.async_configure(flow["flow_id"], levels)
    assert flow["data"] == SENSOR
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(SWITCH).state == "on"

    # Lux are no degrees.
    flow = await start(daylight="sun")
    assert flow["step_id"] == "daylight_sun"
    assert suggested(flow)["daylight_dark"] == -6
    assert suggested(flow)["daylight_dark_brightness"] == 40
    flow = await options.async_configure(
        flow["flow_id"], levels | {"daylight_dark": 10, "daylight_light": 0}
    )
    assert flow["errors"] == {"daylight_light": "sun_order"}
    flow = await start(daylight="off")
    assert flow["data"]["daylight"] == "off"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(SWITCH) is None


async def test_card(
    hass: HomeAssistant, fpp: FakeFpp, sky: Outside, hass_ws_client, hass_admin_user
) -> None:
    """See how it is going, and change the options without a reload."""
    fpp.brightness = 100
    sky.height = 0
    entry = await add(hass, fpp)
    client = await hass_ws_client(hass)
    about = {"entity_id": "media_player.fpp"}

    async def choose(**options: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": "fpp/daylight/choose", "options": options} | about
        )
        while (answer := await client.receive_json())["type"] != "result":
            events.append(answer["event"])
        return answer

    events: list[dict[str, Any]] = []
    await client.send_json_auto_id({"type": "fpp/daylight"} | about)
    assert (await client.receive_json())["success"]
    first = (await client.receive_json())["event"]
    assert (first["doing"], first["sun"], first["goal"]) == ("off", 0, None)
    assert first["options"]["daylight"] == "off"
    assert hass.states.get(SWITCH) is None

    levels = {key: value for key, value in SUN.items() if key != "daylight_sensor"}
    assert (await choose(**levels))["success"]
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH).state == "on"
    assert "daylight_sensor" not in entry.options
    assert events[-1] == {
        "options": levels | {"daylight_sensor": None},
        "sun": 0,
        "doing": "waiting",
        "goal": 70,
        "share": 0.5,
    }
    fpp.play("Christmas Show")
    await refresh(hass, entry)
    assert fpp.brightness == 70
    # Other numbers count at once.
    await choose(**levels | {"daylight_dark_brightness": 60})
    assert fpp.brightness == 80
    assert events[-1]["doing"] == "following"
    await move(hass, "set_value", "number.fpp_brightness", value=30)
    await look(hass, entry)
    await choose(daylight="off")
    assert [event["doing"] for event in events if event["doing"] == "paused"]
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH) is None
    assert fpp.brightness == 30
    # The numbers stay for the next time.
    assert entry.options["daylight_dark_brightness"] == 60

    answer = await choose(**levels | {"daylight_dark": 10})
    assert "has to be higher" in answer["error"]["message"]
    answer = await choose(**levels | {"daylight": "sensor"})
    assert "Choose a sensor" in answer["error"]["message"]
    assert not (await choose(daylight="sun"))["success"]
    assert not (await choose(**levels | {"daylight_dark_brightness": 0}))["success"]

    # The controllers are off most of the day.
    assert (await choose(**levels))["success"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert (await choose(**levels | {"daylight_dark": -4}))["success"]
    assert events[-1]["doing"] == "away"
    assert events[-1]["options"]["daylight_dark"] == -4

    hass_admin_user.groups = []
    answer = await choose(daylight="off")
    assert answer["error"]["code"] == "unauthorized"


async def test_real_sun(hass: HomeAssistant) -> None:
    """The one that the other tests replace."""
    hass.config.latitude, hass.config.longitude = 52.37, 4.89
    noon = dt_util.parse_datetime("2026-06-21T11:42:00+00:00")
    assert daylight.sun_height(hass, noon) == pytest.approx(61, abs=0.3)
    night = dt_util.parse_datetime("2026-12-21T23:42:00+00:00")
    assert daylight.sun_height(hass, night) < -55
