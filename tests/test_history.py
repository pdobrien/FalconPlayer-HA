"""What is left of the shows after the season."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.history import DATA_HISTORIES, MAX_SHOWS, Histories, History
from custom_components.fpp.journal import (
    DATA_JOURNALS,
    Happening,
    Journal,
    recall,
)

from .conftest import add
from .fake_fpp import FakeFpp, song
from .harness import async_fire_time_changed

ZONE = ZoneInfo("America/New_York")
DAY = 86400
PLAYER = "media_player.fpp"


def always(key: str, problems: Any) -> bool:
    return key in problems


def test_songs_and_seasons() -> None:
    """Files of the same song count together, and each season by itself."""
    history = History()
    history.play("Nothing.fseq", "Nothing", None)  # without a show
    history.request("Nothing", "Nothing", None)
    history.happened("Nothing", 1)
    assert not history.lasts({"a": "a"}, 1, always)
    history.begin(0, "Halloween")
    history.play("Monster.fseq", "Monster Mash", None)
    history.end(3600)
    start = 90 * DAY
    for evening in range(2):
        history.begin(start + evening * DAY, "Christmas")
        for file in ("Snow.fseq", "Snow short.fseq", "Snow.fseq", "Deck.fseq"):
            history.play(file, "Let It Snow" if "Snow" in file else "Deck", "Dean")
            history.play(file, "Let It Snow" if "Snow" in file else "Deck", "Dean")
        history.request("Deck", "Deck", "Dean")
        history.end(start + evening * DAY + 7200)
    now = start + 3 * DAY
    data = history.describe(now)
    assert [show["name"] for show in data["shows"]] == ["Christmas"] * 2 + ["Halloween"]
    assert data["shows"][0] == {
        "start": start + DAY,
        "end": start + DAY + 7200,
        "name": "Christmas",
        "songs": 4,
        "requests": 1,
        "problems": 0,
    }
    snow = {"title": "Let It Snow", "artist": "Dean", "count": 6, "requests": 0}
    assert data["season"] == {
        "since": start,
        "shows": 2,
        "seconds": 14400,
        "songs": 8,
        "requests": 2,
        "most": [snow, snow | {"title": "Deck", "count": 2, "requests": 2}],
    }
    assert history.details(0) == {
        "songs": [{"title": "Monster Mash", "artist": None, "count": 1, "requests": 0}],
        "problems": [],
    }
    assert history.details(1) is None
    assert History().describe(now)["season"]["since"] is None

    # Halloween is over, and Christmas is only a few weeks later.
    history.start_season(now)
    assert history.season == []
    assert history.describe(now)["season"]["since"] == now
    assert len(history.describe(now)["shows"]) == 3
    history.begin(now + 10, "Christmas")
    history.start_season(now + 20)  # during a show, which counts
    history.end(now + 3600)
    assert [show.start for show in history.season] == [now + 10]
    assert History.from_dict(history.as_dict()) == history
    history.shows.pop()
    history.reset = None

    # Somebody only tried something.
    history.begin(now, "Test")
    history.play("Try.fseq", "Try", None)
    history.end(now + 60)
    assert len(history.shows) == 3
    assert "Try" not in history.names

    for number in range(MAX_SHOWS + 5):
        history.begin(now + number * DAY, "Christmas")
    assert len(history.shows) == MAX_SHOWS
    assert "Monster" not in history.names


def test_problems() -> None:
    """The same problem is one line, with how often it was there."""
    history = History()
    history.begin(0, "Christmas")
    assert history.lasts({"wifi": "No Wi-Fi for 2 minutes"}, 10, always)
    assert not history.lasts({"wifi": "No Wi-Fi for 3 minutes"}, 20, always)
    assert history.lasts({}, 30, always)
    history.happened("Oops", 35)
    history.happened("Oops", 36)
    assert history.lasts({"wifi": "No Wi-Fi for 1 minutes"}, 40, always)
    history.end(200)
    assert history.details(0)["problems"] == [
        {"text": "No Wi-Fi for 2 minutes", "at": 10, "until": 200, "count": 2},
        {"text": "Oops", "at": 35, "until": 36, "count": 2},
    ]


def test_begins_with_the_logs() -> None:
    """What the logs still know is not lost."""
    lines = [
        (0, "Playing Bells"),  # from a show that began before
        (1000, "Show started: Christmas"),
        (1000, "Playing Let It Snow by Dean"),
        (1200, "Playing Step by Step"),
        (1300, "!Garage cannot be reached"),
        (1400, "No longer: Garage cannot be reached"),
        (1500, "Playing Let It Snow by Dean"),
        (2000, "Show ended"),
        # This one lost its power.
        (90000, "Show started"),
        (90000, "Playing Step by Step"),
        (90600, "Playing Let It Snow by Dean"),
        (180000, "Show started: Christmas"),
        (180000, "Playing Step by Step"),
    ]
    journal = Journal(
        [
            Happening(at, at, "", "fpp", text[0] == "!", text.removeprefix("!"))
            for at, text in lines
        ]
        + [Happening(1250, 1280, "FPP", "fpp", True, "Skipping frames", 3)],
        running=True,
    )
    history = recall(journal)
    assert [(show.start, show.end) for show in history.shows] == [
        (1000, 2000),
        (90000, 90600),
        (180000, None),
    ]
    assert [
        (item["text"], item["at"], item["until"], item["count"])
        for item in history.details(1000)["problems"]
    ] == [
        ("FPP: Skipping frames", 1250, 1280, 3),
        ("Garage cannot be reached", 1300, 1400, 1),
    ]
    # Later, the names are known, and then these are the same songs.
    history.play("Snow.fseq", "Let It Snow", "Dean")
    history.play("Steps.fseq", "Step by Step", None)
    most = history.describe(180100)["season"]["most"]
    assert [(item["title"], item["artist"], item["count"]) for item in most] == [
        ("Let It Snow", "Dean", 4),
        ("Step by Step", None, 4),
    ]
    journal.running = False
    assert len(recall(journal).shows) == 2  # it was too short


async def test_evening(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    freezer,
    hass_storage: dict[str, Any],
    hass_ws_client,
    hass_admin_user,
) -> None:
    """A show, as the card gets it."""
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to(datetime(2026, 12, 26, 17, 0, tzinfo=ZONE))
    fpp.tags = {"Snow.mp3": {"title": "Let It Snow", "artist": "Dean"}}
    fpp.items = [song("Snow"), song("Deck")]
    entry = await add(hass, fpp)
    garage = await add(hass, second)
    histories, journals = hass.data[DATA_HISTORIES], hass.data[DATA_JOURNALS]

    async def wait(seconds: int) -> None:
        for _ in range(seconds // 15):
            freezer.tick(15)
            for item in (entry, garage):
                await item.runtime_data.status.async_refresh()
            async_fire_time_changed(hass)
            await hass.async_block_till_done(wait_background_tasks=True)

    access = await hass.auth.async_create_refresh_token(hass_admin_user, "https://x")

    def token() -> str:
        return hass.auth.async_create_access_token(access)

    client = await hass_ws_client(hass, token())
    await client.send_json_auto_id({"type": "fpp/history", "entity_id": PLAYER})
    assert (await client.receive_json())["success"]
    assert (await client.receive_json())["event"]["shows"] == []
    fpp.play_item(1)
    second.state, second.sequence = "playing", "Snow.fseq"
    await wait(60)
    show = (await client.receive_json())["event"]["shows"][0]
    assert show["name"] == "Christmas Show"
    assert show["end"] is None

    # A restart of Home Assistant is no new song.
    await hass.config_entries.async_reload(entry.entry_id)
    await wait(30)
    second.off, second.sequence = True, "Deck.fseq"
    fpp.play_item(2)
    await wait(120)
    second.off = False
    await wait(60)
    journals.async_add(entry, "fpp", True, "Something else")
    fpp.play_item(1)
    second.sequence = "Snow.fseq"
    await wait(60)
    fpp.idle()
    await wait(120)
    history = histories.get(entry)
    [show] = history.shows
    assert show.end is not None
    assert show.songs == {"Snow": 2, "Deck": 1}
    await client.close()

    client = await hass_ws_client(hass, token())
    await client.send_json_auto_id(
        {"type": "fpp/history/show", "entity_id": PLAYER, "start": show.start}
    )
    result = (await client.receive_json())["result"]
    assert [(item["title"], item["count"]) for item in result["songs"]] == [
        ("Let It Snow", 2),
        ("Deck", 1),
    ]
    assert [item["text"] for item in result["problems"]] == [
        "Garage cannot be reached",
        "Something else",
    ]
    assert result["problems"][0]["until"] > result["problems"][0]["at"]
    await client.close()

    # A new season, from the card
    client = await hass_ws_client(hass, token())
    await client.send_json_auto_id(
        {"type": "fpp/history/start_season", "entity_id": PLAYER}
    )
    assert (await client.receive_json())["success"]
    assert history.season == []
    assert len(history.shows) == 1
    hass_admin_user.groups = []
    hass_admin_user.mock_policy({"entities": True})
    await client.send_json_auto_id(
        {"type": "fpp/history/start_season", "entity_id": PLAYER}
    )
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
    await client.close()

    freezer.tick(61)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    again = Histories(hass)
    assert await again.async_load()
    assert again.get(entry).as_dict() == history.as_dict()
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["shows"] == 1

    # The power goes off in the middle of the next one.
    freezer.tick(DAY)
    fpp.play_item(1)
    await wait(300)
    seen = journals.get(entry).seen
    fpp.off = True
    await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(DAY / 2)
    client = await hass_ws_client(hass, token())
    await client.send_json_auto_id({"type": "fpp/history", "entity_id": PLAYER})
    assert (await client.receive_json())["success"]
    shows = (await client.receive_json())["event"]["shows"]
    assert len(shows) == 2
    assert shows[0]["end"] == seen
    await client.close()

    await hass.config_entries.async_remove(entry.entry_id)
    assert histories.get(entry).shows == []


async def test_first_time(hass: HomeAssistant, fpp: FakeFpp, hass_storage) -> None:
    """The first start reads the logs."""
    now = dt_util.utcnow().timestamp()
    lines = [(5000, "Show started: Christmas"), (5000, "Playing Snow")]
    journal = Journal(started=now - 5000, seen=now - 4000)
    for ago, text in [*lines, (4000, "Show ended")]:
        journal.add(Happening(now - ago, now - ago, "", "fpp", False, text))
    hass_storage["fpp.logs"] = {
        "version": 1,
        "key": "fpp.logs",
        "data": {"player": journal.as_dict()},
    }
    entry = await add(hass, fpp, entry_id="player")
    [show] = hass.data[DATA_HISTORIES].get(entry).shows
    assert (show.end, show.songs) == (now - 4000, {"Snow": 1})
