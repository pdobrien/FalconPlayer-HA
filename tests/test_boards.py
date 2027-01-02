"""Controllers of other makers, read through the player."""

from copy import deepcopy
from datetime import timedelta
from functools import partial
import json
from typing import Any
from unittest.mock import AsyncMock

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest

from custom_components.fpp import boards as module, power
from custom_components.fpp.boards import (
    FALCON_V3,
    FALCON_V4,
    Reading,
    parse_answer,
    parse_falcon_ports,
    parse_genius_ports,
    shape_of,
)
from custom_components.fpp.check import controller_problems
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.setups import DATA_SETUPS, SetupStore

from .conftest import add
from .fake_boards import (
    FUSE_BLOWN,
    Baldrick,
    Board,
    Falcon,
    FalconV3,
    Genius,
    ask_board,
)
from .fake_fpp import FakeFpp
from .harness import MockConfigEntry, async_fire_time_changed


class Card:
    """What a dashboard card does."""

    def __init__(self, client: Any) -> None:
        self.client = client
        self.device = ""
        self.last: dict[str, Any] = {}

    async def ask(self, kind: str, **data: Any) -> dict[str, Any]:
        await self.client.send_json_auto_id({"type": f"fpp/{kind}", **data})
        while (answer := await self.client.receive_json(timeout=5))["type"] == "event":
            self.last = answer["event"][self.device]
        return answer

    async def see(self) -> None:
        """Take what came in by itself."""
        event = await self.client.receive_json(timeout=5)
        self.last = event["event"][self.device]

    async def add(self, address: str) -> dict[str, Any]:
        return await self.ask("board", device_id=self.device, address=address)

    async def take_out(self, key: str) -> dict[str, Any]:
        return await self.ask("board", device_id=self.device, board=key)


@pytest.fixture
async def card(hass: HomeAssistant, hass_ws_client) -> Card:
    return Card(partial(hass_ws_client, hass))


async def open_card(card: Card) -> None:
    # Older versions of Home Assistant only take a client after the setup.
    card.client = await card.client()
    await card.client.send_json_auto_id({"type": "fpp/power"})
    assert (await card.client.receive_json())["success"]
    ((card.device, card.last),) = (await card.client.receive_json())["event"].items()


async def look(
    entry: MockConfigEntry, times: int = 1, card: Card | None = None
) -> None:
    for _ in range(times):
        await entry.runtime_data.boards.async_refresh()
    hass = entry.runtime_data.boards.hass
    await hass.async_block_till_done(wait_background_tasks=True)
    if card:
        await card.see()


async def look_again(entry: MockConfigEntry, freezer) -> None:
    """Look when it is time to read what is plugged in where, and use that."""
    freezer.tick(timedelta(minutes=16))
    await look(entry)
    await look(entry)


def devices(hass: HomeAssistant, name: str) -> list[str]:
    """Return the devices with a name."""
    return [
        device.id
        for entry in hass.config_entries.async_entries()
        for device in dr.async_entries_for_config_entry(
            dr.async_get(hass), entry.entry_id
        )
        if device.name == name
    ]


def states(hass: HomeAssistant, name: str) -> dict[str, str]:
    """Return what the entities of a board say, without its name."""
    (device,) = devices(hass, name)
    return {
        entity.unique_id.split("_board_")[1].split("_", 1)[1]: hass.states.get(
            entity.entity_id
        ).state
        for entity in er.async_entries_for_device(er.async_get(hass), device)
    }


