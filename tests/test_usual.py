"""A port that draws less than usual."""

from dataclasses import replace
from datetime import datetime
import random
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
import pytest

from custom_components.fpp import wiring as wiring_module
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.journal import DATA_JOURNALS
from custom_components.fpp.usual import DATA_USUAL, MAX_SONGS, Usual, UsualCurrents
from custom_components.fpp.wiring import DATA_WIRING

from .conftest import add
from .fake_fpp import FakeFpp, _string, song
from .harness import async_fire_time_changed

ZONE = ZoneInfo("America/New_York")
PORTS = [str(number) for number in range(1, 7)]
SONGS = [f"Song {number}" for number in range(8)]


def evening(usual: Usual, rounds: int = 3, **parts: float) -> list[str]:
    """Play all songs a few times, with ports at a part of the usual."""
    noise = random.Random(4)
    found = []
    for _ in range(rounds):
        for number, name in enumerate(SONGS):
            found += usual.add(
                name,
                {
                    port: (200 + 90 * ((number + int(port)) % 5))
                    * parts.get(f"p{port}", 1)
                    * parts.get("all", 1)
                    * noise.uniform(0.7, 1.3)
                    for port in PORTS
                },
            )
    return found


@pytest.mark.parametrize("part", [0, 0.3, 0.5])
def test_notice(part: float) -> None:
    """Part of a prop is dark, and later it is repaired."""
    usual = Usual()
    assert evening(usual) == []
    assert evening(usual, all=0.3) == []  # dimmed
    assert evening(usual) == []
    assert evening(usual, 2, p3=part) == ["3"]
    # It does not get used to it.
    assert evening(usual, 10, p3=part) == []
    assert usual.low["3"] == pytest.approx(part, abs=0.15)
    assert evening(usual) == []
    assert usual.low == {}


def test_little_to_go_by() -> None:
    """Without enough to compare with, there is nothing to tell."""
    usual = Usual()
    for amps in (500, 500, 500, *[100] * 20):
        assert usual.add("Snow", dict.fromkeys("123", amps)) == []
    for amps in (30, 30, 30, *[0] * 20):
        assert usual.add("Deck", dict.fromkeys("123456", amps)) == []
    for number in range(MAX_SONGS + 5):
        usual.add(f"Song {number}", {"1": 500})
    assert len(usual.songs) == MAX_SONGS
    assert "Snow" not in usual.songs


async def test_show(
    hass: HomeAssistant,
    fpp: FakeFpp,
    freezer,
    hass_ws_client,
    hass_storage,
    hass_admin_user,
    monkeypatch,
) -> None:
    """Learn from a player, tell on the card and before the show."""
    freezer.move_to(datetime(2026, 12, 26, 17, 0, tzinfo=ZONE))
    monkeypatch.setattr(wiring_module, "OUTPUT_DELAY", 0)
    fpp.restart_flag = 0
    names = ["Tree", "Arch", "Star", "Fence", "Roof", "Door"]
    outputs = [
        {"portNumber": index, "virtualStrings": [_string(name, 0, 50)]}
        for index, name in enumerate(names)
    ]
    fpp.strings = {"channelOutputs": [{"enabled": 1, "outputs": outputs}]}

    def draw(**parts: float) -> None:
        fpp.ports = [
            {
                "name": f"Port {port}",
                "enabled": True,
                "status": True,
                "ma": int(500 * parts.get(f"p{port}", 1)),
            }
            for port in PORTS
        ]

    draw()
    fpp.items = [song("Snow"), song("Deck"), song("Bells")]
    entry = await add(hass, fpp)
    status = entry.runtime_data.status
    usual = hass.data[DATA_USUAL]
    journal = hass.data[DATA_JOURNALS].get(entry)

    async def play(songs: int, seconds: int = 180) -> None:
        for number in range(songs):
            fpp.play_item(number % 3 + 1)
            fpp.elapsed = 0
            await status.async_refresh()
            await entry.runtime_data.hardware.async_refresh()
            for passed in range(0, seconds, 10):
                freezer.tick(10)
                status.async_set_updated_data(replace(status.data, elapsed=passed))
        fpp.idle()
        await status.async_refresh()

    await play(12)
    assert usual._known[entry.entry_id].songs["Snow.fseq"]["1"] == [500, 4]
    # Someone goes on to the next song: that is not all of it.
    draw(p2=0)
    await play(12, 120)
    assert usual._known[entry.entry_id].songs["Snow.fseq"]["1"][1] == 4
    # Turned off on the card
    await hass.data[DATA_WIRING].async_turn(entry, "2", None, False)
    draw(p2=0)
    await play(12)
    await hass.data[DATA_WIRING].async_turn(entry, "2", None, True)
    assert usual.low(entry) == {}

    draw(p2=0.5)
    await play(9)
    percent = usual.low(entry)["2"]
    assert 40 <= percent <= 50
    text = f"Port 2 of FPP (Arch) draws {percent}% less than usual"
    assert [item.text for item in journal.happenings if item.problem] == [text]

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.fpp_check_show_now"}, blocking=True
    )
    assert text in hass.states.get("sensor.fpp_show_check").attributes["notes"]
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["usual_currents"]["low"].keys() == {"2"}

    freezer.tick(61)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    again = UsualCurrents(hass)
    await again.async_load()
    assert again.low(entry) == {"2": percent}

    access = await hass.auth.async_create_refresh_token(hass_admin_user, "https://x")
    client = await hass_ws_client(hass, hass.auth.async_create_access_token(access))
    await client.send_json_auto_id({"type": "fpp/wiring"})
    assert (await client.receive_json())["success"]
    assert (await client.receive_json())["event"][0]["low"] == {"2": percent}
    await client.send_json_auto_id(
        {"type": "fpp/wiring/usual", "entry_id": entry.entry_id, "port": "2"}
    )
    messages: list[dict[str, Any]] = [await client.receive_json() for _ in range(2)]
    [event] = [item["event"] for item in messages if item["type"] == "event"]
    assert event[0]["low"] == {}
    await play(12)
    assert usual.low(entry) == {}

    # Another prop on this port
    outputs[2]["virtualStrings"] = [_string("Small star", 0, 10)]
    await entry.runtime_data.system.async_refresh()
    draw(p2=0.5, p3=0.2)
    await play(12)
    assert usual.low(entry) == {}

    draw(p2=0.1, p3=0.2)
    await play(9)
    assert usual.low(entry).keys() == {"2"}
    usual.async_start_season(entry)
    assert usual.low(entry) == {}
    await play(12)
    assert usual.low(entry) == {}

    await hass.config_entries.async_remove(entry.entry_id)
    assert usual.low(entry) == {}
