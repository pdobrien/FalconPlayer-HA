"""Weather alerts."""

from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM
import pytest

from custom_components.fpp.api import FppShow
from custom_components.fpp.check import DATA_CHECKS
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.outlook import (
    DATA_OUTLOOKS,
    find_expected,
    is_quiet,
    parse_forecast,
    usual_options,
)

from .conftest import add
from .fake_fpp import FakeFpp

ZONE = ZoneInfo("America/New_York")
NOON = datetime(2026, 12, 27, 12, 0, tzinfo=ZONE)
NWS = "weather.nws"
METEO = "weather.open_meteo"
PHONE = "notify.phone"
OPTIONS = {
    "weather": True,
    "weather_sources": [NWS, METEO],
    "weather_notify": [PHONE],
    "weather_rain": True,
    "weather_rain_chance": 50,
    "weather_snow": True,
    "weather_snow_chance": 30,
    "weather_wind": True,
    "weather_wind_speed": 30,
    "weather_quiet": True,
    "weather_quiet_from": "22:00:00",
    "weather_quiet_until": "07:00:00",
}


class Sky:
    """The forecasts, which these tests decide on, and the messages about them."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.hours: dict[str, dict[int, dict[str, Any]]] = {NWS: {}, METEO: {}}
        self.usual = {
            NWS: {"precipitation_probability": 5, "wind_speed": 8},
            METEO: {"precipitation": 0.0, "wind_speed": 9, "wind_gust_speed": 14},
        }
        self.messages: list[str] = []
        self.broken: set[str] = set()

    def setup(self) -> None:
        for entity_id in self.hours:
            self.hass.states.async_set(
                entity_id,
                "cloudy",
                {
                    "supported_features": 2,
                    "wind_speed_unit": "mph",
                    "precipitation_unit": "in",
                    "temperature_unit": "°F",
                },
            )
        self.hass.states.async_set("weather.daily", "sunny", {"supported_features": 1})

        async def forecasts(call: ServiceCall) -> dict[str, Any]:
            entity_id = call.data["entity_id"]
            if entity_id in self.broken:
                raise RuntimeError("offline")
            now = dt_util.now().replace(minute=0, second=0, microsecond=0)
            midnight = NOON.replace(hour=0)
            steps = []
            for n in range(-1, 60):
                at = now + timedelta(hours=n)
                hour = round((at - midnight).total_seconds() / 3600)
                steps.append(
                    {"datetime": at.isoformat(), "condition": "cloudy"}
                    | {"temperature": 50}
                    | self.usual[entity_id]
                    | self.hours[entity_id].get(hour, {})
                )
            return {entity_id: {"forecast": steps}}

        async def send(call: ServiceCall) -> None:
            assert call.data["entity_id"] in (PHONE, [PHONE])
            self.messages.append(f"{call.data['title']}: {call.data['message']}")

        self.hass.services.async_register(
            "weather",
            "get_forecasts",
            forecasts,
            supports_response=SupportsResponse.ONLY,
        )
        self.hass.services.async_register("notify", "send_message", send)

    async def look(self) -> list[str]:
        """Return the messages of one look."""
        self.messages.clear()
        await self.hass.data[DATA_OUTLOOKS].async_look()
        await self.hass.async_block_till_done()
        return list(self.messages)

    def expect(self, entity_id: str, hours: Any, **what: Any) -> None:
        for hour in hours:
            self.hours[entity_id][hour] = what


@pytest.fixture
async def sky(hass: HomeAssistant, freezer) -> Sky:
    await hass.config.async_set_time_zone("America/New_York")
    hass.config.units = US_CUSTOMARY_SYSTEM
    hass.config.country = "US"
    freezer.move_to(NOON)
    sky = Sky(hass)
    sky.setup()
    return sky


async def test_messages(hass: HomeAssistant, fpp: FakeFpp, sky: Sky, freezer) -> None:
    """Tell about each thing once."""
    events: list[Any] = []
    hass.bus.async_listen("fpp_weather_alert", events.append)
    await add(hass, fpp, options=OPTIONS)
    assert await sky.look() == []

    # Too small a chance, and too far away
    sky.expect(NWS, range(19, 23), condition="rainy", precipitation_probability=40)
    sky.expect(NWS, range(37, 40), condition="rainy", precipitation_probability=90)
    assert await sky.look() == []

    sky.expect(NWS, range(19, 23), condition="rainy", precipitation_probability=70)
    assert await sky.look() == [
        "Weather alert: Rain from 7 PM until 11 PM (70% chance)."
    ]
    assert events[-1].data["alerts"][0]["kind"] == "rain"
    assert events[-1].data["alerts"][0]["start"] == "2026-12-27T19:00:00-05:00"
    assert await sky.look() == []

    # It changes a bit, goes away and comes back.
    sky.expect(NWS, range(18, 24), condition="rainy", precipitation_probability=80)
    assert await sky.look() == []
    kept, sky.hours[NWS] = sky.hours[NWS], {}
    assert await sky.look() == []
    sky.hours[NWS] = kept
    assert await sky.look() == []

    # Much earlier than told
    sky.expect(NWS, range(14, 18), condition="pouring", precipitation_probability=95)
    assert await sky.look() == [
        "Weather alert: Rain from 2 PM until midnight (95% chance)."
    ]

    # The rain of the next day comes within 24 hours, which is another spell.
    freezer.move_to(NOON.replace(hour=16))
    assert await sky.look() == [
        (
            "Weather alert: Rain now until midnight"
            " and from tomorrow at 1 PM (95% chance)."
        )
    ]
    assert await sky.look() == []


async def test_wind(hass: HomeAssistant, fpp: FakeFpp, sky: Sky) -> None:
    """Gusts count, and one forecast is enough."""
    entry = await add(hass, fpp, options=OPTIONS)
    sky.expect(METEO, range(20, 26), wind_speed=22, wind_gust_speed=31)
    sky.expect(METEO, [23], wind_speed=24, wind_gust_speed=36)
    hass.data[DATA_CHECKS].get(entry).shows = [
        FppShow("Christmas", NOON.replace(hour=17), NOON.replace(hour=22))
    ]
    assert await sky.look() == [
        (
            "Weather alert: Wind up to 24 mph, with gusts up to 36 mph from 8 PM until"
            " tomorrow at 2 AM (strongest around 11 PM), also during the show."
        )
    ]
    sky.expect(METEO, [23], wind_speed=26, wind_gust_speed=40)
    assert await sky.look() == []
    sky.expect(METEO, [23], wind_speed=30, wind_gust_speed=46)
    assert len(await sky.look()) == 1
    # Without gusts, the wind itself has to be that strong.
    sky.hours[METEO] = {}
    sky.expect(NWS, [15, 16], wind_speed=29)
    assert await sky.look() == []


async def test_snow(hass: HomeAssistant, fpp: FakeFpp, sky: Sky) -> None:
    """Go by the condition, and otherwise by the temperature."""
    await add(hass, fpp, options=OPTIONS)
    sky.expect(NWS, [15, 16], condition="snowy", precipitation_probability=30)
    sky.expect(METEO, [17], precipitation=0.05, temperature=28)
    assert await sky.look() == [
        "Weather alert: Snow from 3 PM until 6 PM (30% chance)."
    ]
    # A trace without a chance is nothing.
    sky.expect(METEO, [18], precipitation=0.001, condition="rainy")
    assert await sky.look() == []
    sky.expect(METEO, [18, 19], precipitation=0.1, condition="rainy")
    assert await sky.look() == [
        "Weather alert: Rain from 6 PM until 8 PM (about 0.2 in)."
    ]


async def test_night(hass: HomeAssistant, fpp: FakeFpp, sky: Sky, freezer) -> None:
    """Wait for the morning, unless someone wants to be woken."""
    entry = await add(hass, fpp, options=OPTIONS)
    freezer.move_to(NOON.replace(hour=22, minute=30))
    sky.expect(NWS, range(25, 40), condition="rainy", precipitation_probability=90)
    assert await sky.look() == []
    freezer.move_to(NOON + timedelta(hours=18, minutes=55))
    assert await sky.look() == []
    freezer.move_to(NOON + timedelta(hours=19, minutes=1))
    assert await sky.look() == ["Weather alert: Rain now until 4 PM (90% chance)."]
    hass.config_entries.async_update_entry(
        entry, options=OPTIONS | {"weather_quiet": False}
    )
    freezer.move_to(NOON.replace(hour=23))
    assert len(await sky.look()) == 1  # with other options, tell again


def test_quiet() -> None:
    """The quiet hours can be any, also during the day."""

    def quiet(start: str, end: str, *now: int, on: bool = True) -> bool:
        return is_quiet(
            {
                "weather_quiet": on,
                "weather_quiet_from": start,
                "weather_quiet_until": end,
            },
            time(*now),
        )

    assert quiet("23:30", "06:15:00", 23, 30)
    assert quiet("23:30", "06:15:00", 6, 14)
    assert not quiet("23:30", "06:15:00", 6, 15)
    assert not quiet("23:30", "06:15:00", 12)
    assert quiet("09:00", "17:00", 9)
    assert not quiet("09:00", "17:00", 17)
    assert not quiet("09:00", "17:00", 12, on=False)


async def test_providers(hass: HomeAssistant, fpp: FakeFpp, sky: Sky) -> None:
    """Many forecasts have the same name, so tell who makes them."""
    entry = await add(hass, fpp)
    registry = er.async_get(hass)
    hass.states.async_remove(NWS)
    hass.states.async_remove(METEO)
    registry.async_get_or_create("weather", "gone", "1", suggested_object_id="nws")
    registry.async_get_or_create(
        "weather", "fpp", "2", suggested_object_id="open_meteo"
    )
    for entity_id in (NWS, METEO, "weather.yaml"):
        hass.states.async_set(entity_id, "sunny", {"supported_features": 2})
    sources = hass.data[DATA_OUTLOOKS].describe(entry)["sources"]
    assert {item["entity_id"]: item["provider"] for item in sources} == {
        NWS: "gone",
        METEO: "Falcon Player (FPP) Show Control",
        "weather.yaml": None,
    }


async def test_restart(
    hass: HomeAssistant, fpp: FakeFpp, sky: Sky, hass_storage
) -> None:
    """Do not tell the same again, and work without the controller."""
    entry = await add(hass, fpp, options=OPTIONS)
    sky.expect(NWS, [15, 16], condition="rainy", precipitation_probability=80)
    assert len(await sky.look()) == 1
    memory = hass.data[DATA_OUTLOOKS]._known[entry.entry_id]
    assert memory.told["rain"].until > memory.told["rain"].start
    diagnostics = str(await async_get_config_entry_diagnostics(hass, entry))
    assert PHONE not in diagnostics
    assert NWS not in diagnostics
    await fpp.stop()
    await hass.config_entries.async_unload(entry.entry_id)
    assert await sky.look() == []
    sky.expect(METEO, [15], wind_gust_speed=50)
    assert len(await sky.look()) == 1
    # A forecast that does not answer
    sky.broken = {NWS, METEO}
    assert await sky.look() == []


async def test_card(
    hass: HomeAssistant, fpp: FakeFpp, sky: Sky, hass_ws_client, hass_admin_user
) -> None:
    """Set it up from the card."""
    entry = await add(hass, fpp)
    client = await hass_ws_client(hass)
    player = {"entity_id": "media_player.fpp"}
    await client.send_json_auto_id({"type": "fpp/weather", **player})
    assert (await client.receive_json())["success"]
    first = (await client.receive_json())["event"]
    assert first["options"]["weather"] is False
    assert first["options"]["weather_wind_speed"] == 25
    assert first["unit"] == "mph"
    assert first["expected"] is None
    known = (await client.receive_json())["event"]
    assert {item["entity_id"]: item["gives"] for item in known["sources"]} == {
        NWS: ["chance", "speed"],
        METEO: ["amount", "speed", "gust"],
    }

    async def choose(options: dict[str, Any]) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": "fpp/weather/choose", **player, "options": options}
        )
        while "result" not in (answer := await client.receive_json()) and (
            answer["type"] != "result"
        ):
            pass
        return answer

    sky.expect(NWS, [15], condition="rainy", precipitation_probability=80)
    for wrong, text in (
        ({"weather_sources": []}, "Choose at least one forecast"),
        ({"weather_notify": []}, "Choose who gets the messages"),
        ({"weather_sources": ["weather.daily"]}, "no forecast by the hour"),
        ({"weather_quiet_from": "07:00"}, "two different times"),
    ):
        answer = await choose(OPTIONS | wrong)
        assert text in answer["error"]["message"]
    assert (await choose(OPTIONS | {"weather_rain_chance": 0}))["success"] is False
    assert (await choose(OPTIONS))["success"]
    await hass.async_block_till_done()
    assert entry.options["weather_sources"] == [NWS, METEO]
    assert sky.messages == ["Weather alert: Rain from 3 PM until 4 PM (80% chance)."]
    assert entry.state.name == "LOADED"
    now = hass.data[DATA_OUTLOOKS].describe(entry)
    assert now["expected"][0]["kind"] == "rain"
    assert now["told"]

    sky.messages.clear()
    await client.send_json_auto_id({"type": "fpp/weather/send", **player})
    await client.receive_json()
    await hass.async_block_till_done()
    assert sky.messages == [
        "Weather for the light show: Rain from 3 PM until 4 PM (80% chance)."
    ]
    assert (await choose({"weather": False}))["success"]
    assert entry.options["weather_sources"] == [NWS, METEO]  # for the next time
    assert await sky.look() == []
    assert hass.data[DATA_OUTLOOKS].describe(entry)["expected"] is None

    hass_admin_user.groups = []
    assert (await choose({"weather": False}))["error"]["code"] == "unauthorized"


async def test_options(hass: HomeAssistant, fpp: FakeFpp, sky: Sky) -> None:
    """Set it up in the options, too."""
    entry = await add(hass, fpp)
    sky.expect(NWS, [15], condition="rainy", precipitation_probability=80)
    flows = hass.config_entries.options

    async def send(user_input: dict[str, Any]) -> Any:
        flow = await flows.async_init(entry.entry_id)
        flow = await flows.async_configure(flow["flow_id"], {"next_step_id": "weather"})
        return await flows.async_configure(flow["flow_id"], user_input)

    await sky.look()
    result = await send({**OPTIONS, "weather_notify": []})
    assert result["errors"] == {"weather_notify": "weather_no_phone"}
    result = await send(OPTIONS)
    assert result["type"] == "create_entry"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sky.messages == ["Weather alert: Rain from 3 PM until 4 PM (80% chance)."]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_units(hass: HomeAssistant) -> None:
    """Forecasts can have other units, and larger steps."""
    hass.config.units = METRIC_SYSTEM
    assert usual_options(hass)["weather_wind_speed"] == 40
    now = dt_util.utcnow().timestamp()
    at = [dt_util.utc_from_timestamp(now + 3600 * n).isoformat() for n in (0, 1, 4, 30)]
    hours = parse_forecast(
        hass,
        [
            {"datetime": at[1], "wind_speed": 20, "precipitation": 1},
            {"datetime": at[0], "wind_speed": 5},
            {"datetime": at[2], "wind_speed": None},
            {"datetime": at[3]},
            {"datetime": "nonsense"},
        ],
        {"wind_speed_unit": "m/s", "precipitation_unit": "in"},
    )
    assert [round((hour.end - hour.start) / 3600) for hour in hours] == [1, 3, 6, 6]
    assert hours[1].speed == pytest.approx(72)
    assert hours[1].amount == pytest.approx(25.4)
    (wind,) = find_expected(
        [hours], {"weather_wind": True, "weather_wind_speed": 50}, now
    )
    assert (wind.speed, wind.gust) == (72, None)