async def test_falcon_v5(
    hass: HomeAssistant, fpp: FakeFpp, card: Card, freezer
) -> None:
    board = Falcon("Garage", "10.0.0.7", kind="F16v5")
    fpp.boards = {
        "10.0.0.7": board,
        "10.0.0.9": Falcon("Old", "10.0.0.9", kind="F16v4"),
    }
    entry = await add(hass, fpp)
    await open_card(card)
    assert [item["name"] for item in card.last["found"]] == ["Garage", "Old"]
    assert card.last["others"] == []
    before = controller_problems(hass, [entry])[:2]

    assert (await card.add("10.0.0.7"))["success"]
    await hass.async_block_till_done()
    assert not (await card.add("10.0.0.7"))["success"]
    assert not (await card.add("10.0.0.8"))["success"]
    (about,) = card.last["others"]
    assert [item["name"] for item in card.last["found"]] == ["Old"]
    assert (about["maker"], about["model"]) == ("Falcon", "Falcon F16v5")
    now = about["now"]
    assert (now["temperatures"], now["voltages"]) == ([31.2, 29.8], [12.1, 12.0])
    assert (now["there"], now["testing"], now["too_hot"]) == (True, False, False)
    assert now["milliamps"] == 16 * 150
    assert "nobody-should-see" not in json.dumps(card.last)

    values = states(hass, "Garage")
    assert values["connection"] == "on"
    assert values["temperature_1"] == "31.2"
    assert values["processor_temperature"] == "45.5"
    assert values["voltage_2"] == "12.0"
    assert values["total_current"] == "2.4"
    assert values["port_16_current"] == "0.15"
    assert values["blown"] == values["hot"] == values["testing"] == "off"
    assert controller_problems(hass, [entry])[:2] == before

    # A second look does not move when it was turned on.
    freezer.tick(20)
    board.uptime += 21
    await look(entry)
    assert states(hass, "Garage")["started"] == values["started"]
    # But starting anew does.
    board.uptime = 5
    await look(entry)
    assert states(hass, "Garage")["started"] != values["started"]

    # A receiver, which then stops, and a second one that never answered
    board.plug_in(9, "A")
    board.plug_in(9, "B", there=False)
    await look(entry)
    values = states(hass, "Garage")
    assert (values["receiver_9_12_a"], values["receiver_9_12_b"]) == ("on", "off")
    assert values["port_12a_current"] == "0.08"
    assert values["port_12b_current"] == "unknown"
    problems, notes, _ = controller_problems(hass, [entry])
    assert problems == before[0]
    assert notes == [*before[1], "Receiver 9-12 B of Garage does not answer"]
    board.plug_in(9, "A", there=False)
    await look(entry)
    assert controller_problems(hass, [entry])[0] == [
        *before[0],
        "Receiver 9-12 A of Garage does not answer any more",
    ]
    # Also after someone changes an option
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(controller_problems(hass, [entry])[0]) == len(before[0]) + 1
    # Not a problem any more once it is not set up
    board.unplug(9, "A")
    board.unplug(9, "B")
    await look(entry)
    assert controller_problems(hass, [entry])[:2] == before

    board.ports[2]["f"] = FUSE_BLOWN
    board.t1, board.testing = 51, True
    await look(entry)
    assert controller_problems(hass, [entry])[0] == [
        *before[0],
        "Garage is in its test mode",
        "Garage is too hot, so it dims its lights",
        "Fuse blown on Garage: Port 3",
    ]
    for port in board.ports:
        port["f"] = FUSE_BLOWN
    await look(entry)
    assert "12 fuses blown on Garage" in controller_problems(hass, [entry])[0]
    values = states(hass, "Garage")
    assert values["blown"] == values["hot"] == values["testing"] == "on"

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    (told,) = diagnostics["boards"]
    assert told["way"] == "fpp" and told["answer"]["P"]["T1"] == "int"
    text = json.dumps(diagnostics["boards"]) + json.dumps(diagnostics["entry"])
    for secret in ("10.0.0.7", "Garage", "nobody-should-see"):
        assert secret not in text

    # Only questions, never anything that changes something
    assert not board.commands


