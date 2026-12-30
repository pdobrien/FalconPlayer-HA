"""Shutting down controllers before their outlet goes off."""

import asyncio
from typing import Any

from homeassistant.core import HomeAssistant
import pytest

from custom_components.fpp import shutdown
from custom_components.fpp.shutdown import DATA_SHUTDOWNS

from .conftest import add
from .fake_fpp import FakeFpp

OUTLET = "input_boolean.outlet"


@pytest.fixture
async def ask(hass: HomeAssistant, hass_ws_client, monkeypatch: pytest.MonkeyPatch):
    """Ask what the card asks, on a clock that runs fast."""

    async def pause(seconds: float) -> None:
        await asyncio.sleep(0)

    monkeypatch.setattr(shutdown, "_pause", pause)
    hass.states.async_set(OUTLET, "on")
    turned_off: list[Any] = []

    async def turn_off(call: Any) -> None:
        turned_off.append(call)
        hass.states.async_set(call.data["entity_id"], "off")

    hass.services.async_register("homeassistant", "turn_off", turn_off)
    clients: list[Any] = []

    async def send(**data: Any) -> dict[str, Any]:
        if not clients:  # not before the integration is there
            clients.append(await hass_ws_client(hass))
        client = clients[0]
        await client.send_json_auto_id(
            {"type": "fpp/power/shut_down", "outlet": OUTLET, **data}
        )
        answer = await client.receive_json()
        await hass.async_block_till_done(wait_background_tasks=True)
        return answer

    send.turned_off = turned_off
    return send


async def test_player_and_remote(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, ask
) -> None:
    """The show stops first, and the outlet goes off when both are gone."""
    options = {"power_switch": OUTLET, "use_mqtt": False}
    await add(hass, fpp, options=options)
    await add(hass, second, options=options)
    fpp.obeys = second.obeys = True
    fpp.play("Halloween")
    await hass.config_entries.async_entries("fpp")[
        0
    ].runtime_data.status.async_refresh()

    assert (await ask())["success"]
    assert fpp.calls == [("Stop Now", []), ("system/shutdown", [])]
    assert second.calls == [("system/shutdown", [])]
    assert fpp.state == "idle"
    assert hass.states.get(OUTLET).state == "off"
    assert hass.data[DATA_SHUTDOWNS].get(OUTLET) is None


async def test_gone_before_it_answers(hass: HomeAssistant, fpp: FakeFpp, ask) -> None:
    """FPP may be so quick that it closes the connection. It did shut down."""
    await add(hass, fpp, options={"power_switch": OUTLET})
    fpp.obeys = True
    fpp.cuts_off = 1
    assert (await ask())["success"]
    assert hass.states.get(OUTLET).state == "off"
    assert hass.data[DATA_SHUTDOWNS].get(OUTLET) is None


async def test_closed_connection(hass: HomeAssistant, fpp: FakeFpp, ask) -> None:
    """An old connection was closed, so it never heard the first request."""
    await add(hass, fpp, options={"power_switch": OUTLET})
    fpp.cuts_off = 1
    assert (await ask())["success"]
    assert fpp.calls.count(("system/shutdown", [])) == 2
    # It still answers, so it keeps its power.
    assert ask.turned_off == []
    assert "still answers" in hass.data[DATA_SHUTDOWNS].get(OUTLET).error


async def test_still_there(hass: HomeAssistant, fpp: FakeFpp, ask) -> None:
    """The power stays on when a controller does not shut down."""
    await add(hass, fpp, options={"power_switch": OUTLET})
    shutdowns = hass.data[DATA_SHUTDOWNS]
    assert (await ask())["success"]
    assert ("system/shutdown", []) in fpp.calls
    assert ask.turned_off == []
    assert shutdowns.get(OUTLET).stage is None
    assert shutdowns.get(OUTLET).error == (
        "FPP still answers after three minutes, so the outlet stays on"
    )
    assert (await ask(dismiss=True))["success"]
    assert shutdowns.get(OUTLET) is None

    # Someone turns it off anyway, and that is the end of it.
    await ask()
    assert shutdowns.get(OUTLET).error
    hass.states.async_set(OUTLET, "off")
    assert shutdowns.get(OUTLET) is None


async def test_who_may(hass: HomeAssistant, fpp: FakeFpp, ask, hass_admin_user) -> None:
    entry = await add(hass, fpp)
    assert (await ask())["error"]["code"] == "not_found"
    hass.config_entries.async_update_entry(entry, options={"power_switch": OUTLET})
    hass_admin_user.groups = []
    hass_admin_user.mock_policy({"entities": {"entity_ids": {OUTLET: True}}})
    assert (await ask())["error"]["code"] == "unauthorized"
    assert fpp.calls == []
