"""The card asks about controllers that get the show and are not part of it."""

from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp.api import FppTargets
from custom_components.fpp.boards import async_boards
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics

from .conftest import add
from .fake_boards import Baldrick, Falcon, Genius
from .fake_fpp import FakeFpp
from .harness import MockConfigEntry
from .test_boards import Card, card, look, open_card  # noqa: F401

ROOF, TREE, LAWN = "10.0.0.7", "10.0.0.8", "10.0.0.9"


def waiting(card: Card) -> dict[str, str]:  # noqa: F811
    return {one["name"]: one["kind"] for one in card.last["waiting"]}


def found(card: Card) -> list[str]:  # noqa: F811
    return [one["name"] for one in card.last["found"]]


def add_wled(hass: HomeAssistant, host: str, mac: str, name: str) -> str:
    entry = MockConfigEntry(domain="wled", title=name, data={"host": host})
    entry.add_to_hass(hass)
    return (
        dr.async_get(hass)
        .async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("wled", mac)},
            configuration_url=f"http://{host}",
            name=name,
        )
        .id
    )


def wled_peer(address: str, mac: str) -> dict[str, Any]:
    return {
        "address": address,
        "typeId": 0xFB,
        "type": "WLED",
        "model": "WLED",
        "hostname": "WLED",
        "uuid": f"MAC:{mac}",
        "fppModeString": "bridge",
        "local": 0,
    }