async def test_strings_of_falcon_v4(
    hass: HomeAssistant, fpp: FakeFpp, card: Card, freezer
) -> None:
    """It measures no current, but knows what is plugged in where."""
    board = Falcon("Old", "10.0.0.9", kind="F16v4")
    board.wire(1, "Mega tree", 200)
    board.wire(1, "Star", 50)
    board.wire(1, "Star", 25)
    board.wire(2, "", 40)
    board.wire(9, "Arch", 100, "A")
    board.wire(10, "Candy canes", 80, "A")
    board.wire(9, "Arch 2", 100, "C")
    fpp.boards = {"10.0.0.9": board}
    entry = await add(hass, fpp)
    await open_card(card)
    assert (await card.add("10.0.0.9"))["success"]
    await look(entry)
    await look(entry)
    assert board.asked.count(("SP", 5)) == 1  # The last page, and only once
    reading = next(iter(entry.runtime_data.boards.data.values()))
    assert [(port.name, port.props, port.pixels) for port in reading.ports] == [
        ("1", ("Mega tree", "Star"), 275),
        ("2", (), 40),
        ("9A", ("Arch",), 100),
        ("9C", ("Arch 2",), 100),
        ("10A", ("Candy canes",), 80),
    ]
    # Nobody knows whether a receiver is there, so nothing says that it is not.
    assert reading.receivers == {} and reading.milliamps is None
    assert "eceiver" not in str(controller_problems(hass, [entry])[:2])
    assert not [key for key in states(hass, "Old") if "port" in key]
    await card.ask("board", device_id=card.device, address="0")  # Take what came in
    (old,) = card.last["others"]
    assert [(item["key"], item["props"]) for item in old["receivers"]] == [
        ("9-12 A", ["Arch", "Candy canes"]),
        ("9-12 C", ["Arch 2"]),
    ]
    assert [group["receiver"] for group in old["groups"]] == [None, "A", "C"]
    assert old["groups"][0]["ports"] == [
        {
            "name": "1",
            "label": None,
            "props": [
                {"name": "Mega tree", "pixels": 200},
                {"name": "Star", "pixels": 75},
            ],
            # At a brightness of 40%
            "light": 110.0,
        },
        {
            "name": "2",
            "label": None,
            "props": [{"name": None, "pixels": 40}],
            "light": 16.0,
        },
    ]
    assert (old["groups"][1]["first"], old["groups"][1]["last"]) == (9, 12)

    # Not during a show, and otherwise now and then
    board.wire(3, "Snowman", 60)
    fpp.play("Show")
    await entry.runtime_data.status.async_refresh()
    await look_again(entry, freezer)
    assert board.asked.count(("SP", 5)) == 1
    fpp.idle()
    await entry.runtime_data.status.async_refresh()
    await look_again(entry, freezer)
    assert board.asked.count(("SP", 5)) == 2
    reading = next(iter(entry.runtime_data.boards.data.values()))
    assert "Snowman" in {prop for port in reading.ports for prop in port.props}

    # Some firmware may not know the question. What was known stays.
    board.tells_strings = False
    await look_again(entry, freezer)
    assert next(iter(entry.runtime_data.boards.data.values())).ports == reading.ports
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(diagnostics["boards"]) + json.dumps(diagnostics["entry"])
    for secret in ("Mega tree", "Snowman", "10.0.0.9", "nobody-should-see"):
        assert secret not in text
    assert not board.commands

    # What is plugged in where is known without the board.
    store = hass.data[DATA_SETUPS]
    ((key, _),) = entry.runtime_data.boards.data.items()
    board.on = False
    await look(entry, 3)
    assert len(store.async_groups(entry, key)) == 3
    again = SetupStore(hass)
    freezer.tick(timedelta(seconds=11))  # It is written after a while.
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await again.async_load()
    assert again.async_groups(entry, key) == store.async_groups(entry, key)


async def test_strings_of_falcon_v5(
    hass: HomeAssistant, fpp: FakeFpp, card: Card, freezer
) -> None:
    """What it measures and how it is set up come together."""
    board = Falcon("Garage", "10.0.0.7", kind="F48v5")
    board.wire(1, "Mega tree", 200)
    board.wire(17, "Arch", 100, "A")
    board.plug_in(17, "A")
    board.wire(17, "Star", 100, "B")  # An older kind, which it does not list
    board.plug_in(21, "A", there=False)
    board.unplug(21, "A")
    board.ports.append(
        {"p": 20, "r": 1, "i": -1, "pc": -1, "a": 0, "f": -1, "X": 0}
    )  # Nobody set this up.
    fpp.boards = {"10.0.0.7": board}
    entry = await add(hass, fpp)
    before = controller_problems(hass, [entry])[:2]
    await open_card(card)
    assert (await card.add("10.0.0.7"))["success"]
    await look(entry)
    await look(entry)
    reading = next(iter(entry.runtime_data.boards.data.values()))
    ports = {port.name: port for port in reading.ports}
    assert (ports["1"].milliamps, ports["1"].props) == (150, ("Mega tree",))
    assert (ports["2"].milliamps, ports["2"].pixels) == (150, 0)
    assert (ports["17A"].there, ports["17A"].props) == (True, ("Arch",))
    assert (ports["17B"].there, ports["17B"].props) == (None, ("Star",))
    assert reading.receivers == {"17-20 A": True}
    assert controller_problems(hass, [entry])[:2] == before
    assert not [key for key in states(hass, "Garage") if "21a" in key]
    await card.ask("board", device_id=card.device, address="0")
    (garage,) = card.last["others"]
    assert [item["key"] for item in garage["receivers"]] == ["17-20 A", "17-20 B"]
    entities = {port["name"]: port["entity"] for port in garage["now"]["ports"]}
    assert hass.states.get(entities["17A"]).state == "0.08"
    assert entities["17B"] is None
    assert hass.states.get(garage["total"])


