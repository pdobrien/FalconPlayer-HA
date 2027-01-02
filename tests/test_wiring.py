"""What is plugged in where, for the card with the ports."""

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
import pytest

from custom_components.fpp import wiring as wiring_module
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
    assert (own["ports"][1]["name"], own["ports"][1]["label"]) == ("2", "2b")
    assert [(prop["name"], prop["pixels"]) for prop in own["ports"][1]["props"]] == [
        ("Arch", 75),
        (None, 5),
        ("Arch", 1),
    ]
    assert own["ports"][1]["props"][0]["ranges"] == [[1, 150], [1, 75]]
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


@pytest.fixture
async def card(hass: HomeAssistant, fpp: FakeFpp, hass_ws_client, monkeypatch):
    """Send what the card sends about a controller."""
    monkeypatch.setattr(wiring_module, "OUTPUT_DELAY", 0)
    fpp.ports = [
        {"name": f"Port {n}", "enabled": True, "status": True, "ma": 500}
        for n in (2, 3)
    ]
    entry = await add(hass, fpp)
    client = await hass_ws_client(hass)

    async def send(kind: str, **data: Any) -> dict[str, Any]:
        if kind != "stop":
            data = {"entry_id": entry.entry_id} | data
        await client.send_json_auto_id({"type": f"fpp/wiring/{kind}"} | data)
        answer = await client.receive_json()
        await hass.async_block_till_done()
        return answer

    send.entry = entry
    send.store = hass.data[DATA_WIRING]
    return send


async def test_turn_off(hass: HomeAssistant, fpp: FakeFpp, card) -> None:
    """Off is dark for the show, and stays so when FPP forgets it."""

    def off() -> list[list[Any]]:
        return card.store.async_describe(card.entry)["off"]

    assert (await card("turn", port="2", prop=1, on=False))["success"]
    assert fpp.ranges == {"31-90": 0}
    assert off() == [["2", 1]]
    assert card.store.off(card.entry) == ["Wreath"]
    # Only for a whole port, the power goes off as well.
    assert fpp.ports[0]["enabled"]
    await card("turn", port="2", on=False)
    assert fpp.ranges == {"1-30": 0, "31-90": 0}
    assert not fpp.ports[0]["enabled"]
    assert card.store.off(card.entry) == ["Port 2"]

    # FPP restarts and forgets. Letting go then must not turn anything on.
    fpp.ranges = {}
    await card("turn", port="2", prop=0, on=True)
    assert fpp.ranges == {}
    assert fpp.ports[0]["enabled"]
    assert off() == [["2", 1]]
    fpp.running = False
    await card.entry.runtime_data.status.async_refresh()
    fpp.running = True
    await card.entry.runtime_data.status.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert fpp.ranges == {"31-90": 0}

    # The same after Home Assistant restarts, and when the setup changes
    await hass.config_entries.async_unload(card.entry.entry_id)
    fpp.ranges = {}
    fpp.strings = {
        "channelOutputs": [
            {"enabled": 1, "outputs": [port(2, ("New", 1), ("Wreath", 4), ("Star", 2))]}
        ]
    }
    fpp.strings["channelOutputs"][0]["outputs"][0]["virtualStrings"][0][
        "startChannel"
    ] = 100
    await hass.config_entries.async_setup(card.entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert off() == [["2", 1]]
    assert fpp.ranges == {"1-12": 0}
    await card("turn", port="2", on=True)
    assert fpp.ranges == {}
    assert off() == []


async def test_turn_off_errors(hass: HomeAssistant, fpp: FakeFpp, card) -> None:
    answer = await card("turn", port="99", on=False)
    assert "port 99" in answer["error"]["message"]
    assert not (await card("turn", port="2", prop=5, on=False))["success"]
    assert not (await card("turn", port="2", entry_id="x", on=False))["success"]
    fpp.running = False
    assert not (await card("turn", port="2", on=False))["success"]
    # It did not work, so it does not count as off.
    assert card.store.off(card.entry) == []


async def test_light_test(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, card
) -> None:
    """Test a prop, a port, a receiver or everything, one at a time."""
    look = {"pattern": "red", "brightness": 50}

    def shown() -> tuple[bool, Any]:
        found = card.store.async_describe(card.entry)
        return found["testing"], found["test"]

    async def refresh() -> None:
        await card.entry.runtime_data.status.async_refresh()
        await hass.async_block_till_done()

    other = await add(hass, second)
    assert (await card("test", ports=["2"], prop=1, **look))["success"]
    await refresh()
    assert fpp.test[1:] == ["RGB Single Color", "31-90", "#800000"]
    assert shown() == (True, {"ports": ["2"], "prop": 1})
    # Someone wants to see the current now.
    hardware = card.entry.runtime_data.hardware
    await hardware.async_refresh()
    assert hardware.update_interval.total_seconds() == 2

    told = []
    stop = card.store.async_listen(lambda: told.append(shown()))
    await card("test", ports=["45B"], **look)
    assert fpp.test[2] == "150-179"
    assert told[-1] == (True, {"ports": ["45B"], "prop": None})
    stop()
    await card("test", ports=["2", "4"], **look)
    assert fpp.test[2] == "1-30;31-90;111-119"
    # Four channels for each pixel
    await card("test", ports=["3"], **look)
    assert fpp.test[1] == "Custom Chase"

    # Another controller takes over.
    await card("test", entry_id=other.entry_id, ports=[], **look)
    assert fpp.test is None
    assert second.test[2] == "*"
    await other.runtime_data.status.async_refresh()
    await refresh()
    assert shown() == (False, None)
    assert (await card("stop"))["success"]
    assert second.test is None

    # A port that is off gets its power back, but stays off for the show.
    await card("turn", port="2", on=False)
    await hardware.async_refresh()
    await card("test", ports=["2"], **look)
    assert fpp.ports[0]["enabled"]
    assert card.store.off(card.entry) == ["Port 2"]
    # Someone else stops it and starts another one.
    await refresh()
    fpp.test = None
    await refresh()
    assert shown() == (False, None)
    fpp.test = [1000, "RGB Chase", "*", "x"]
    await refresh()
    assert shown() == (True, None)
    assert not (await card("test", ports=["99"], **look))["success"]


async def test_check_mentions_it(hass: HomeAssistant, fpp: FakeFpp, card) -> None:
    """Nobody should wonder during the show why something is dark."""
    fpp.restart_flag = 0
    await card("turn", port="2", prop=1, on=False)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.fpp_check_show_now"}, blocking=True
    )
    check = hass.states.get("sensor.fpp_show_check")
    assert "Turned off on FPP: Wreath" in check.attributes["notes"]


