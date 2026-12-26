"""What a show plays next, when it ends, and whether remotes follow."""

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from .conftest import add
from .fake_fpp import FakeFpp, song
from .harness import async_fire_time_changed

NEXT = "sensor.fpp_next_item"
STEP = "binary_sensor.garage_out_of_step"


async def update(hass: HomeAssistant, *entries) -> None:
    """Have the controllers asked again."""
    for entry in entries:
        await entry.runtime_data.status.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)


def state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


@pytest.fixture
async def show(hass: HomeAssistant, fpp: FakeFpp):
    """A playlist of three songs and more."""
    fpp.items = [
        song("Deck"),
        {"type": "command", "enabled": 1, "command": "All Lights Off"},
        song("Off", enabled=0),
        song("Once", playOnce=1, playCount=1),
        song("Bells"),
        song("Snow"),
    ]
    fpp.tags = {"Bells.mp3": {"TITLE": "Carol of the Bells", "artist": "Lindsey"}}
    fpp.repeat = 1
    fpp.play_item(1)
    return await add(hass, fpp)


async def test_next_item(hass: HomeAssistant, fpp: FakeFpp, show) -> None:
    # Not the command, nor what is switched off or has had its turn
    assert state(hass, NEXT) == "Carol of the Bells"
    assert hass.states.get(NEXT).attributes["artist"] == "Lindsey"

    fpp.play_item(5)
    await update(hass, show)
    player = hass.states.get("media_player.fpp")
    assert player.attributes["media_title"] == "Carol of the Bells"
    assert player.attributes["media_artist"] == "Lindsey"
    assert state(hass, NEXT) == "Snow"

    # The last one: from the top again, unless FPP shuffles first
    fpp.play_item(6)
    await update(hass, show)
    assert state(hass, NEXT) == "Deck"
    fpp.playlist_config = {"random": 2}
    fpp.play_item(5)
    await update(hass, show)
    fpp.play_item(6)
    await update(hass, show)
    assert state(hass, NEXT) == "unknown"
    # Without repeating, the lead-out comes next.
    fpp.repeat = 0
    fpp.lead_out = [song("Bye")]
    fpp.play_item(5)
    await update(hass, show)
    fpp.play_item(6)
    await update(hass, show)
    assert state(hass, NEXT) == "Bye"

    fpp.idle()
    await update(hass, show)
    assert state(hass, NEXT) == "unknown"


async def test_requests(hass: HomeAssistant, fpp: FakeFpp, show) -> None:
    """The controller has a show to run, so ask no more than needed."""

    def count(text: str) -> int:
        return sum(text in path for _, path in fpp.requests)

    assert count("media/") == 5  # one for each song
    for _ in range(3):
        fpp.elapsed += 10
        await update(hass, show)
    assert count("playlist/config") == 1
    assert count("media/") == 5
    fpp.play_item(5)
    await update(hass, show)
    assert count("playlist/config") == 2
    assert count("media/") == 5


async def test_playlist_moved_on(hass: HomeAssistant, fpp: FakeFpp, show) -> None:
    """The playlist may be a song further than the status said."""
    fpp.play_item(5)
    items, fpp.items = fpp.items, [song("Other")] * 6
    await update(hass, show)
    assert state(hass, NEXT) == "unknown"
    fpp.items = items
    await update(hass, show)
    assert state(hass, NEXT) == "Snow"


async def test_show_end(hass: HomeAssistant, fpp: FakeFpp, show) -> None:
    end = "sensor.fpp_scheduled_end"
    assert state(hass, end) == "unknown"
    # Time for one more song
    at = dt_util.utcnow().replace(microsecond=0) + timedelta(seconds=300)
    fpp.show_end = int(at.timestamp())
    await update(hass, show)
    assert state(hass, end) == at.isoformat()
    assert state(hass, NEXT) == "Carol of the Bells"
    fpp.show_end -= 200
    await update(hass, show)
    assert state(hass, NEXT) == "unknown"
    # This way of stopping finishes the loop.
    fpp.stop_type = 2
    await update(hass, show)
    assert state(hass, NEXT) == "Carol of the Bells"