async def test_outlets_of_receivers(
    hass: HomeAssistant, fpp: FakeFpp, card: Card
) -> None:
    board = Falcon("Garage", "10.0.0.7")
    board.plug_in(9, "A")
    board.plug_in(9, "B")
    board.plug_in(13, "A")
    fpp.boards = {
        "10.0.0.7": board,
        "10.0.0.8": Genius("Roof", "10.0.0.8"),
    }
    entry = await add(hass, fpp)
    await open_card(card)
    for address in fpp.boards:
        assert (await card.add(address))["success"]
    await look(entry)
    await look(entry)
    before = controller_problems(hass, [entry])[0]
    key = next(iter(entry.runtime_data.boards.data))
    hass.states.async_set("switch.tree", "off", {"friendly_name": "Tree outlet"})
    hass.states.async_set("switch.arch", "on", {"friendly_name": "Arch outlet"})

    async def choose(receiver: str, outlet: str | None, of: str = key) -> bool:
        answer = await card.ask(
            "power/choose",
            device_id=card.device,
            board=of,
            receiver=receiver,
            outlet=outlet,
        )
        return answer["success"]

    assert not await choose("9", "switch.tree")
    assert not await choose("9-12 A", "switch.tree", "nowhere")
    assert await choose("9-12 A", "switch.tree")
    assert await choose("9-12 B", "switch.tree")
    assert await choose("13-16 A", "switch.arch")
    receivers = card.last["others"][0]["receivers"]
    assert [item["outlet"] for item in receivers] == [
        "switch.tree",
        "switch.tree",
        "switch.arch",
    ]
    assert card.last["others"][0]["outlet"] is None
    off = "Receivers 9-12 A, 9-12 B of Garage have no power: Tree outlet is off"
    assert controller_problems(hass, [entry])[0] == [*before, off]
    # It does not also say that they do not answer.
    board.receivers_answer = False
    await look(entry)
    assert controller_problems(hass, [entry])[0] == [
        *before,
        off,
        "Receiver 13-16 A of Garage does not answer any more",
    ]
    hass.states.async_set("switch.tree", "on", {"friendly_name": "Tree outlet"})
    assert off not in controller_problems(hass, [entry])[0]
    assert len(controller_problems(hass, [entry])[0]) == len(before) + 3

    # Not without the board, but the other choices stay.
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert "switch.tree" not in json.dumps(diagnostics["entry"])
    assert await choose("9-12 A", None)
    assert await choose("9-12 B", "always")
    assert entry.options["board_receiver_power"] == {
        key: {"9-12 B": "always", "13-16 A": "switch.arch"}
    }
    assert hass.data[DATA_SETUPS].async_groups(entry, key)
    assert (await card.take_out(key))["success"]
    assert "board_receiver_power" not in entry.options
    assert hass.data[DATA_SETUPS].async_groups(entry, key) is None


