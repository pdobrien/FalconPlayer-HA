"""Announcements between the songs."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import datetime, timedelta
import time
from typing import Any

from aiohttp import web
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
import pytest

from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.favorites import DATA_FAVORITES
from custom_components.fpp.history import DATA_HISTORIES
from custom_components.fpp.psa import DATA_ANNOUNCERS

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import MockConfigEntry, async_fire_time_changed
from .test_plugins import listener

PLAYER = "media_player.fpp"
NEXT, NOW = "Insert Playlist After Current", "Insert Playlist Immediate"
TUNE, KIDS = "Tune In.fseq", "Thanks"
PSAS = [{"file": TUNE, "name": "Tune to 88.1"}, {"file": KIDS, "name": "Thank you"}]


@dataclass
class Item:
    """Something that plays."""

    playlist: str
    sequence: str
    length: int
    index: int = 1
    at: int = 0
    begun: bool = False


class Stage(FakeFpp):
    """An FPP that really plays, second by second.

    As in Playlist.cpp: it remembers one thing to play after the current item, the
    last one wins, and it goes on with what was interrupted when nothing else comes.
    """

    def begin(self, songs: list[str], length: int = 60) -> None:
        self.songs, self.long = songs, length
        self.stack: list[Item] = []
        self.slot: str | None = None
        self.visitors: list[str] = []
        self.played: list[str] = []
        self.push(Item("Show", f"{songs[0]}.fseq", length))

    def push(self, item: Item) -> None:
        self.stack.append(item)
        self.reach()

    def reach(self) -> None:
        """Begin what is on top, or go on with it."""
        if self.stack:
            item = self.stack[-1]
            self.played.append(item.sequence + (" goes on" if item.begun else ""))
            item.begun = True
        self.show()

    def show(self) -> None:
        if not self.stack:
            self.idle()
            return
        item = self.stack[-1]
        self.state, self.status_code = "playing", 1
        self.playlist, self.sequence, self.song = item.playlist, item.sequence, ""
        self.index, self.elapsed, self.length = item.index, item.at, item.length

    def insert(self, name: str) -> Item:
        sequence = "Thank you.fseq" if name == KIDS else name
        return Item(name, sequence, 60 if name.startswith("Request") else 20)

    def go(self) -> None:
        """Let a second pass."""
        if not self.stack or self.state == "paused":
            return
        item = self.stack[-1]
        item.at += 1
        if item.length - item.at == 3 and self.visitors:
            self.slot = f"{self.visitors.pop(0)}.fseq"
        if item.at >= item.length:
            self.stack.pop()
            if item.playlist == "Show":
                index = item.index % len(self.songs)
                follows = Item(
                    "Show", f"{self.songs[index]}.fseq", self.long, index + 1
                )
                self.stack.append(follows)
            if self.slot:
                name, self.slot = self.slot, None
                self.push(self.insert(name))
                return
            self.reach()
        self.show()

    def _command(self, body: dict[str, Any]) -> web.Response:
        name, args = body["command"], body["args"]
        if name in (NEXT, NOW):
            self.calls.append((name, args))
            if not self.stack or name == NOW:
                self.slot = None
                self.push(self.insert(args[0]))
            else:
                self.slot = args[0]
            return web.Response(text="Playlist Inserted")
        return super()._command(body)


@pytest.fixture
async def fpp() -> AsyncGenerator[Stage]:
    stage = Stage()
    await stage.start()
    yield stage
    await stage.stop()


class Show:
    """A player with PSAs, and the time that passes."""

    def __init__(self, hass: HomeAssistant, fpp: Stage, freezer: Any) -> None:
        self.hass, self.fpp, self.freezer = hass, fpp, freezer
        self.second = 0
        self.entry: MockConfigEntry = None

    async def begin(self, *songs: str, **more: Any) -> None:
        self.fpp.playlists.append(KIDS)
        self.fpp.sequences += ["Tune In", *songs]
        self.fpp.begin(list(songs), **more)
        self.entry = await add(self.hass, self.fpp, options={"psas": PSAS})

    async def wait(self, seconds: int) -> None:
        """Look every 10 seconds, as it is without MQTT."""
        for _ in range(seconds):
            self.second += 1
            self.freezer.tick(timedelta(seconds=1))
            self.fpp.go()
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done(wait_background_tasks=True)
            if self.second % 10 == 0:
                await self.entry.runtime_data.status.async_refresh()
                await self.hass.async_block_till_done(wait_background_tasks=True)

    async def play(self, name: str, when: str = "after_song") -> None:
        await self.hass.services.async_call(
            "fpp",
            "play_psa",
            {"entity_id": PLAYER, "name": name, "when": when},
            blocking=True,
        )
        await self.hass.async_block_till_done(wait_background_tasks=True)

    @property
    def waiting(self) -> list[str]:
        return self.hass.data[DATA_ANNOUNCERS].get(self.entry).waiting

    @property
    def inserted(self) -> list[tuple[str, str]]:
        return [(name, args[0]) for name, args in self.fpp.calls if "Insert" in name]


@pytest.fixture
def show(hass: HomeAssistant, fpp: Stage, freezer) -> Show:
    freezer.move_to(datetime(2026, 12, 26, 23, 0, 0))
    return Show(hass, fpp, freezer)


async def test_after_song(show: Show, hass: HomeAssistant) -> None:
    await show.begin("One", "Two", "Three")
    await show.wait(15)
    await show.play("tune to 88.1")
    await show.play("Thank you")
    await show.play("Tune to 88.1")  # Once is enough.
    assert show.waiting == [TUNE, KIDS] and not show.inserted
    await show.wait(30)
    assert not show.inserted  # Not too early, so that it can be taken back
    await show.wait(10)
    assert show.inserted == [(NEXT, TUNE)]
    await show.wait(150)
    assert (
        show.fpp.played[:6]
        == [
            *("One.fseq", TUNE, "Thank you.fseq", "Two.fseq", "Three.fseq", "One.fseq")
        ][: len(show.fpp.played)]
    )
    assert show.inserted == [(NEXT, TUNE), (NEXT, KIDS)]
    assert show.waiting == []
    # They are no songs.
    (evening,) = hass.data[DATA_HISTORIES].get(show.entry).shows
    assert evening.songs == {"One": 1, "Two": 1, "Three": 1}


async def test_title(show: Show, hass: HomeAssistant) -> None:
    await show.begin("One", "Two")
    await show.play("Tune In", "now")
    assert show.inserted == [(NOW, TUNE)]
    await show.wait(1)
    await show.entry.runtime_data.status.async_refresh()
    assert hass.states.get(PLAYER).attributes["media_title"] == "Tune to 88.1"
    await show.play("Thank you", "now")  # A playlist with something inside
    await show.wait(1)
    await show.entry.runtime_data.status.async_refresh()
    assert hass.states.get(PLAYER).attributes["media_title"] == "Thank you"
    await show.wait(19)
    await show.wait(25)
    assert show.fpp.played == [
        *("One.fseq", TUNE, "Thank you.fseq"),
        *("Tune In.fseq goes on", "One.fseq goes on"),
    ]
    (evening,) = hass.data[DATA_HISTORIES].get(show.entry).shows
    assert evening.songs == {"One": 1}


async def test_visitors_choose(show: Show) -> None:
    """Remote Falcon puts its song where the PSA was."""
    show.fpp.listener, show.fpp.plugins = listener(), ["remote-falcon"]
    await show.begin("One", "Two", "Three")
    show.fpp.visitors = ["Request A"]
    await show.play("Tune to 88.1")
    await show.wait(75)
    # The song of the visitor is not lost, and not told twice.
    assert show.inserted == [(NEXT, TUNE), (NOW, TUNE)]
    assert show.waiting == []
    await show.wait(75)
    assert show.fpp.played == [
        "One.fseq",
        "Request A.fseq",
        TUNE,
        "Request A.fseq goes on",
        "Two.fseq",
    ]


@pytest.mark.parametrize("when", ["now", "after_song"])
async def test_in_the_last_seconds(show: Show, when: str) -> None:
    """A visitor's song may be in FPP already. It must not get lost."""
    show.fpp.listener, show.fpp.plugins = listener(), ["remote-falcon"]
    await show.begin("One", "Two")
    show.fpp.visitors = ["Request A"]
    await show.wait(58)
    assert show.fpp.slot == "Request A.fseq"
    await show.play("Tune to 88.1", when)
    assert show.fpp.slot == "Request A.fseq" and show.waiting == [TUNE]
    await show.wait(100)
    assert show.fpp.played[:4] == [
        "One.fseq",
        "Request A.fseq",
        TUNE,
        "Request A.fseq goes on",
    ]
    assert show.waiting == []


