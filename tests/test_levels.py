"""Brightness and volume of a player and its remotes, linked or not."""

from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.fpp import levels
from custom_components.fpp.daylight import DATA_DAYLIGHT

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import async_fire_time_changed

ALL_LIGHT = "number.fpp_brightness_of_all_controllers"
ALL_SOUND = "number.fpp_volume_of_all_controllers"
PLAYER, REMOTE = "media_player.fpp", "media_player.garage"


async def look(hass: HomeAssistant) -> None:
    """Get the levels, as each update does."""
    for entry in hass.config_entries.async_loaded_entries("fpp"):
        await entry.runtime_data.status.async_refresh()
        await entry.runtime_data.hardware.async_refresh()
    await hass.async_block_till_done()


async def align(hass: HomeAssistant, freezer) -> None:
    """Let the time pass in which a difference may only be an old answer."""
    await look(hass)
    freezer.tick(timedelta(seconds=levels.ALIGN_DELAY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    await look(hass)


async def turn(hass: HomeAssistant, entity_id: str, value: float) -> None:
    if entity_id.startswith("number."):
        data = ("number", "set_value", {"value": value})
    else:
        data = ("media_player", "volume_set", {"volume_level": value / 100})
    await hass.services.async_call(
        data[0], data[1], {"entity_id": entity_id, **data[2]}, blocking=True
    )
    await look(hass)


@pytest.fixture
async def both(hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp):
    """Set up a player and a remote."""
    fpp.brightness, second.brightness = 100, 60
    fpp.volume, second.volume = 80, 40

    async def set_up(**options: Any) -> Any:
        entry = await add(hass, fpp, options=options)
        await add(hass, second)
        await look(hass)
        return entry

    yield set_up
    for entry in hass.config_entries.async_loaded_entries("fpp"):
        await hass.config_entries.async_unload(entry.entry_id)


async def test_usual(hass: HomeAssistant, both) -> None:
    """Without a choice, it is as it always was."""
    await both()
    assert hass.states.get(ALL_LIGHT).attributes["link"] == "relative"
    assert hass.states.get(ALL_SOUND) is None


async def test_volume_with_differences(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, both
) -> None:
    await both(link_volume="relative")
    assert hass.states.get(ALL_SOUND).state == "80"
    assert hass.states.get(ALL_SOUND).attributes["max"] == 100
    await turn(hass, ALL_SOUND, 40)
    assert (fpp.volume, second.volume) == (40, 20)
    assert hass.states.get(REMOTE).attributes["volume_level"] == 0.2
    # One by itself is a new difference.
    await turn(hass, REMOTE, 40)
    assert (fpp.volume, second.volume) == (40, 40)
    await turn(hass, ALL_SOUND, 100)
    assert (fpp.volume, second.volume) == (100, 100)
    assert (fpp.brightness, second.brightness) == (100, 60)


async def test_one_volume(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, both, freezer
) -> None:
    """All have the same, whoever changes it."""
    await both(link_volume="absolute")
    await align(hass, freezer)
    assert (fpp.volume, second.volume) == (80, 80)
    for entity_id, level in ((ALL_SOUND, 50), (REMOTE, 30), (PLAYER, 60)):
        await turn(hass, entity_id, level)
        assert (fpp.volume, second.volume) == (level, level)
        assert hass.states.get(ALL_SOUND).state == str(level)

    # What FPP does on the player counts for all, such as in a playlist.
    fpp.volume = 45
    await align(hass, freezer)
    assert (fpp.volume, second.volume) == (45, 45)
    assert hass.states.get(ALL_SOUND).state == "45"
    # On a remote, it does not.
    second.volume = 90
    await align(hass, freezer)
    assert (fpp.volume, second.volume) == (45, 45)
    # An answer from before a change is no difference.
    second.volume = 90
    await look(hass)
    second.volume = 45
    await align(hass, freezer)
    assert [call for call in second.calls if call[0] == "Volume Set"][-1][1] == ["45"]


async def test_does_not_listen(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, both, freezer
) -> None:
    """A controller that keeps its own level is not told forever."""
    await both(link_volume="absolute")
    await align(hass, freezer)
    second.calls.clear()
    freezer.tick(levels.ALIGN_PAUSE)
    for level in range(1, 12):
        second.volume = level
        await align(hass, freezer)
    told = [call for call in second.calls if call[0] == "Volume Set"]
    assert len(told) == levels.ALIGN_TRIES
    # The next evening, it is again.
    freezer.tick(timedelta(days=1))
    second.volume = 40
    await align(hass, freezer)
    assert second.volume == 80
    # A new level is another chance.
    await turn(hass, ALL_SOUND, 70)
    assert second.volume == 70


async def test_one_brightness(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, both, freezer
) -> None:
    """It pauses the daylight when someone changes it in FPP."""
    entry = await both(
        link_brightness="absolute",
        daylight="sun",
        daylight_dark=-90,
        daylight_dark_brightness=100,
        daylight_light=90,
        daylight_light_brightness=100,
    )
    fpp.play("Christmas Show")
    await align(hass, freezer)
    assert (fpp.brightness, second.brightness) == (100, 100)
    daylight = hass.data[DATA_DAYLIGHT].get(entry)
    await daylight.async_look()
    assert daylight.doing == "following"
    fpp.brightness = 70
    await align(hass, freezer)
    assert (fpp.brightness, second.brightness) == (70, 70)
    assert daylight.doing == "paused"
    await turn(hass, "number.garage_brightness", 90)
    assert (fpp.brightness, second.brightness) == (90, 90)


async def test_not_linked(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, both, hass_ws_client
) -> None:
    """Choose it on the card, and the level of all goes away."""
    entry = await both()
    client = await hass_ws_client(hass)

    async def link(**more: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": "fpp/link", "entity_id": PLAYER, **more}
        )
        answer = (await client.receive_json())["result"]
        await hass.async_block_till_done(wait_background_tasks=True)
        return answer

    assert await link() == {
        "link_brightness": {"mode": "relative", "count": 2},
        "link_volume": {"mode": "off", "count": 2},
    }
    answer = await link(options={"link_brightness": "off", "link_volume": "relative"})
    assert answer["link_brightness"]["mode"] == "off"
    assert entry.options == {"link_brightness": "off", "link_volume": "relative"}
    assert er.async_get(hass).async_get(ALL_LIGHT) is None
    assert hass.states.get(ALL_SOUND).state == "80"
    await turn(hass, "number.fpp_brightness", 50)
    assert (fpp.brightness, second.brightness) == (50, 60)
    # The daylight still dims all of them, each from its own level.
    await hass.data[levels.DATA_LEVELS].async_set(entry, 30)
    assert (fpp.brightness, second.brightness) == (25, 30)


async def test_only_an_administrator(
    hass: HomeAssistant, both, hass_ws_client, hass_admin_user
) -> None:
    entry = await both()
    client = await hass_ws_client(hass)
    hass_admin_user.groups = []
    hass_admin_user.mock_policy({"entities": True})
    await client.send_json_auto_id(
        {
            "type": "fpp/link",
            "entity_id": PLAYER,
            "options": {"link_volume": "absolute"},
        }
    )
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
    assert entry.options == {}


async def test_options(hass: HomeAssistant, both) -> None:
    entry = await both()
    flows = hass.config_entries.options
    flow = await flows.async_init(entry.entry_id)
    flow = await flows.async_configure(flow["flow_id"], {"next_step_id": "link"})
    chosen = {"link_brightness": "absolute", "link_volume": "relative"}
    await flows.async_configure(flow["flow_id"], chosen)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options == chosen
    assert hass.states.get(ALL_LIGHT).attributes["link"] == "absolute"


async def test_without_the_plugin(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, both, freezer, hass_ws_client
) -> None:
    """Brightness needs a plugin, and volume does not."""
    fpp.brightness = second.brightness = None
    entry = await both(link_volume="absolute", link_brightness="absolute")
    await align(hass, freezer)
    assert (fpp.volume, second.volume) == (80, 80)
    assert hass.states.get(ALL_LIGHT) is None
    assert not [call for call in fpp.calls + second.calls if call[0] == "Brightness"]
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "fpp/link", "entity_id": PLAYER})
    result = (await client.receive_json())["result"]
    assert (result["link_brightness"]["count"], result["link_volume"]["count"]) == (
        0,
        2,
    )
    # Also when someone removes it
    store = hass.data[levels.DATA_LEVELS]
    fpp.brightness = second.brightness = 50
    await look(hass)
    assert store.count(entry) == 2
    fpp.brightness = second.brightness = None
    await look(hass)
    assert store.count(entry) == 0
    flows = hass.config_entries.options
    flow = await flows.async_init(entry.entry_id)
    flow = await flows.async_configure(flow["flow_id"], {"next_step_id": "link"})
    assert [str(key) for key in flow["data_schema"].schema] == ["link_volume"]


async def test_some_have_the_plugin(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, both, freezer
) -> None:
    """Those without it are left out."""
    second.brightness = None
    await both(link_brightness="absolute")
    await turn(hass, "number.fpp_brightness", 50)
    await align(hass, freezer)
    assert fpp.brightness == 50
    assert hass.states.get(ALL_LIGHT) is None
    assert not [call for call in second.calls if call[0] == "Brightness"]
