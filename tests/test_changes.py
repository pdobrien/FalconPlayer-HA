"""What changed on the ports after an upload from xLights."""

from copy import deepcopy

from homeassistant.core import HomeAssistant

from custom_components.fpp.changes import DATA_CHANGES, MOST, SetupChanges, compare
from custom_components.fpp.journal import DATA_JOURNALS

from .conftest import add
from .fake_fpp import FakeFpp, _string


def test_compare() -> None:
    """One line for each prop that is somewhere else, and none for the rest."""
    old = {
        "1": [("Arch", 50), ("Star", 20)],
        "2": [("Tree-str-1", 100)],
        "3": [("Fence", 60), ("Wreath", 30), ("Bow", 5)],
        "4": [("Roof", 80)],
        "9A": [(None, 10)],
    }
    assert compare(old, old) == []
    new = {
        "1": [("Arch", 48), ("Star", 20)],
        "2": [("Sled", 1)],
        "3": [("Wreath", 30), ("Fence", 60), ("Bow", 5)],
        "10": [("Tree-str-1", 90)],
        "9A": [(None, 10)],
    }
    assert compare(old, new) == [
        "Arch on port 1: 48 pixels, before 50",
        "Sled is new on port 2, 1 pixel",
        "Tree, string 1: port 10, before port 2. 90 pixels, before 100",
        "Roof is not on port 4 any more",
        "Port 3 has another order: Wreath, Fence, Bow",
    ]
    # The same name more than once
    assert compare({"1": [("A", 5), ("A", 5)]}, {"1": [("A", 5)], "2": [("A", 5)]}) == [
        "A: port 2, before port 1"
    ]
    assert compare({"2": [(None, 5)], "10": [(None, 5)]}, {"10": [(None, 5)]}) == [
        "A prop without a name is not on port 2 any more"
    ]


async def test_controller(
    hass: HomeAssistant, fpp: FakeFpp, hass_ws_client, hass_storage
) -> None:
    """It is in the logs, and on the card until someone is done with it."""
    fpp.strings = deepcopy(fpp.strings)
    outputs = fpp.strings["channelOutputs"][0]["outputs"]
    entry = await add(hass, fpp)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "fpp/wiring"})
    await client.receive_json()
    (now,) = (await client.receive_json())["event"]
    assert now["changes"] is None
    usual = outputs[0]["virtualStrings"]
    outputs[0]["virtualStrings"] = [_string("Snowman", 0, 30)]
    await entry.runtime_data.system.async_refresh()
    (now,) = (await client.receive_json())["event"]
    lines = now["changes"]["lines"]
    assert "Snowman is new on port 1, 30 pixels" in lines
    assert now["changes"]["at"] and not now["changes"]["more"]
    texts = [item.text for item in hass.data[DATA_JOURNALS].get(entry).happenings]
    (text,) = [text for text in texts if "setup of the ports" in text]
    assert text.startswith(f"The setup of the ports of {entry.title} changed. ")

    # Over a restart
    store = SetupChanges(hass)
    await hass.data[DATA_CHANGES]._store.async_save(hass.data[DATA_CHANGES]._known)
    await store.async_load()
    assert store.async_describe(entry, "") == now["changes"]

    # FPP without an answer is no change.
    fpp.strings["channelOutputs"][0]["enabled"] = 0
    await entry.runtime_data.system.async_refresh()
    assert hass.data[DATA_CHANGES].async_describe(entry, "")["lines"] == lines
    fpp.strings["channelOutputs"][0]["enabled"] = 1

    # Back as it was
    outputs[0]["virtualStrings"] = usual
    await entry.runtime_data.system.async_refresh()
    assert hass.data[DATA_CHANGES].async_describe(entry, "") is None
    outputs[0]["virtualStrings"] = [_string("Snowman", 0, 30)]
    await entry.runtime_data.system.async_refresh()
    assert hass.data[DATA_CHANGES].async_describe(entry, "")
    await client.send_json_auto_id(
        {"type": "fpp/wiring/accept", "device_id": now["device_id"]}
    )
    while (answer := await client.receive_json())["type"] == "event":
        (now,) = answer["event"]
    assert answer["success"] and now["changes"] is None


def test_many(hass: HomeAssistant, mock_config_entry=None) -> None:
    """A new layout does not fill the card."""
    store = SetupChanges(hass)

    class Entry:
        entry_id = "x"

    def groups(start: int) -> list:
        ports = [
            {"name": str(n), "props": [{"name": f"P{n + start}", "pixels": 5}]}
            for n in range(60)
        ]
        return [{"ports": ports}]

    assert store.async_look(Entry, "", groups(0)) == []
    assert len(store.async_look(Entry, "", groups(1000))) == 120
    found = store.async_describe(Entry, "")
    assert len(found["lines"]) == MOST and found["more"] == 80
