"""The options of a controller on the dashboard card."""

from collections.abc import Awaitable, Callable
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest

from custom_components.fpp.entity import device_id

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import MockConfigEntry
from .test_plugins import _addresses, details, request  # noqa: F401

USUAL = {
    "scan_interval": 10,
    "use_mqtt": True,
    "mqtt_topic": "",
    "model_lights": False,
}
SECRET = "s" * 32

type Ask = Callable[..., Awaitable[dict[str, Any]]]


@pytest.fixture
async def ask(hass: HomeAssistant, hass_ws_client) -> Ask:
    client: Any = None

    async def ask_(
        kind: str, entry: MockConfigEntry | None, **data: Any
    ) -> dict[str, Any]:
        nonlocal client
        # Only now: before 2026.12, nothing can be added to a server that runs.
        client = client or await hass_ws_client(hass)
        device = entry and device_id(hass, entry)
        await client.send_json_auto_id(
            {"type": f"fpp/{kind}", "device_id": device or "x", **data}
        )
        answer = await client.receive_json()
        await hass.async_block_till_done(wait_background_tasks=True)
        return answer

    return ask_


async def test_settings(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, ask: Ask
) -> None:
    entry = await add(hass, fpp, options={"check_minutes": 20})
    remote = await add(hass, second)
    result = (await ask("settings", entry))["result"]
    assert result == USUAL | {"song_names": "remote_falcon", "account": False}
    # A remote has no songs of its own.
    assert (await ask("settings", remote))["result"] == USUAL

    setups = entry.runtime_data
    answer = await ask("settings", entry, options={"song_names": "file"})
    assert answer["result"]["song_names"] == "file"
    assert entry.runtime_data is setups
    assert (await ask("settings", entry, options=USUAL))["success"]

    new = {
        "scan_interval": 5,
        "use_mqtt": True,
        "mqtt_topic": "/falcon/player/FPP/ ",
        "model_lights": True,
    }
    assert hass.states.async_all("light") == []
    result = (await ask("settings", entry, options=new))["result"]
    assert result["mqtt_topic"] == "falcon/player/FPP"
    assert entry.runtime_data is not setups
    assert entry.runtime_data.status.update_interval.total_seconds() == 5
    assert hass.states.async_all("light")
    assert entry.options["check_minutes"] == 20
    await ask("settings", entry, options=new | {"mqtt_topic": ""})
    assert "mqtt_topic" not in entry.options

    for wrong in ({"scan_interval": 1}, {"mqtt_topic": "a/#"}, {"song_names": "x"}):
        answer = await ask("settings", entry, options=wrong)
        assert answer["error"]["code"] == "invalid_format"

    # Also while a controller is off
    second.off = True
    await hass.config_entries.async_reload(remote.entry_id)
    answer = await ask("settings", remote, options={"scan_interval": 20})
    assert answer["result"]["scan_interval"] == 20
    assert (await ask("settings", None))["error"]["code"] == "not_found"


async def test_account(hass: HomeAssistant, fpp: FakeFpp, ask: Ask) -> None:
    """A token that does not work is not kept, and none is ever sent back."""
    entry = await add(hass, fpp)
    fpp.show_status = 401
    answer = await ask("remote_falcon", entry, token="t", secret=SECRET)
    assert answer["error"]["code"] == "remote_falcon_auth"
    answer = await ask("remote_falcon", entry, token="t", secret=" ")
    assert answer["error"]["code"] == "remote_falcon_both"
    assert entry.options == {}

    fpp.show_status = 200
    fpp.show_details = details(request("Snow", 1))
    answer = await ask("remote_falcon", entry, token=" t ", secret=SECRET)
    assert answer["result"]["account"] is True
    assert SECRET not in str(answer)
    assert entry.options == {
        "remote_falcon_token": "t",
        "remote_falcon_secret": SECRET,
    }
    assert entry.runtime_data.show.data.requests

    assert (await ask("remote_falcon", entry, token="", secret=""))["success"]
    assert entry.options == {}
    assert entry.runtime_data.show is None


async def test_connection(hass: HomeAssistant, fpp: FakeFpp, ask: Ask) -> None:
    """FPP and Home Assistant each have their own way to Remote Falcon."""
    entry = await add(hass, fpp)
    answer = await ask("remote_falcon/test", entry)
    assert answer["result"] == {
        "fpp": {"ok": True, "error": None, "took": 120},
        "token": None,
    }
    fpp.health = {"ok": False, "error": "unreachable", "latencyMs": 5000}
    fpp.show_details = details(request("Snow", 1))
    await ask("remote_falcon", entry, token="t", secret=SECRET)
    answer = await ask("remote_falcon/test", entry)
    assert answer["result"] == {
        "fpp": {"ok": False, "error": "unreachable", "took": 5000},
        "token": {"ok": True, "error": None},
    }
    fpp.show_status = 401
    answer = await ask("remote_falcon/test", entry)
    assert answer["result"]["token"] == {
        "ok": False,
        "error": "The API token is not accepted any more",
    }
    fpp.off = True
    answer = await ask("remote_falcon/test", entry)
    assert answer["result"]["fpp"] == {"ok": False, "error": "fpp", "took": None}
    await hass.config_entries.async_unload(entry.entry_id)
    assert not (await ask("remote_falcon/test", entry))["success"]


async def test_only_administrators(
    hass: HomeAssistant, fpp: FakeFpp, ask: Ask, hass_admin_user
) -> None:
    entry = await add(hass, fpp)
    hass_admin_user.groups = []
    hass_admin_user.mock_policy({"entities": True})
    for kind, data in (
        ("settings", {}),
        ("remote_falcon", {"token": "", "secret": ""}),
        ("remote_falcon/test", {}),
    ):
        assert (await ask(kind, entry, **data))["error"]["code"] == "unauthorized"


async def test_every_card_hears_about_new_settings(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    hass_ws_client,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Two cards can be open at once, on two devices for example."""
    entry = await add(hass, fpp)
    remote = await add(hass, second)
    device, other = device_id(hass, entry), device_id(hass, remote)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "fpp/power"})
    assert (await client.receive_json())["success"]
    before = (await client.receive_json())["event"]

    freezer.tick(1)
    hass.config_entries.async_update_entry(entry, options={"check_minutes": 20})
    after = (await client.receive_json(timeout=5))["event"]
    assert after[device]["changed"] != before[device]["changed"]
    assert after[other]["changed"] == before[other]["changed"]