async def test_reset_fuses(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:
    """The one thing that it changes on a board."""
    board = Falcon("Garage", "10.0.0.7")
    fpp.boards = {
        "10.0.0.7": board,
        "10.0.0.8": Genius("Roof", "10.0.0.8"),
        "10.0.0.9": Falcon("Old", "10.0.0.9", kind="F16v4"),
    }
    entry = await add(hass, fpp)
    await open_card(card)
    for address in fpp.boards:
        assert (await card.add(address))["success"]
        await hass.async_block_till_done()
    assert "reset_fuses" not in states(hass, "Roof") | states(hass, "Old")
    board.ports[2]["f"] = board.ports[7]["f"] = FUSE_BLOWN
    await look(entry)
    assert states(hass, "Garage")["blown"] == "on"
    while not (button := card.last["others"][0]["reset"]):
        await card.see()
    assert [item["reset"] for item in card.last["others"][1:]] == [None, None]

    async def press() -> None:
        await hass.services.async_call(
            "button", "press", {"entity_id": button}, blocking=True
        )

    assert not board.commands
    await press()
    assert board.commands == [("FR", {})]
    assert states(hass, "Garage")["blown"] == "off"

    # Not when there is no way to it, and it says so.
    fpp.forwards = False
    with pytest.raises(HomeAssistantError, match="Garage did not reset its fuses"):
        await press()
    assert len(board.commands) == 1


async def test_gone(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:
    board = Genius("Roof", "10.0.0.8", old=True)
    fpp.boards = {"10.0.0.8": board}
    entry = await add(hass, fpp)
    await open_card(card)
    assert (await card.add("10.0.0.8"))["success"]
    await hass.async_block_till_done()
    assert states(hass, "Roof").keys() == {"connection", "started"}
    assert card.last["others"][0]["now"]["firmware"].endswith("1.3.1-2")
    before = controller_problems(hass, [entry])[0]
    coordinator = entry.runtime_data.boards
    assert coordinator.update_interval == module.INTERVAL

    # Not for a moment
    board.on = False
    await look(entry, 2)
    assert coordinator.update_interval == module.SOON
    assert controller_problems(hass, [entry])[0] == before
    await look(entry)
    assert coordinator.update_interval == module.INTERVAL
    assert states(hass, "Roof") == {"connection": "off", "started": "unavailable"}
    assert controller_problems(hass, [entry])[0] == [*before, "Roof cannot be reached"]

    # With an outlet, it is clear why.
    key = card.last["others"][0]["key"]
    hass.states.async_set("switch.roof", "off", {"friendly_name": "Roof outlet"})
    where = {"device_id": card.device, "board": key}
    assert (await card.ask("power/choose", **where, outlet="switch.roof"))["success"]
    assert card.last["others"][0]["outlet"] == "switch.roof"
    assert controller_problems(hass, [entry])[0] == [
        *before,
        "Roof has no power: Roof outlet is off",
    ]
    hass.states.async_set("switch.roof", "on")
    board.on = True
    await look(entry)
    assert controller_problems(hass, [entry])[0] == before

    # A password on its page says that it is there.
    board.password = True
    await look(entry)
    assert controller_problems(hass, [entry])[0] == before
    assert states(hass, "Roof")["connection"] == "on"

    # Out of the show, and back again
    board.password = False
    assert (await card.take_out(key))["success"]
    await hass.async_block_till_done()
    assert "boards" not in entry.options
    assert not devices(hass, "Roof")
    assert not (await card.take_out(key))["success"]
    assert (await card.add("10.0.0.8"))["success"]
    await hass.async_block_till_done()
    assert states(hass, "Roof")["connection"] == "on"


@pytest.mark.parametrize("what", ["forwards", "proxied"])
async def test_without_fpp_in_between(
    hass: HomeAssistant, fpp: FakeFpp, card: Card, monkeypatch, freezer, what: str
) -> None:
    """If FPP cannot forward questions, ask the board itself.

    That is so for a Falcon which is not among the proxied hosts of FPP.
    """
    board = Falcon("Garage", "10.0.0.7", kind="F48v5")
    fpp.boards = {"10.0.0.7": board}
    setattr(fpp, what, False)
    asked: list[str] = []
    elsewhere: list[Board] = [Falcon("Neighbor", "10.0.0.7")]

    async def post(self, address: str, question: dict[str, Any]) -> str:
        asked.append(question["M"])
        return elsewhere[0].answer("POST", "/api", json.dumps(question))[2]

    monkeypatch.setattr(module.FppBoards, "_async_post", post)
    entry = await add(hass, fpp)
    await open_card(card)
    await card.add("10.0.0.7")
    # On our own network, another board has this address.
    assert asked == ["ST"]
    assert card.last["others"][0]["now"]["ports"] == []
    assert card.last["others"][0]["now"]["closed"]
    elsewhere[0] = board
    await look(entry)
    assert asked == ["ST"]  # It does not try all the time.
    freezer.tick(timedelta(minutes=11))
    await look(entry)
    assert asked[1:5] == ["ST", "CQ", "CQ", "CQ"]
    # On the side, it reads what is plugged in where, three strings at a time.
    assert asked.count("SP") == 16
    reading = next(iter(entry.runtime_data.boards.data.values()))
    assert len(reading.ports) == 48 and len(reading.temperatures) == 1
    assert not reading.closed


async def test_pass_on(
    hass: HomeAssistant, fpp: FakeFpp, card: Card, monkeypatch
) -> None:
    """One tap adds a Falcon to the Proxy Settings of FPP."""
    monkeypatch.setattr(module, "PASS_ON_PAUSES", (0, 0))
    fpp.boards = {"10.0.0.7": Falcon("Garage", "10.0.0.7", kind="F48v5")}
    fpp.proxied = False
    fpp.proxies = [
        {"host": "10.0.0.3", "description": "Shed", "dhcp": True, "pending": False}
    ]
    monkeypatch.setattr(module.FppBoards, "_async_post", AsyncMock(return_value=None))
    entry = await add(hass, fpp)
    await open_card(card)
    await card.add("10.0.0.7")
    await look(entry)
    assert next(iter(entry.runtime_data.boards.data.values())).closed
    key = card.last["others"][0]["key"]
    what = {"device_id": card.device, "board": key}

    # FPP takes it over, but there is still no answer.
    fpp.proxies_work = False
    answer = await card.ask("board/pass_on", **what)
    assert "no answer about its ports yet" in answer["error"]["message"]
    hosts = [
        {"host": "10.0.0.3", "description": "Shed"},
        {"host": "10.0.0.7", "description": "Garage"},
    ]
    assert fpp.proxies == hosts
    # It is there already, so that is not the reason.
    answer = await card.ask("board/pass_on", **what)
    assert "already" in answer["error"]["message"]

    # FPP gave it its address itself. Then it only counts once that is saved.
    fpp.proxies = [hosts[0], {"host": "10.0.0.7", "description": "", "pending": True}]
    fpp.proxies_work = True
    assert (await card.ask("board/pass_on", **what))["success"]
    assert fpp.proxies == hosts
    reading = next(iter(entry.runtime_data.boards.data.values()))
    assert not reading.closed and reading.ports
    assert not (await card.ask("board/pass_on", device_id=card.device, board="x"))[
        "success"
    ]


async def test_old_firmware(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:
    """A V4 with firmware 1.00 has its temperatures on the second page."""
    fpp.boards = {"10.0.0.7": Falcon("Old", "10.0.0.7", kind="F16v4", paged=True)}
    entry = await add(hass, fpp)
    await open_card(card)
    await card.add("10.0.0.7")
    now = card.last["others"][0]["now"]
    assert now["temperatures"] == [31.2, 29.8] and now["testing"] is False
    assert now["firmware"] == "F16V4 v1.00" and not now["closed"]
    # Without a way to ask for it, the rest is still there.
    fpp.forwards = False
    await look(entry)
    reading = next(iter(entry.runtime_data.boards.data.values()))
    assert reading.there and reading.started and not reading.temperatures


async def test_genius(hass: HomeAssistant, fpp: FakeFpp, card: Card, freezer) -> None:
    board = Genius("Roof", "10.0.0.8")
    board.calibration[0] = 900
    board.plug_in(1, "Mega tree", 200)
    board.plug_in(1, "Star", 50)
    board.plug_in(1, "Star", 25)
    board.plug_in(3, "Arch", 100)
    board.plug_in(17, "Candy canes", 150)
    board.plug_in(18, "Snowflakes", 80, receiver=1)
    fpp.boards = {"10.0.0.8": board}
    entry = await add(hass, fpp)
    await open_card(card)
    before = controller_problems(hass, [entry])[:2]
    assert (await card.add("10.0.0.8"))["success"]
    await hass.async_block_till_done()
    now = card.last["others"][0]["now"]
    ports = {port["name"]: port for port in now["ports"]}
    assert list(ports) == [*(str(number) for number in range(1, 17)), "17A", "18B"]
    assert ports["1"]["props"] == ["Mega tree", "Star"]
    assert (ports["1"]["pixels"], ports["1"]["milliamps"]) == (275, 500)
    assert (ports["2"]["pixels"], ports["2"]["milliamps"]) == (0, 0)
    assert (ports["18B"]["props"], ports["18B"]["group"]) == (["Snowflakes"], "17-20 B")
    assert ports["18B"]["there"] is None and ports["18B"]["milliamps"] is None
    assert (now["milliamps"], now["testing"], now["lost"]) == (1000, False, [])
    assert controller_problems(hass, [entry])[:2] == before
    values = states(hass, "Roof")
    assert values["port_1_current"] == "0.5" and values["total_current"] == "1.0"
    assert values["blown"] == values["testing"] == "off"
    # Its receivers never answer, which says nothing about them.
    assert not [name for name in values if name.startswith("receiver")]
    assert "port_17a_current" not in values

    board.tripped, board.testing = 3, True
    board.off = {2}
    await look(entry, card=card)
    assert controller_problems(hass, [entry])[0] == [
        *before[0],
        "Roof is in its test mode",
        "Fuse blown on Roof: Port 3",
    ]
    ports = {port["name"]: port for port in card.last["others"][0]["now"]["ports"]}
    assert [ports[name]["fuse"] for name in "1234"] == ["good", "off", "blown", "good"]
    assert states(hass, "Roof")["blown"] == states(hass, "Roof")["testing"] == "on"

    # One of its two inputs has no power. That is not the fuse of every port.
    board.tripped, board.testing, board.off = 0, False, set()
    board.dark_bank = 2
    await look(entry)
    assert controller_problems(hass, [entry])[:2] == before  # nothing is on those
    board.dark_bank = 1
    await look(entry)
    assert controller_problems(hass, [entry])[0] == [
        *before[0],
        "No power on Roof: Ports 1, 3",
    ]

    # The setup is only read now and then.
    asked = [path for _, path in board.requests]
    assert asked.count("/api/config") == 1 < asked.count("/api/test_mode")
    board.plug_in(4, "New", 10)
    freezer.tick(timedelta(minutes=6))
    await look(entry)
    assert entry.runtime_data.boards.data[entry.options["boards"][0]["key"]].ports[
        3
    ].props == ("New",)

    # It never touches what would change something, and hides the passwords.
    assert board.commands == []
    assert "nobody-should-see" not in json.dumps(card.last)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    (told,) = diagnostics["boards"]
    assert told["more"]["api/config"]["network"]["wifi"]["passphrase"] == "str"
    text = json.dumps(diagnostics["boards"]) + json.dumps(diagnostics["entry"])
    for secret in ("10.0.0.8", "Roof", "Mega tree", "nobody-should-see"):
        assert secret not in text


async def test_genius_with_old_firmware(
    hass: HomeAssistant, fpp: FakeFpp, card: Card
) -> None:
    """It is only known to tell its setup."""
    board = Genius("Dragon", "10.0.0.8", kind="Pixel 8", old=True)
    board.plug_in(2, "Dragon wing", 120)
    fpp.boards = {"10.0.0.8": board}
    entry = await add(hass, fpp)
    await open_card(card)
    assert (await card.add("10.0.0.8"))["success"]
    await hass.async_block_till_done()
    now = card.last["others"][0]["now"]
    assert len(now["ports"]) == 8 and now["ports"][1]["props"] == ["Dragon wing"]
    assert now["ports"][1]["milliamps"] is None and now["testing"] is None
    assert set(states(hass, "Dragon")) == {"connection", "started"}
    asked = len(board.requests)
    await look(entry)  # It does not ask for what it did not know again.
    assert [path for _, path in board.requests[asked:]] == ["/api/state"]


async def test_genius_without_fpp_in_between(
    hass: HomeAssistant, fpp: FakeFpp, card: Card, monkeypatch, freezer
) -> None:
    board = Genius("Roof", "10.0.0.8", kind="PRO 32")
    fpp.boards = {"10.0.0.8": board}
    fpp.forwards = False
    elsewhere: list[Board] = [Genius("Neighbor", "10.0.0.8")]
    asked: list[tuple[str, str]] = []

    async def direct(self, method, address, path, question=None):
        asked.append((method, path))
        status, _, text = elsewhere[0].answer(method, f"/{path}")
        return text if status == 200 else None

    monkeypatch.setattr(module.FppBoards, "_async_direct", direct)
    entry = await add(hass, fpp)
    await open_card(card)
    await card.add("10.0.0.8")
    # On our own network, another board has this address.
    assert {path for _, path in asked} == {"api/state"}
    elsewhere[0] = board
    freezer.tick(timedelta(minutes=11))
    await look(entry)
    reading = next(iter(entry.runtime_data.boards.data.values()))
    assert len(reading.ports) == 32 and reading.testing is False

    # One lost answer changes nothing.
    monkeypatch.setattr(module.FppBoards, "_async_direct", lost := AsyncMock())
    lost.return_value = None
    freezer.tick(timedelta(seconds=30))
    await look(entry)
    assert next(iter(entry.runtime_data.boards.data.values())).ports == reading.ports
    assert not board.commands


@pytest.mark.parametrize(
    ("code", "raw", "milliamps"),
    [("GPX16PRO_EFUSES", 32767, 8192), ("GPX16", 1600, 1000), ("", 1600, None)],
)
def test_genius_current(code: str, raw: int, milliamps: int | None) -> None:
    """The formula of its own web page."""
    (port, broken) = parse_genius_ports(
        {"number_of_local_outputs": 2},
        {},
        {"system": {"model_code": code}},
        {"output_current_readings": [raw, "much"]},
    )
    assert port.milliamps == milliamps and broken.milliamps is None
    assert port.fuse is None and port.pixels is None


async def test_others(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:
    other = Genius("Mystery", "10.0.0.3")
    other.type_id, other.model = 0xFD, "HinksPix"
    program = Genius("xSchedule", "10.0.0.4")
    program.type_id = 0xC1
    fpp.boards = {
        "10.0.0.1": FalconV3("Shed", "10.0.0.1"),
        "10.0.0.2": (baldrick := Baldrick("Gate", "10.0.0.2")),
        "10.0.0.3": other,
        "10.0.0.4": program,
    }
    entry = await add(hass, fpp)
    await open_card(card)
    assert len(card.last["found"]) == 3
    baldrick.newest = "3.9.0"
    for address in ("10.0.0.1", "10.0.0.2", "10.0.0.3"):
        assert (await card.add(address))["success"]
    await hass.async_block_till_done()
    shed, gate, mystery = (item["now"] for item in card.last["others"])
    assert shed["voltages"] == [12.1, 5.0] and shed["firmware"] == "2.61"
    assert (gate["update"], gate["frame_rate"]) == ("3.9.0", 40)
    assert gate["firmware"] == "3.8.17"
    assert mystery["there"]
    old = ask_board(Baldrick("Old", old=True), "Baldrick")
    assert parse_answer("Baldrick", old, None).firmware == "2.4.3"
    assert states(hass, "Mystery") == {"connection": "on"}
    assert states(hass, "Gate")["frame_rate"] == "40.0"

    # A new address, by what FPP 10 knows a board by
    fpp.boards["10.0.0.20"] = fpp.boards.pop("10.0.0.2")
    await look(entry)
    assert states(hass, "Gate")["connection"] == "on"

    # Without FPP, nobody knows.
    fpp.off = True
    await look(entry)
    assert states(hass, "Gate")["connection"] == "unavailable"
    assert not entry.runtime_data.boards.last_update_success


async def test_old_fpp(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:
    """FPP 9 knows no ID of such a board, so its address has to do."""
    board = Genius("Roof", "10.0.0.8")
    old = {"uuid": "", "type": "Unknown System Type", "model": ""}
    board.peer = lambda **more: Genius.peer(board, **more) | old
    fpp.boards = {"10.0.0.8": board}
    await add(hass, fpp)
    await open_card(card)
    await card.add("10.0.0.8")
    assert card.last["others"][0]["key"] == "10.0.0.8"
    assert card.last["others"][0]["model"] == "Genius PRO 16"
    assert card.last["found"] == []


async def test_receiver_that_never_answered(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """On boards with FPP that can hear from Falcon V5 receivers."""
    entry = await add(hass, fpp)
    data = entry.runtime_data
    before = controller_problems(hass, [entry])[0]
    (receiver, *_) = power.async_receivers(hass, entry)
    numbers = [name.rstrip("ABCDEF") for name in receiver.ports]
    letter = receiver.ports[0][len(numbers[0]) :] or "A"
    answer = {"ma": 10, "enabled": True, "status": True}
    ports = [
        {"name": f"Port {number}", "smartReceivers": True, letter: answer}
        for number in numbers
    ]
    silent = [{"name": f"Port {n}", "smartReceivers": True} for n in numbers]
    fpp.ports = silent
    await data.hardware.async_refresh()
    assert controller_problems(hass, [entry])[0] == before
    fpp.play("Show")
    await data.status.async_refresh()
    expected = f"Receiver {receiver.name} of {entry.title} does not answer"
    # The board hears receivers of any kind, but only one kind answers.
    assert receiver.kind != "Falcon v5"
    assert controller_problems(hass, [entry])[0] == before
    outputs = deepcopy(fpp.strings)
    for port in outputs["channelOutputs"][0]["outputs"]:
        if port.get("virtualStringsB"):
            port["differentialType"] = 11
    fpp.strings = outputs
    await data.system.async_refresh()
    assert expected in controller_problems(hass, [entry])[0]
    fpp.ports = ports
    await data.hardware.async_refresh()
    assert expected not in controller_problems(hass, [entry])[0]


def test_strange_answers() -> None:
    """Whatever is in an answer, it is not a reason to fail."""
    for ask in (FALCON_V3, FALCON_V4, "Genius", "Baldrick", "FPP"):
        for data in (
            {},
            {"P": None, "system": [], "ota": "x", "v1": {}, "uptime": "soon"},
            {"P": {"T1": "hot", "U": None, "TS": "0", "BS": {}}, "v1": "12.1V"},
        ):
            reading = parse_answer(ask, data, None)
            assert reading.there and not reading.temperatures and not reading.too_hot
    assert parse_answer(FALCON_V3, {"v1": "12.1V"}, None).voltages == (12.1,)
    assert parse_answer(FALCON_V4, {"P": {"TS": "0"}}, None).testing is False
    # A receiver that nobody set up is not one that fails.
    assert parse_falcon_ports([{"p": 16, "r": 1, "X": 2, "f": 0}]) == ()
    assert parse_answer(FALCON_V4, {"P": {"PT": 9999}}, None).processor is None
    assert parse_falcon_ports([None, {}, {"p": 1, "r": 9}, {"p": "x", "r": 0}]) == ()
    strange = {"outputs": [None, {"virtual_strings": ["x", {"ec": "9", "ri": 8}]}, 3]}
    state = {"number_of_local_outputs": "2"}
    ports = parse_genius_ports(state, strange, {"system": []}, {"a": None})
    assert [port.pixels for port in ports] == [0, 0]
    assert parse_genius_ports({}, {}, {}, {}) == ()
    assert shape_of({"a": [{"b": 1}], "c": [], "d": None}) == {
        "a": [{"b": "int"}],
        "c": [],
        "d": "NoneType",
    }
    assert Reading().blown == [] and Reading().milliamps is None


async def test_connected_through(
    hass: HomeAssistant, fpp: FakeFpp, card: Card, caplog: pytest.LogCaptureFixture
) -> None:
    """The device of a board is behind the player, without a warning in the log."""
    fpp.boards = {"10.0.0.7": Falcon("Roof", "10.0.0.7")}
    entry = await add(hass, fpp)
    await open_card(card)
    assert (await card.add("10.0.0.7"))["success"]
    registry = dr.async_get(hass)
    for _ in range(2):  # When it is new, and when it was there before
        (roof,) = devices(hass, "Roof")
        assert registry.async_get(roof).via_device_id == card.device
        assert "deprecated" not in caplog.text
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