async def test_group(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, hass_ws_client, monkeypatch
) -> None:
    """A group from xLights is tested wherever its props are plugged in."""
    monkeypatch.setattr(wiring_module, "OUTPUT_DELAY", 0)
    fpp.models = [("Window", 1, 30)]
    fpp.version = "10.6"
    # Half of a prop, all of another, and some that only the network knows
    fpp.groups = {"All_arches": [[16, 90], [300, 320]], "Nowhere": [[900, 950]]}
    fpp.groups["Floods"] = [[91, 93], [95, 97]]
    fpp.universes = [{"active": 1, "startChannel": 301, "channelCount": 510}]
    second.strings = {
        "channelOutputs": [
            {"enabled": 1, "outputs": [port(1, ("Arch", 5)), port(2, ("Star", 5))]}
        ]
    }
    second.strings["channelOutputs"][0]["outputs"][1]["virtualStrings"][0][
        "startChannel"
    ] = 80
    first, other = await add(hass, fpp), await add(hass, second)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "fpp/wiring"})
    assert (await client.receive_json())["success"]
    found = {item["name"]: item for item in (await client.receive_json())["event"]}
    assert found["FPP"]["model_groups"] == [
        {"name": "All_arches", "label": "All arches", "members": 2},
        {"name": "Nowhere", "label": "Nowhere", "members": 2},
        {"name": "Floods", "label": "Floods", "members": 2},
    ]
    assert found["Garage"]["model_groups"] == []  # an older version

    async def test(group: str) -> dict[str, Any]:
        await client.send_json_auto_id(
            {
                "type": "fpp/wiring/test_group",
                "group": group,
                "pattern": "red",
                "brightness": 50,
            }
        )
        while (answer := await client.receive_json())["type"] == "event":
            found.update({item["name"]: item for item in answer["event"]})
        return answer

    second.test = [1, "RGB Chase", "1-15", "x"]
    await other.runtime_data.status.async_refresh()
    assert (await test("All_arches"))["success"]
    assert fpp.test[2] == "16-30;31-90;301-320"
    assert second.test[2] == "81-90"
    for entry in (first, other):
        await entry.runtime_data.status.async_refresh()
        assert hass.data[DATA_WIRING].async_describe(entry)["test"] == {
            "ports": [],
            "prop": None,
            "group": "All_arches",
        }
    # Each of these pixels also has a white channel, which FPP does not name.
    assert (await test("Floods"))["success"]
    assert fpp.test[1:3] == ["Custom Chase", "91-98"]
    assert second.test[2] == "91-93;95-95"
    answer = await test("Nowhere")
    assert "Nowhere" in answer["error"]["message"]
    # The one before goes on, as nothing took its place.
    assert fpp.test
    assert not (await test("Gone"))["success"]

    # The other one is off.
    second.off = True
    for _ in range(4):
        await other.runtime_data.status.async_ask()
    assert (await test("All_arches"))["success"]


async def test_no_groups_before(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """FPP 10.5 would answer with all models, so it is not asked."""
    fpp.models = [("Window", 1, 30)]
    fpp.version, fpp.groups = "10.5.1", {"All": [[1, 2]]}
    entry = await add(hass, fpp)
    assert entry.runtime_data.system.data.groups == ()