async def test_nothing_plays(show: Show, hass: HomeAssistant) -> None:
    await show.begin("One", "Two")
    await show.play("Tune to 88.1")
    # The show is over before the song is.
    show.fpp.stack.clear()
    show.fpp.show()
    await show.wait(12)
    assert show.waiting == [TUNE]
    await show.wait(25)
    assert show.waiting == [] and not show.inserted
    # Then it plays at once.
    await show.play("Thank you")
    assert show.inserted == [(NOW, KIDS)]
    with pytest.raises(ServiceValidationError, match="Nothing"):
        await show.play("Nothing")
    show.fpp.state, show.fpp.status_code = "stopping gracefully", 2
    with pytest.raises(ServiceValidationError, match="ends before"):
        await show.play("Tune to 88.1")


async def test_remote(show: Show, second: FakeFpp, hass: HomeAssistant) -> None:
    await show.begin("One")
    await add(hass, second)
    with pytest.raises(ServiceValidationError, match="only work on the player"):
        await hass.services.async_call(
            "fpp",
            "play_psa",
            {"entity_id": "media_player.garage", "name": "Wizards"},
            blocking=True,
        )


async def test_paused_and_reloaded(show: Show, hass: HomeAssistant) -> None:
    await show.begin("One", "Two")
    await show.wait(20)
    await show.play("Tune to 88.1")
    show.fpp.state, show.fpp.status_code = "paused", 5
    await show.wait(120)
    assert show.waiting == [TUNE] and not show.inserted
    # It also goes on after a change of the settings.
    assert await hass.config_entries.async_reload(show.entry.entry_id)
    await hass.async_block_till_done()
    show.fpp.state, show.fpp.status_code = "playing", 1
    await show.wait(55)
    assert show.inserted == [(NEXT, TUNE)] and not show.waiting
    assert show.fpp.played == ["One.fseq", TUNE]