async def test_queue(hass: HomeAssistant, fpp: FakeFpp, show, hass_ws_client) -> None:
    client = await hass_ws_client(hass)

    async def queue() -> dict[str, Any] | None:
        await client.send_json_auto_id(
            {"type": "fpp/queue", "entity_id": "media_player.fpp"}
        )
        return (await client.receive_json())["result"]

    result = await queue()
    assert [item["title"] for item in result["items"]] == [
        "Deck",
        "Carol of the Bells",
        "Snow",
    ]
    assert [item["current"] for item in result["items"]] == [True, False, False]
    assert result["items"][1] == {
        "title": "Carol of the Bells",
        "artist": "Lindsey",
        "duration": 180,
        "current": False,
        "coming": True,
    }
    assert result["next"] == "Carol of the Bells"
    assert (result["shuffles"], result["ending"]) == (False, False)
    assert (result["resumes"], result["pending"]) == (None, False)

    # A request of a visitor goes in between.
    fpp.parents = ["Christmas Show"]
    fpp.items, fpp.repeat = [song("Wish")], 0
    fpp.play_item(1)
    await update(hass, show)
    result = await queue()
    assert (result["next"], result["resumes"]) == (None, "Christmas Show")

    fpp.idle()
    await update(hass, show)
    assert await queue() is None


async def test_shows(hass: HomeAssistant, fpp: FakeFpp) -> None:
    start = dt_util.utcnow().replace(microsecond=0) + timedelta(hours=1)
    fpp.shows = [
        (name, int(at.timestamp()), int((at + timedelta(hours=length)).timestamp()))
        for name, at, length in (
            ("Christmas", start, 4),
            ("Countdown.fseq", start + timedelta(days=1), 0),
            ("Christmas", start + timedelta(days=9), 4),
        )
    ]
    await add(hass, fpp)
    calendar = hass.states.get("calendar.fpp_shows")
    assert calendar.state == "off"
    assert calendar.attributes["message"] == "Christmas"
    result = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": "calendar.fpp_shows", "duration": {"days": 7}},
        blocking=True,
        return_response=True,
    )
    events = result["calendar.fpp_shows"]["events"]
    assert [event["summary"] for event in events] == ["Christmas", "Countdown"]
    assert dt_util.parse_datetime(events[0]["start"]) == start


async def test_out_of_step(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    freezer: FrozenDateTimeFactory,
) -> None:
    remote = await add(hass, second)
    assert state(hass, STEP) == "unknown"  # no player yet
    player = await add(hass, fpp)

    async def wait(seconds: int) -> str:
        for _ in range(seconds // 10):
            freezer.tick(10)
            async_fire_time_changed(hass)
            await hass.async_block_till_done(wait_background_tasks=True)
        await update(hass, player, remote)
        return state(hass, STEP)

    assert await wait(10) == "off"
    fpp.items = [song("Deck"), song("Bells")]
    fpp.play_item(1)
    assert await wait(20) == "off"  # it may still be about to follow
    assert await wait(30) == "on"
    attributes = hass.states.get(STEP).attributes
    assert (attributes["expected"], attributes["actual"]) == ("Deck", None)

    # It does not come and go with each song.
    fpp.play_item(2)
    assert await wait(20) == "on"
    assert hass.states.get(STEP).attributes["expected"] == "Bells"
    second.play("", "")
    second.sequence = "Bells.fseq"
    assert await wait(10) == "off"

    # Songs that change at slightly different times are fine.
    for index, name in ((1, "Deck"), (2, "Bells"), (1, "Deck")):
        fpp.play_item(index)
        assert await wait(10) == "off"
        second.sequence = f"{name}.fseq"
        assert await wait(10) == "off"

    # Another sequence than the player
    second.sequence = "Old.fseq"
    assert await wait(50) == "on"
    assert hass.states.get(STEP).attributes["actual"] == "Old"
    fpp.idle()
    assert await wait(20) == "off"

    # A player that keeps it to itself
    fpp.multisync = False
    fpp.play_item(1)
    assert await wait(50) == "unknown"
    assert hass.states.get("binary_sensor.fpp_out_of_step") is None


async def test_library(hass: HomeAssistant, fpp: FakeFpp, hass_ws_client) -> None:
    await add(hass, fpp)
    client = await hass_ws_client(hass)

    async def library() -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": "fpp/library", "entity_id": "media_player.fpp"}
        )
        return (await client.receive_json())["result"]

    assert await library() == {
        "playlists": [
            {"name": "Christmas Show", "items": 1},
            {"name": "Halloween", "items": 2},
        ],
        "sequences": [
            {"name": "Carol of the Bells.fseq", "length": 166.1},
            {"name": "Wizards.fseq", "length": None},
        ],
        "pending": False,
    }
    await hass.services.async_call(
        "fpp",
        "start_playlist",
        {
            "entity_id": "media_player.fpp",
            "playlist": "Carol of the Bells.fseq",
            "repeat": True,
        },
        blocking=True,
    )
    assert fpp.calls[-1] == (
        "Start Playlist",
        ["Carol of the Bells.fseq", "true", "false", "false"],
    )
