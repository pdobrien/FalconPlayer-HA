"""What is plugged in where, for the card with the ports."""

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
import pytest

from custom_components.fpp.api import parse_wiring
from custom_components.fpp.wiring import DATA_WIRING, WiringStore

from .conftest import add
from .fake_fpp import FakeFpp, _string


def port(number: int, *props: tuple[str, int], **more: Any) -> dict[str, Any]:
    strings = [_string(name, 0, pixels) for name, pixels in props]
    return {"portNumber": number - 1, "virtualStrings": strings, **more}


def short(groups: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    return [
        (group["receiver"], group["first"], [item["name"] for item in group["ports"]])
        for group in groups
    ]


BOARD = {
    "outputs": [{"pin": "P1"}, {"pin": "P2", "label": "2b"}],
    "groups": [
        {"start": 1, "count": 16},
        {"start": 17, "count": 4, "type": "differential", "label": "Jack 1"},
        {"start": 21, "count": 4, "type": "differential"},
        {"start": 25, "count": 8, "type": "expansion", "label": "Expansion"},
    ],
}


def test_groups() -> None:
    """The board's own ports, and each receiver by itself."""
    output = {
        "outputs": [
            port(1, ("Window", 10), ("Wreath", 20)),
            port(2, ("Arch", 50), ("Arch", 25), ("", 5), ("Arch", 1)),
            port(3, ("Nothing", 0)),
            port(17, ("Tree 1", 100), differentialType=11),
            port(
                18,
                ("Tree 2", 100),
                differentialType=11,
                virtualStringsB=[_string("Tree 6", 0, 90)],
            ),
            port(21, ("Fence", 7), differentialType=0),
            port(25, ("Roof", 8), expansionType=0),
        ]
    }
    groups = parse_wiring(output, BOARD)
    assert short(groups) == [
        (None, None, ["1", "2"]),
        (None, None, ["25"]),
        ("A", 17, ["17A", "18A"]),
        ("B", 17, ["18B"]),
        ("", 21, ["21"]),
    ]
    own, expansion, first, _, plain = groups
    assert own["title"] is None
    assert expansion["title"] == "Expansion"
    assert (first["title"], first["last"], first["kind"]) == ("Jack 1", 20, "Falcon v5")
    assert (plain["title"], plain["kind"]) == (None, None)
    # Neighbors with the same name are one prop. Another string is not.
    assert own["ports"][1] == {
        "name": "2",
        "label": "2b",
        "props": [
            {"name": "Arch", "pixels": 75},
            {"name": None, "pixels": 5},
            {"name": "Arch", "pixels": 1},
        ],
    }
    # The same expansion board, set up for receivers
    output["outputs"][-1] = port(25, expansionType=1)
    output["outputs"].append(port(30, ("Roof", 8)))
    assert short(parse_wiring(output, BOARD))[-1] == ("", 29, ["30"])


def test_unknown_board() -> None:
    """Without a description, smart receivers can still be recognized."""
    output = {
        "outputs": [
            port(5, ("Arch", 5)),
            port(45, ("Tree 1", 5), virtualStringsB=[_string("Tree 5", 0, 5)]),
            port(46, ("Tree 2", 5)),
            port(49, ("Fence", 5), differentialType=1),
        ]
    }
    groups = parse_wiring(output, {})
    assert short(groups) == [
        (None, None, ["5"]),
        ("A", 45, ["45A", "46A"]),
        ("B", 45, ["45B"]),
        ("A", 49, ["49A"]),
    ]
    assert [group["kind"] for group in groups[1::2]] == [None, "Smart v1"]
    assert parse_wiring({"outputs": [None, {"portNumber": "x"}]}, {"groups": [1]}) == []


@pytest.mark.parametrize(
    ("version", "label"), [("2.x", "two"), ("1.x", "one"), ("3.x", "two")]
)
async def test_board_version(
    hass: HomeAssistant, fpp: FakeFpp, version: str, label: str
) -> None:
    """FPP has a description for each version of a board."""
    fpp.strings = {
        "channelOutputs": [
            {
                "enabled": 1,
                "subType": "K8",
                "pinoutVersion": version,
                "outputs": [port(1, ("Arch", 5))],
            }
        ]
    }
    fpp.capes = {
        name: {"groups": [{"start": 1, "count": 8, "label": text}]}
        for name, text in (("K8", "one"), ("K8-v2", "two"))
    }
    entry = await add(hass, fpp)
    wiring = entry.runtime_data.system.data.wiring
    assert wiring.board == "K8"
    assert wiring.groups[0]["title"] == label


async def test_subscription(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, hass_ws_client, hass_storage
) -> None:
    """All controllers are there, also the ones that are off."""
    second.strings = {"channelOutputs": []}
    entry = await add(hass, fpp)
    other = await add(hass, second)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "fpp/wiring"})
    assert (await client.receive_json())["success"]

    async def receive() -> dict[str, Any]:
        message = await client.receive_json()
        return {item["name"]: item for item in message["event"]}

    found = await receive()
    assert found["FPP"]["online"]
    assert found["FPP"]["device_id"]
    assert short(found["FPP"]["groups"]) == [
        (None, None, ["2", "3", "4"]),
        ("A", 45, ["45A"]),
        ("B", 45, ["45B"]),
    ]
    assert found["Garage"]["groups"] == []

    # Someone plugs something in.
    second.strings = {
        "channelOutputs": [{"enabled": 1, "outputs": [port(1, ("Arch", 5))]}]
    }
    await other.runtime_data.system.async_refresh()
    assert short((await receive())["Garage"]["groups"]) == [(None, None, ["1"])]

    assert await hass.config_entries.async_unload(entry.entry_id)
    found = await receive()
    assert not found["FPP"]["online"]
    assert len(found["FPP"]["groups"]) == 3

    # After a restart, it is still known.
    store = WiringStore(hass)
    hass_storage["fpp.wiring"] = {
        "version": 1,
        "key": "fpp.wiring",
        "data": {entry.entry_id: {"board": "K8", "groups": []}, "gone": {}},
    }
    await store.async_load()
    assert store.async_describe(entry)["board"] == "K8"
    assert store.async_describe(other)["groups"] is None

    await hass.config_entries.async_remove(other.entry_id)
    await hass.async_block_till_done()
    assert hass.data[DATA_WIRING].async_describe(other)["groups"] is None
    assert entry.state is ConfigEntryState.NOT_LOADED