async def test_requests_do_not_count(show: Show, hass: HomeAssistant) -> None:
    """Remote Falcon can play the same PSAs by itself."""
    show.fpp.listener, show.fpp.plugins = listener(), ["remote-falcon"]
    await show.begin("One", "Two")
    plugins = show.entry.runtime_data.plugins
    at = int(time.time())
    for name in ("One", "Tune In", "Two"):
        at += 10
        show.fpp.listener = listener(
            lastInsert={"at": at, "ok": True, "sequence": name}
        )
        await plugins.async_refresh()
    found = hass.data[DATA_FAVORITES].get(show.entry)
    assert dict(found.season) == {"One": 1, "Two": 1}


async def test_card(show: Show, hass: HomeAssistant, hass_ws_client) -> None:
    await show.begin("One", "Two")
    client = await hass_ws_client(hass)
    count = 0
    last: dict[str, Any] = {}

    async def ask(kind: str, **data: Any) -> dict[str, Any]:
        nonlocal count
        count += 1
        await client.send_json(
            {"id": count, "type": f"fpp/{kind}", "entity_id": PLAYER, **data}
        )
        while (answer := await client.receive_json())["type"] == "event":
            last.update(answer["event"])
        return answer

    async def catch_up() -> dict[str, Any]:
        await ask("psa/cancel", file="x")
        return last

    assert (await ask("psa"))["success"]
    await catch_up()
    assert last == {
        "psas": [item | {"missing": False, "source": None} for item in PSAS],
        "waiting": [],
        "sent": False,
        "playing": None,
        "online": True,
        "remote_falcon": None,
        "voice": None,
        "plan": last["plan"],
    }
    assert not any(last["plan"].pop("voice").values())
    assert not any(last["plan"].values())
    assert (await ask("psa/play", file=TUNE, when="after_song"))["success"]
    assert (await catch_up())["waiting"] == [TUNE]
    assert (await ask("psa/cancel", file=TUNE))["result"] == {"done": True}
    assert (await catch_up())["waiting"] == []
    assert (await ask("psa/play", file=TUNE, when="after_song"))["success"]
    await show.wait(52)
    assert (await catch_up())["sent"]
    assert (await ask("psa/cancel", file=TUNE))["result"] == {"done": False}
    await show.wait(12)
    assert (await catch_up())["playing"] == TUNE

    more = [{"file": "Gone.fseq", "name": " Old "}, PSAS[1]]
    assert (await ask("psa/choose", psas=more))["success"]
    await catch_up()
    assert last["psas"] == [
        {"file": "Gone.fseq", "name": "Old", "missing": True, "source": None},
        PSAS[1] | {"missing": False, "source": None},
    ]
    assert not (await ask("psa/choose", psas=[PSAS[1], PSAS[1]]))["success"]
    assert "Thank you" not in str(
        (await async_get_config_entry_diagnostics(hass, show.entry))["entry"]
    )
    assert (await ask("psa/choose", psas=[]))["success"]
    assert "psas" not in show.entry.options
    # Remote Falcon does not bring them back.
    assert show.entry.options["psas_left_out"] == [TUNE, "Gone.fseq", KIDS]
    assert (await ask("psa/choose", psas=PSAS))["success"]
    assert show.entry.options["psas_left_out"] == ["Gone.fseq"]
