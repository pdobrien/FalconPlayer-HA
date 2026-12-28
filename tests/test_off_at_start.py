"""Home Assistant starts while the controllers have no power."""

from typing import Any

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.fpp.const import DOMAIN

from .conftest import add
from .fake_fpp import FakeFpp
from .test_early import CARD, Day, at, day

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
    assert (await ask("early", start=at("16:30"), do=True, automations=CARD))["success"]
    attributes = (await ask("show_check"))["result"]["attributes"]
    assert attributes["usual_start"] == before.attributes["next_start"]
