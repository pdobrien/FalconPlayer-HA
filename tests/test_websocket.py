"""What the dashboard card asks for."""

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest

from .conftest import add
from .fake_fpp import FakeFpp

PLAYER = "media_player.fpp"


@pytest.fixture
async def ask(hass: HomeAssistant, fpp: FakeFpp, hass_ws_client):
    """Send a message about the controller."""
    entry = await add(hass, fpp)
    client = await hass_ws_client(hass)

    async def send(kind: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": f"fpp/{kind}", "entity_id": PLAYER} | data
        )
        return await client.receive_json()

    send.entry = entry
    return send


async def test_commands(ask) -> None:
    names = [item["name"] for item in (await ask("commands"))["result"]]
    assert names == sorted(names, key=str.casefold)
    assert "All Lights Off" in names
    # Its arguments are lists of other commands.
    assert "If" not in names


async def test_fields(ask, fpp: FakeFpp) -> None:
    async def fields(command: str, **data: Any) -> dict[str, dict[str, Any]]:
        result = await ask("command_fields", command=command, **data)
        return {field["name"]: field for field in result["result"]}

    assert await fields("All Lights Off") == {}

    port = await fields("Set Port Status")
    assert port["Port"]["type"] == "select"
    assert port["Port"]["options"][1] == ["Port 1", "Port 1"]
    assert "default" not in port["Port"]
    assert port["on"] == {
        "name": "on",
        "label": "on",
        "type": "bool",
        "default": False,
        "blank": False,
    }

    # Values that differ from what they are called, and may be left out
    volume = await fields("Volume Adjust")
    assert volume["volume"]["type"] == "number"
    assert volume["volume"]["min"] == -100
    assert volume["target"]["options"] == [["slot:1", "Media Stream Slot 1"]]
    assert volume["target"]["blank"] is True

    # An empty list is an answer, and different from no list
    assert (await fields("Run Script"))["script"]["options"] == []
    # Plugins have their lists outside of the API.
    page = await fields("Remote Falcon - Set Active Viewer Page")
    assert page["pageName"]["options"] == [
        ["Halloween", "Halloween"],
        ["Christmas", "Christmas"],
    ]
    variable = await fields("Set Variable")
    assert variable["type"]["children"]["Random"] == ["min", "max"]
    # Only the controller itself is asked.
    elsewhere = await fields("Elsewhere")
    assert elsewhere["page"]["type"] == "text"

    effect = await fields("Overlay Model Effect")
    assert effect["Models"]["type"] == "multiple"
    assert effect["AutoEnable"]["default"] == "Enabled"
    assert effect["Effect"]["type"] == "choice"
    more = await fields("Overlay Model Effect", choice="Color Fade")
    assert list(more) == ["Color", "fadeIn", "Direction"]
    assert more["Color"]["default"] == "#FF0000"
    assert more["fadeIn"]["default"] == 0
    assert more["Direction"]["default"] == "Up"


async def test_errors(
    hass: HomeAssistant, ask, fpp: FakeFpp, hass_ws_client, hass_read_only_access_token
) -> None:
    async def error(*args: str, **data: Any) -> str:
        return (await ask(*args, **data))["error"]["code"]

    assert await error("command_fields", command="Dance") == "not_found"
    assert await error("commands", entity_id="media_player.tv") == "not_found"
    for choice in ("../../system/reboot", "Dance"):
        assert (
            await error("command_fields", command="Overlay Model Effect", choice=choice)
            == "home_assistant_error"
        )
    assert not any("reboot" in path for _, path in fpp.requests)
    # A command without such a choice
    assert (
        await error("command_fields", command="Run Script", choice="x")
        == "home_assistant_error"
    )

    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": "fpp/commands", "entity_id": PLAYER})
    assert (await client.receive_json())["error"]["code"] == "unauthorized"

    await hass.config_entries.async_unload(ask.entry.entry_id)
    assert await error("commands") == "not_found"


async def test_port_attributes(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """The card pairs the switch and the current of a port by its name."""
    fpp.ports = [{"name": "Port 2", "enabled": True, "status": True, "ma": 500}]
    entry = await add(hass, fpp)
    registry = er.async_get(hass)
    ports = [
        hass.states.get(item.entity_id).attributes["port"]
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
        if item.translation_key in ("port", "port_current")
    ]
    assert ports == ["Port 2", "Port 2"]


async def test_ports(ask) -> None:
    """A map of what is plugged in where, also without a measured current."""
    ports = (await ask("ports"))["result"]
    assert ports[0] == {"name": "2", "props": ["Window", "Wreath"], "pixels": 30}
    assert [port["name"] for port in ports] == ["2", "3", "4", "45A", "45B"]
