"""Announcements over the music, by the plugin Announcement Assistant."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from aiohttp import web
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import voice
from custom_components.fpp.journal import DATA_JOURNALS
from custom_components.fpp.voice import DATA_VOICES

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import MockConfigEntry, async_fire_time_changed

PLAYER = "media_player.fpp"
PLAY, STOP = "Announcement Assistant - Play", "Stop Media Slot"
MUSIC = "/home/fpp/media/music/"


def button(label: str, file: str, **more: Any) -> dict[str, Any]:
    return {"label": label, "file": file and MUSIC + file, "duck": "25%", **more}


class Player(FakeFpp):
    """An FPP with the plugin, as it was seen with version 1.1.5."""

    seconds = 0.0
    begun: float | None = None
    answers = True
    silent = False

    def set_up(self) -> None:
        self.plugins = ["fpp-AnnouncementAssistant"]
        self.extra_commands = [PLAY, STOP]
        self.recordings = {"Tune.wav": 8, "Drive.mp3": 5.04}
        self.announcements = {
            "behavior": "ignore",
            "cooldown": 3,
            "buttons": [
                button("Tune to", "Tune.wav"),
                button("Driveway", "Drive.mp3", interrupt=True),
                button("Announcement 3", ""),
                button("Gone", "gone.mp3"),
                button("", "talks/Hello.mp3"),
            ],
        }

    def _command(self, body: dict[str, Any]) -> web.Response:
        if body["command"] == PLAY:
            wanted = self.announcements["buttons"][int(body["args"][0])]
            file = wanted["file"]
            soon = (
                not wanted.get("interrupt")
                and self.begun is not None
                and self.seconds - self.begun < 3
            )
            if self.overlaid is not None and not soon and not self.silent:
                self.overlaid.append(file)
            self.begun = self.seconds
        elif body["command"] == STOP:
            del self.overlaid[int(body["args"][0]) - 2]
        answer = super()._command(body)
        return answer if self.answers else web.Response(status=500, text="no answer")


@pytest.fixture
async def fpp(monkeypatch: pytest.MonkeyPatch, freezer):
    player = Player()
    player.set_up()
    await player.start()

    async def pause(seconds: float) -> None:
        player.seconds += seconds
        freezer.tick(timedelta(seconds=seconds))

    monkeypatch.setattr(voice, "_pause", pause)
    yield player
    await player.stop()


async def play(hass: HomeAssistant, name: str) -> None:
    await hass.services.async_call(
        "fpp", "play_announcement", {"entity_id": PLAYER, "name": name}, blocking=True
    )


async def wait(hass: HomeAssistant, fpp: Player, freezer, seconds: int) -> None:
    for _ in range(seconds):
        fpp.seconds += 1
        freezer.tick(1)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)


def described(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    return hass.data[DATA_VOICES].async_describe(entry)


async def test_play(hass: HomeAssistant, fpp: Player, freezer) -> None:
    entry = await add(hass, fpp)
    card = described(hass, entry)
    assert [
        (one["slot"], one["name"], one["length"], one["missing"])
        for one in card["announcements"]
    ] == [
        (0, "Tune to", 8, False),
        (1, "Driveway", 5.04, False),
        (3, "Gone", None, True),
        (4, "Announcement 5", None, False),
    ]
    assert (card["speaking"], card["phones"]) == (None, False)

    await play(hass, "tune TO")
    assert fpp.calls[-1] == (PLAY, ["0"])
    assert described(hass, entry)["speaking"] == 0
    await wait(hass, fpp, freezer, 4)
    assert described(hass, entry)["speaking"] == 0
    # The plugin would let both speak at once.
    with pytest.raises(ServiceValidationError, match="still playing"):
        await play(hass, "5")
    await play(hass, "Driveway")
    assert fpp.calls[-2:] == [(STOP, ["2"]), (PLAY, ["1"])]
    assert fpp.overlaid == [f"{MUSIC}Drive.mp3"]
    fpp.overlaid.clear()
    await wait(hass, fpp, freezer, 4)
    assert described(hass, entry)["speaking"] is None

    # Right after a stop, the plugin leaves out the next one, so this waits.
    await play(hass, "5")
    await hass.services.async_call(
        "fpp", "stop_announcement", {"entity_id": PLAYER}, blocking=True
    )
    assert described(hass, entry)["speaking"] is None
    await play(hass, "Tune to")
    assert fpp.overlaid == [f"{MUSIC}Tune.wav"]
    told = [one.text for one in hass.data[DATA_JOURNALS].get(entry).happenings]
    assert [text for text in told if "Announcement" in text] == [
        "Announcement: Tune to",
        "Announcement: Driveway",
        "Announcement: Announcement 5",
        "Announcement: Tune to",
    ]


async def test_does_not_play(hass: HomeAssistant, fpp: Player) -> None:
    """The plugin itself always says that all is well."""
    entry = await add(hass, fpp)
    with pytest.raises(ServiceValidationError, match="recording of Gone"):
        await play(hass, "Gone")
    with pytest.raises(ServiceValidationError, match="called Nobody"):
        await play(hass, "Nobody")
    # Someone uploads it.
    fpp.recordings["gone.mp3"] = 3
    await play(hass, "Gone")
    fpp.overlaid.clear()
    fpp.begun = fpp.seconds + 100  # leaves out all of them
    with pytest.raises(HomeAssistantError, match="did not play Tune to"):
        await play(hass, "Tune to")
    assert described(hass, entry)["speaking"] is None


async def test_older_fpp(hass: HomeAssistant, fpp: Player, freezer) -> None:
    """FPP 9 cannot tell what plays, so this goes by the length."""
    fpp.overlaid = None
    entry = await add(hass, fpp)
    await play(hass, "Tune to")
    with pytest.raises(ServiceValidationError, match="still playing"):
        await play(hass, "Announcement 5")
    await wait(hass, fpp, freezer, 7)
    assert described(hass, entry)["speaking"] == 0
    await wait(hass, fpp, freezer, 9)
    assert described(hass, entry)["speaking"] is None
    await play(hass, "Tune to")
    await play(hass, "Driveway")
    # The music would stay quiet after a stop. The plugin makes room itself.
    assert fpp.calls[-2:] == [(PLAY, ["0"]), (PLAY, ["1"])]
    with pytest.raises(ServiceValidationError, match="needs FPP 10"):
        await hass.services.async_call(
            "fpp", "stop_announcement", {"entity_id": PLAYER}, blocking=True
        )
    assert described(hass, entry)["stops"] is False


async def test_late_answers(hass: HomeAssistant, fpp: Player, freezer) -> None:
    """FPP 10 may do what it is told, and not say so."""
    entry = await add(hass, fpp)
    fpp.answers = False
    await play(hass, "Tune to")
    await play(hass, "Driveway")
    assert fpp.overlaid == [f"{MUSIC}Drive.mp3"]
    assert fpp.calls == [(PLAY, ["0"]), (STOP, ["2"]), (PLAY, ["1"])]  # each once
    # One question without an answer does not mean that it is over.
    fpp.off = True
    await wait(hass, fpp, freezer, 4)
    fpp.off = False
    assert described(hass, entry)["speaking"] == 1
    fpp.begun = fpp.seconds + 100
    fpp.overlaid.clear()
    with pytest.raises(HomeAssistantError, match="no answer"):
        await play(hass, "Tune to")


async def test_without_it(
    hass: HomeAssistant, fpp: Player, second: FakeFpp, freezer
) -> None:
    fpp.announcements = None
    entry = await add(hass, fpp)
    assert described(hass, entry)["announcements"] == []
    fpp.plugins = []
    freezer.tick(timedelta(minutes=6))
    await entry.runtime_data.plugins.async_refresh()
    assert described(hass, entry) is None
    with pytest.raises(ServiceValidationError, match="needs the plugin"):
        await play(hass, "Tune to")
    await add(hass, second)
    with pytest.raises(ServiceValidationError, match="only work on the player"):
        await hass.services.async_call(
            "fpp",
            "stop_announcement",
            {"entity_id": "media_player.garage"},
            blocking=True,
        )


async def test_card(hass: HomeAssistant, fpp: Player, hass_ws_client) -> None:
    fpp.announcements["behavior"] = "interrupt"
    entry = await add(hass, fpp)
    client = await hass_ws_client(hass)
    events: list[dict[str, Any]] = []

    async def ask(kind: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": f"fpp/{kind}", "entity_id": PLAYER, **data}
        )
        while (answer := await client.receive_json())["type"] == "event":
            events.append(answer["event"])
        return answer

    assert (await ask("psa"))["success"]
    assert (await ask("announcement/play", slot=0))["success"]
    assert events[-1]["voice"]["speaking"] == 0
    assert all(one["interrupts"] for one in events[-1]["voice"]["announcements"])
    assert (await ask("announcement/stop"))["success"]
    assert not (await ask("announcement/play", slot=2))["success"]
    assert events[-1]["voice"]["speaking"] is None
    assert fpp.calls == [(PLAY, ["0"]), (STOP, ["2"])]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert described(hass, entry) is None


async def test_status(hass: HomeAssistant, fpp: Player, freezer) -> None:
    """How it is set up, and what the plugin wrote into its log."""
    fpp.announcements["buttons"][1]["duck"] = "10%"
    now = dt_util.now()

    def line(at: datetime, slot: int) -> str:
        return f"[{at:%Y-%m-%d %H:%M:%S}] [aa_play] COUNT: incremented slot={slot}"

    log = fpp.logs["plugin-fpp-AnnouncementAssistant.log"] = [
        line(now - timedelta(days=1), 0),
        line(now, 0),
        f"[{now:%Y-%m-%d %H:%M:%S}] [aa_play] DONE rc=0",
    ]
    entry = await add(hass, fpp)
    sensor = "binary_sensor.fpp_announcement_assistant"
    state = hass.states.get(sensor)
    assert state.state == "off"
    attributes = state.attributes
    assert attributes["problems"] == [
        "The recording of Gone is not in FPP any more",
    ]
    assert len(attributes["announcements"]) == 4
    assert attributes["places"] == 6
    assert attributes["music_level"] == [10, 25]
    assert attributes["played_today"] == 1
    assert attributes["last_announcement"] == "Tune to"

    # It is not read again right away, unless something played from here.
    plugins = entry.runtime_data.plugins
    log.append(line(now + timedelta(seconds=5), 1))
    await plugins.async_refresh()
    assert hass.states.get(sensor).attributes["played_today"] == 1
    plugins.async_played()
    fpp.announcements["buttons"][3]["file"] = ""
    await plugins.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(sensor)
    assert state.state == "on"
    assert state.attributes["played_today"] == 2
    assert state.attributes["last_announcement"] == "Driveway"

    # The plugin only takes what is before the space.
    fpp.announcements["buttons"][4]["file"] = f"{MUSIC}Keep off.mp3"
    fpp.recordings["Keep off.mp3"] = 5
    await plugins.async_refresh()
    await hass.async_block_till_done()
    (problem,) = hass.states.get(sensor).attributes["problems"]
    assert problem.startswith("Announcement Assistant cannot play Announcement 5, ")
    fpp.overlaid = []
    fpp.silent = True
    with pytest.raises(HomeAssistantError, match="space in its name"):
        await play(hass, "Announcement 5")
    fpp.announcements["buttons"][4]["file"] = ""

    # Someone deleted a recording.
    del fpp.recordings["Drive.mp3"]
    freezer.tick(timedelta(minutes=6))
    await plugins.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(sensor).attributes["problems"] == [
        "The recording of Driveway is not in FPP any more"
    ]

    freezer.tick(timedelta(days=1))
    await plugins.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(sensor).attributes["played_today"] == 0
    fpp.announcements = None
    await plugins.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(sensor).state == "off"