async def test_ask(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:  # noqa: F811
    """Only what gets the show is worth a question."""
    fpp.boards = {
        ROOF: Falcon("Garage roof", ROOF),
        TREE: Genius("Mega tree", TREE),
        LAWN: Baldrick("Spare", LAWN),
    }
    fpp.send_to(ROOF, "Roof in xLights")
    fpp.send_to(f"{TREE}", kind=1)
    fpp.send_to("10.0.0.10", "Off for now", active=0)
    fpp.send_to("127.0.0.1", "Itself")
    entry = await add(hass, fpp)
    await open_card(card)
    assert waiting(card) == {"Garage roof": "board", "Mega tree": "board"}
    assert found(card) == ["Garage roof", "Mega tree", "Spare"]

    assert (await card.add(ROOF))["success"]
    assert waiting(card) == {"Mega tree": "board"}

    (tree,) = card.last["waiting"]
    answer = await card.ask("leave_out", device_id=card.device, key=tree["key"])
    assert answer["success"]
    assert waiting(card) == {}
    assert found(card) == ["Mega tree", "Spare"]  # It can still be added.
    answer = await card.ask("leave_out", device_id=card.device, key="nothing")
    assert answer["error"]["code"] == "not_found"

    # Whoever takes one out does not want to be asked about it.
    (roof,) = async_boards(entry)
    assert (await card.take_out(roof.key))["success"]
    assert waiting(card) == {}

    # Adding one makes that good again.
    assert (await card.add(TREE))["success"]
    assert entry.options["left_out"] == sorted({roof.key, ROOF})
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert ROOF not in text
    assert "'sent_to': {'addresses': 2, 'everyone': False}" in text


async def test_twice(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:  # noqa: F811
    """FPP 10.5 also lists what the web page of a board tells, which is less."""
    roof = Falcon("Garage roof", ROOF).peer()
    fpp.peers = [roof, roof | {"hostname": "", "typeId": 0x83, "model": "F16v2R"}]
    fpp.send_to(ROOF)
    await add(hass, fpp)
    await open_card(card)
    assert waiting(card) == {"Garage roof": "board"}


async def test_everyone(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:  # noqa: F811
    """With multicast, nobody knows who listens. So ask about all of them."""
    fpp.boards = {ROOF: Falcon("Garage roof", ROOF)}
    await add(hass, fpp)
    await open_card(card)
    assert waiting(card) == {}
    fpp.send_to("", kind=0)
    entry = hass.config_entries.async_entries("fpp")[0]
    entry.runtime_data.boards._sent_at = None
    await look(entry, card=card)
    assert waiting(card) == {"Garage roof": "board"}


async def test_follows(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:  # noqa: F811
    """One that plays its own copy of the show gets no colors."""
    fpp.boards = {ROOF: (roof := Falcon("Garage roof", ROOF))}
    peer = roof.peer
    roof.peer = lambda **more: peer(**more) | {"fppModeString": "remote"}
    await add(hass, fpp)
    await open_card(card)
    assert waiting(card) == {"Garage roof": "board"}


async def test_wled(hass: HomeAssistant, fpp: FakeFpp, card: Card) -> None:  # noqa: F811
    """WLED boards come from Home Assistant's own integration."""
    fpp.peers.append(wled_peer(ROOF, "aabbccddee01"))
    fpp.peers.append(wled_peer(TREE, "aabbccddee02"))
    fpp.peers.append(wled_peer("10.0.0.20", "aabbccddee04"))  # not in the show
    for address in (ROOF, TREE, LAWN):
        fpp.send_to(address, f"Star {address[-1]}")
    # By its hardware address, and by its own one
    star = add_wled(hass, "wled-star.local", "aabbccddee01", "Star")
    add_wled(hass, LAWN, "aabbccddee03", "Lawn")
    await add(hass, fpp)
    await open_card(card)
    assert waiting(card) == {"Star": "wled", "Star 8": "new_wled", "Lawn": "wled"}
    assert found(card) == []

    answer = await card.ask(
        "wled", device_id=card.device, board=star, part_of_show=True
    )
    assert answer["success"]
    assert waiting(card) == {"Star 8": "new_wled", "Lawn": "wled"}

    # The missing one is set up now.
    add_wled(hass, TREE, "aabbccddee02", "Bow")
    entry = hass.config_entries.async_entries("fpp")[0]
    await look(entry, card=card)
    assert waiting(card) == {"Bow": "wled", "Lawn": "wled"}

    await card.ask("wled", device_id=card.device, board=star, part_of_show=False)
    assert waiting(card) == {"Bow": "wled", "Lawn": "wled"}


async def test_unknown(
    hass: HomeAssistant,
    fpp: FakeFpp,
    card: Card,  # noqa: F811
) -> None:
    """FPP does not know everything, but it tells whether something is there."""
    fpp.send_to(LAWN, "Moving heads", kind=1)
    fpp.send_to("10.0.0.90", "Snow machine", kind=1)
    warning = "Cannot Ping e1.31 Channel Data Target {} Moving heads"
    fpp.warnings = [warning.format("10.0.0.90")]
    entry = await add(hass, fpp)
    await open_card(card)
    # It may only be late, and then FPP finds out more.
    assert waiting(card) == {"Moving heads": "unknown"}

    assert (await card.add(LAWN))["success"]
    assert waiting(card) == {}
    (heads,) = card.last["others"]
    assert (heads["name"], heads["maker"], heads["now"]["there"]) == (
        "Moving heads",
        None,
        True,
    )

    fpp.warnings = [warning.format(LAWN)]
    await entry.runtime_data.status.async_refresh()
    await look(entry, times=3, card=card)
    assert card.last["others"][0]["now"]["there"] is False

    # Later FPP knows what it is.
    fpp.warnings = []
    await entry.runtime_data.status.async_refresh()
    fpp.boards[LAWN] = Baldrick("Driveway", LAWN)
    await look(entry)
    await look(entry, card=card)
    (board,) = async_boards(entry)
    assert (board.type_id, board.key, board.name) == (0xC4, LAWN, "Moving heads")
    while card.last["others"][0]["maker"] is None:
        await card.see()
    assert card.last["others"][0]["maker"] == "Baldrick"


async def test_remote(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    card: Card,  # noqa: F811
) -> None:
    """What a remote passes on belongs to the show of the player."""
    second.mode = "remote"
    second.send_to(ROOF, "Garage roof")
    fpp.boards = {ROOF: Falcon("Roof", ROOF)}
    # Colors for a controller that is here already
    fpp.send_to("10.0.0.50", "The remote")
    fpp.peers.append({"address": "10.0.0.50", "typeId": 1, "hostname": "fpp-two"})
    other = await add(hass, second)
    await add(hass, fpp)
    card.client = await card.client()
    await card.client.send_json_auto_id({"type": "fpp/power"})
    await card.client.receive_json()
    everyone = (await card.client.receive_json())["event"]
    assert sorted(len(one["waiting"]) for one in everyone.values()) == [0, 1]
    assert other.runtime_data.boards.data == {}


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"channelOutputs": None},
        {"channelOutputs": [None, {"enabled": 1}, {"enabled": 0, "universes": [{}]}]},
        {"channelOutputs": [{"enabled": 1, "universes": [None, {}, {"type": 4}]}]},
    ],
)
def test_strange_setup(data: dict[str, Any]) -> None:
    """Nothing in there is a reason to fail."""
    assert FppTargets.from_json(data).targets == ()


async def test_seldom(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    """The setup of the outputs hardly ever changes."""
    entry = await add(hass, fpp)
    fpp.send_to(ROOF)
    await look(entry)
    assert not entry.runtime_data.boards.sent.targets
    freezer.move_to(dt_util.utcnow() + timedelta(minutes=5))
    await look(entry)
    assert entry.runtime_data.boards.sent.targets
