"""Songs with a variable bitrate."""

from datetime import timedelta
import time
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import bitrate as module
from custom_components.fpp.bitrate import DATA_BITRATES, async_read, is_variable
from custom_components.fpp.check import DATA_CHECKS
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import async_fire_time_changed


def frame(index: int, start: bytes = b"") -> bytes:
    """Return a frame of MPEG 1 layer 3 at 44.1 kHz, stereo."""
    kbits = module.BITRATES[True][index]
    head = bytes((0xFF, 0xFB, index << 4, 0))
    return (head + bytes(32) + start).ljust(144000 * kbits // 44100, b"\0")


def lame(method: int) -> bytes:
    return b"Xing" + (1).to_bytes(4, "big") + bytes(4) + b"LAME3.100" + bytes([method])


def notes(size: int) -> bytes:
    """Return what programs write in front of the music, such as a picture."""
    return b"ID3\3\0\0" + bytes(size >> 7 * n & 127 for n in (3, 2, 1, 0)) + bytes(size)


SAME = frame(11) * 300
MIXED = (frame(9) + frame(11) + frame(13)) * 100


@pytest.mark.parametrize(
    ("data", "variable"),
    [
        (SAME, False),
        (MIXED, True),
        (frame(9, b"Info") + SAME, False),
        # Each says so itself, whatever the next frames look like.
        (frame(9, lame(4)) + SAME, True),
        (frame(9, lame(2)) + SAME, True),
        (frame(9, lame(1)) + SAME, False),
        (frame(9, b"VBRI") + SAME, True),
        # Another program, which does not say how
        (frame(9, b"Xing") + MIXED, True),
        (frame(9, b"Xing") + SAME, False),
        # Junk in front, nothing at all, and too little to tell
        (b"\xff\xfb junk" + MIXED, True),
        (b"", None),
        (b"RIFF" * 5000, None),
        (frame(9) * 5, None),
    ],
)
def test_kinds(data: bytes, variable: bool | None) -> None:
    """The first frames tell it."""
    assert is_variable(data) is variable


@pytest.mark.parametrize("ranged", [True, False])
@pytest.mark.parametrize("size", [0, 300, 300_000])
async def test_reading(
    hass: HomeAssistant, fpp: FakeFpp, ranged: bool, size: int
) -> None:
    """The notes can be longer than what it reads at once. Older FPPs send it all."""
    fpp.ranged = ranged
    fpp.music = {"A song & more.mp3": (notes(size) if size else b"") + MIXED}
    client = (await add(hass, fpp)).runtime_data.client
    assert await async_read(client, "A song & more.mp3") is True
    if ranged:
        assert sum(count for _, count in fpp.read) < 75_000


@pytest.fixture
def show(fpp: FakeFpp) -> FakeFpp:
    """A player with a show tonight and three songs in it."""
    soon = int(time.time()) + 7200
    fpp.playlists = ["Christmas", "Old"]
    fpp.shows = [("Christmas", soon, soon + 3600)]
    fpp.media = {
        "Christmas": ["Mixed.mp3", "Same.mp3", "Other.mp3", "Film.mp4"],
        "Old": ["Old.mp3"],
    }
    fpp.music = {
        "Mixed.mp3": notes(300) + MIXED,
        "Other.mp3": MIXED,
        "Same.mp3": SAME,
        "Old.mp3": MIXED,
    }
    return fpp


async def look(hass: HomeAssistant, freezer: Any, minutes: int = 61) -> None:
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_look(
    hass: HomeAssistant, show: FakeFpp, hass_ws_client, freezer, monkeypatch
) -> None:
    """Only the songs of the next shows count, and each file is read once."""
    monkeypatch.setattr(module, "PAUSE", 0)
    entry = await add(hass, show)
    store = hass.data[DATA_BITRATES]
    assert store.async_variable(entry) == []
    await look(hass, freezer, 2)
    assert store.async_variable(entry) == ["Mixed.mp3", "Other.mp3"]
    assert {name for name, _ in show.read} == {"Mixed.mp3", "Other.mp3", "Same.mp3"}
    checks = hass.data[DATA_CHECKS]
    await checks.async_check_now(entry, True)
    assert (
        "Songs with a variable bitrate, so the lights may not match the music: "
        "Mixed, Other" in checks.get(entry).notes
    )
    await hass.async_block_till_done()

    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "fpp/power"})
    assert (await client.receive_json())["success"]
    ((device, now),) = (await client.receive_json())["event"].items()
    assert now["songs"] == ["Mixed.mp3", "Other.mp3"]
    ask = {"type": "fpp/song/leave", "device_id": device, "name": "Other.mp3"}
    await client.send_json_auto_id(ask)
    answer = await client.receive_json()
    assert answer["event"][device]["songs"] == ["Mixed.mp3"]
    assert (await client.receive_json())["success"]
    found = await async_get_config_entry_diagnostics(hass, entry)
    assert found["bitrates"] == {
        "songs": 3,
        "variable": 2,
        "constant": 1,
        "not_known": 0,
        "left_alone": 1,
    }

    # Someone converts one, and puts a new file in the place of the other.
    show.read.clear()
    show.music["Mixed.mp3"] = SAME
    await look(hass, freezer)
    assert {name for name, _ in show.read} == {"Mixed.mp3"}
    assert store.async_variable(entry) == []
    show.music["Other.mp3"] = MIXED + MIXED
    await look(hass, freezer)
    assert store.async_variable(entry) == ["Other.mp3"]
    # It is gone.
    del show.music["Other.mp3"]
    await look(hass, freezer)
    assert store.async_variable(entry) == []


async def test_not_during_a_show(
    hass: HomeAssistant, show: FakeFpp, freezer, monkeypatch
) -> None:
    """The controller has better things to do then."""
    monkeypatch.setattr(module, "PAUSE", 0)
    show.play("Christmas")
    await add(hass, show)
    await look(hass, freezer, 2)
    await look(hass, freezer)
    assert not show.read
