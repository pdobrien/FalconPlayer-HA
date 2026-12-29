"""Home Assistant starts while the controllers have no power."""

from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.fpp.const import DOMAIN

from .conftest import add
from .evening import CARD, Day, at, day
from .fake_fpp import FakeFpp
from .harness import async_fire_time_changed

__all__ = ["day"]  # a fixture


def urls(hass: HomeAssistant) -> list[str]:
    return [url for url in hass.data[DATA_EXTRA_MODULE_URL].urls if DOMAIN in url]


async def test_card(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """Without its script, a dashboard only shows a configuration error."""
    fpp.off = True
    entry = await add(hass, fpp)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert len(urls(hass)) == 1
    await hass.config_entries.async_remove(entry.entry_id)
    assert urls(hass) == []


async def test_next_show(day: Day, hass_ws_client) -> None:
    """The card still knows it, and can skip it or start it early."""
    hass = day.hass
    await day.begin("14:00", power=True)
    entry = day.entry
    before = hass.states.get("sensor.fpp_show_check")
    day.fpp.switch(False)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert hass.states.get("sensor.fpp_show_check").state == "unavailable"
    client = await hass_ws_client(hass)

    async def ask(kind: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": f"fpp/{kind}", "entity_id": "media_player.fpp", **data}
        )
        return await client.receive_json()

    result = (await ask("show_check"))["result"]
    assert result["state"] == "unknown"
    assert result["attributes"].items() <= before.attributes.items()
    assert result["attributes"]["next_show"] == "Christmas"

    assert (await ask("skip", skip=True, automations=CARD))["success"]
    attributes = (await ask("show_check"))["result"]["attributes"]
    assert attributes["skipped"][0]["name"] == "Christmas"
    assert (await ask("skip", skip=False))["success"]
    assert (await ask("times", start=at("16:30"), do=True, automations=CARD))["success"]
    attributes = (await ask("show_check"))["result"]["attributes"]
    assert attributes["times"][0]["usual_start"] == before.attributes["next_start"]


async def test_there_soon_after_power(
    hass: HomeAssistant, fpp: FakeFpp, freezer: FrozenDateTimeFactory
) -> None:
    """Home Assistant itself would wait up to ten minutes by then."""

    async def wait(seconds: int) -> None:
        for _ in range(seconds // 5):
            freezer.tick(5)
            async_fire_time_changed(hass)
            await hass.async_block_till_done(wait_background_tasks=True)

    hass.states.async_set("switch.outlet", "off")
    fpp.off = True
    entry = await add(hass, fpp, options={"power_switch": "switch.outlet"})
    await wait(1800)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    asked = len(fpp.requests)
    # Without power, there is nobody to ask, apart from Home Assistant's own tries.
    await wait(120)
    assert len(fpp.requests) - asked < 5

    hass.states.async_set("switch.outlet", "on")
    await wait(60)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    fpp.off = False
    await wait(20)
    assert entry.state is ConfigEntryState.LOADED

    # Once it is disabled, nobody looks any more.
    fpp.off = True
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.config_entries.async_set_disabled_by(
        entry.entry_id, ConfigEntryDisabler.USER
    )
    fpp.off = False
    fpp.requests.clear()
    await wait(60)
    assert fpp.requests == []


async def test_when_outlet_went_on(
    hass: HomeAssistant, fpp: FakeFpp, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    """Only a controller that just got power may need a moment.

    After a restart, the state of its outlet is just as new as after that.
    """
    outlet = "switch.outlet"
    entry = await add(hass, fpp, options={"power_switch": outlet})
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "fpp/power"})
    assert (await client.receive_json())["success"]
    on_since = []

    async def told() -> None:
        event = (await client.receive_json(timeout=5))["event"]
        on_since.extend(one["on_since"] for one in event.values())

    async def switch(*states: str) -> None:
        for state in states:
            freezer.tick(5)
            hass.states.async_set(outlet, state)
            await hass.async_block_till_done()

    await told()
    # Home Assistant gets to know the outlet, and loses it for a moment.
    await switch("unavailable", "on", "unavailable", "on")
    await switch("off", "unavailable", "on")
    went_on = hass.states.get(outlet).last_changed.isoformat()
    await told()
    # That it is gone for a moment does not make the controller start again.
    await switch("unavailable", "on", "off")
    await told()
    assert on_since == [None, went_on, None]

    # Another outlet, which has been on for who knows how long
    hass.states.async_set("switch.other", "on")
    hass.config_entries.async_update_entry(
        entry, options={"power_switch": "switch.other"}
    )
    await switch("on")
    hass.states.async_set("switch.other", "off")
    hass.states.async_set("switch.other", "on")
    await hass.async_block_till_done()
    on_since.clear()
    await told()
    await told()
    assert on_since == [None, hass.states.get("switch.other").last_changed.isoformat()]
