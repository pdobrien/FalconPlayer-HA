"""Announcements that play over the music by themselves, and messages with a picture."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from http import HTTPStatus
import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

from aiohttp import web
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import autoplay as module, snapshots, voice
from custom_components.fpp.autoplay import DATA_AUTOPLAYS
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.journal import DATA_JOURNALS

from .conftest import add
from .harness import MockConfigEntry
from .test_autoplay import DOOR, SONGS, Evening, Night
from .test_psa import PLAYER, PSAS, TUNE
from .test_voice import MUSIC, PLAY, button

CARS = {"file": "Cars.mp3", "name": "Keep the driveway clear"}
RADIO = {"file": "Radio.mp3", "name": "Tune to 88.1"}
BYE = {"file": "Bye.mp3", "name": "Good night"}
CAMERA = "camera.driveway"
WIND = "sensor.wind"


class Speaker(Evening):
    """A player with Announcement Assistant, whose recordings end by themselves."""

    def set_up(self) -> None:
        self.plugins = ["fpp-AnnouncementAssistant"]
        self.extra_commands = [PLAY]
        self.recordings = {"Cars.mp3": 6, "Radio.mp3": 5, "Bye.mp3": 9}
        buttons = [button(one["name"], one["file"]) for one in (CARS, RADIO, BYE)]
        self.announcements = {"cooldown": 0, "buttons": buttons}
        # What was heard, in which song, and after how many seconds of it
        self.heard: list[tuple[str, str, int]] = []
        self.ends: list[int] = []

    def _command(self, body: dict[str, Any]) -> web.Response:
        if body["command"] == PLAY:
            file = self.announcements["buttons"][int(body["args"][0])]["file"]
            self.overlaid.append(file)
            file = file.removeprefix(MUSIC)
            self.ends.append(self.recordings[file])
            on = self.stack[-1] if self.stack else None
            self.heard.append(
                (file.removesuffix(".mp3"), on and on.sequence, on and on.at)
            )
        return super()._command(body)

    def show(self) -> None:
        """Stop after this song when it is time, as FPP 9.5 and 10.6 do it."""
        super().show()
        if (
            self.stack
            and self.show_end
            and self.show_end <= dt_util.utcnow().timestamp()
        ):
            self.state, self.status_code = "stopping gracefully", 2

    def go(self) -> None:
        last = self.state.startswith("stopping") and len(self.songs) and self.stack[-1]
        super().go()
        if last and self.stack and self.stack[-1] is not last:
            self.stack.clear()
            self.show()
        self.ends = [left - 1 for left in self.ends]
        if self.ends and self.ends[0] <= 0:
            del self.ends[0], self.overlaid[0]


@pytest.fixture
async def fpp(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[Speaker]:
    stage = Speaker()
    stage.set_up()
    await stage.start()

    async def pause(_: float) -> None:
        await asyncio.sleep(0)

    monkeypatch.setattr(voice, "_pause", pause)
    yield stage
    await stage.stop()


class Spoken(Night):
    """An evening with a plan for the announcements."""

    async def say(
        self, turns: dict[str, Any] | None = None, *moments: dict[str, Any]
    ) -> None:
        """Save it in the way of the card."""
        moments = tuple({"key": f"m{i}"} | one for i, one in enumerate(moments))
        module.async_save_voice_plan(
            self.hass,
            self.entry,
            turns and module.VOICE_TURNS(turns),
            [module.VOICE_MOMENT(one) for one in moments],
        )
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def see(self, entity: str, state: str, **attributes: Any) -> None:
        """Let something happen."""
        self.hass.states.async_set(entity, state, attributes)
        await self.hass.async_block_till_done(wait_background_tasks=True)

    @property
    def words(self) -> dict[str, Any]:
        """Return what the card gets."""
        return self.told["voice"]


@pytest.fixture
def night(hass: HomeAssistant, fpp: Speaker, freezer) -> Spoken:
    freezer.move_to(datetime(2026, 12, 26, 23, 0, 0))
    return Spoken(hass, fpp, freezer)


def car(**more: Any) -> dict[str, Any]:
    """Return that a sensor lets an announcement play."""
    return CARS | {"when": "entity", "entity": DOOR} | more


async def test_sensor(night: Spoken) -> None:
    """It does not wait for the end of the song, and does not play too often."""
    await night.see(DOOR, "off")
    await night.begin(*SONGS)
    await night.say(None, car(pause=2))
    await night.wait(12)
    assert night.fpp.heard == []
    for state in ("on", "off"):
        await night.see(DOOR, state)
    assert night.fpp.heard == [("Cars", "One.fseq", 12)]
    for _ in range(5):
        await night.wait(20)
        for state in ("on", "off"):
            await night.see(DOOR, state)
    assert len(night.fpp.heard) == 1
    await night.wait(25)
    await night.see(DOOR, "on")
    assert [one[0] for one in night.fpp.heard] == ["Cars", "Cars"]
    told = [
        one.text for one in night.hass.data[DATA_JOURNALS].get(night.entry).happenings
    ]
    assert "Announcement: Keep the driveway clear (by itself)" in told


async def test_lasts(night: Spoken) -> None:
    """A car that only drives by is no reason."""
    await night.see(DOOR, "off")
    await night.begin(*SONGS)
    await night.say(None, car(lasts=20))
    await night.wait(5)
    await night.see(DOOR, "on")
    await night.wait(12)
    await night.see(DOOR, "off")
    await night.wait(12)
    await night.see(DOOR, "on")
    await night.wait(2)
    assert night.fpp.heard == []
    await night.wait(17)
    assert night.fpp.heard == []
    await night.wait(2)
    assert night.fpp.heard == [("Cars", "One.fseq", 49)]


async def test_number_that_lasts(night: Spoken) -> None:
    """Each new value is a change, but it is above the limit all the time."""
    await night.see(WIND, "20")
    await night.begin(*SONGS)
    await night.say(None, car(entity=WIND, above=30, lasts=30))
    await night.see(WIND, "35")
    for value in range(36, 41):
        await night.wait(5)
        await night.see(WIND, str(value))
    assert night.fpp.heard == []
    await night.wait(6)
    assert len(night.fpp.heard) == 1


async def test_several_sensors(night: Spoken) -> None:
    """The same one does not play twice, and two of them not at once."""
    for entity in (DOOR, "binary_sensor.truck", "binary_sensor.radio"):
        await night.see(entity, "off")
    await night.begin(*SONGS)
    radio = RADIO | {"when": "entity", "entity": "binary_sensor.radio"}
    await night.say(None, car(), car(entity="binary_sensor.truck"), radio)
    await night.wait(5)
    for entity in (DOOR, "binary_sensor.truck", "binary_sensor.radio"):
        await night.see(entity, "on")
    await night.wait(1)
    assert [one[0] for one in night.fpp.heard] == ["Cars"]
    await night.wait(20)
    assert [one[0] for one in night.fpp.heard] == ["Cars"]
    await night.wait(15)
    assert [one[0] for one in night.fpp.heard] == ["Cars", "Radio"]
    await night.wait(200)
    assert [one[0] for one in night.fpp.heard] == ["Cars", "Radio"]


async def test_after_a_tap(night: Spoken) -> None:
    """Someone played it already."""
    await night.see(DOOR, "off")
    await night.begin(*SONGS)
    await night.say(None, car())
    await night.hass.services.async_call(
        "fpp",
        "play_announcement",
        {"entity_id": PLAYER, "name": CARS["name"]},
        blocking=True,
    )
    await night.wait(60)
    await night.see(DOOR, "on")
    await night.wait(30)
    assert len(night.fpp.heard) == 1


async def test_fits_into_the_song(night: Spoken) -> None:
    """Near the end of a song, it waits for the next one."""
    await night.see(DOOR, "off")
    await night.begin(*SONGS)
    await night.say(None, car())
    await night.wait(52)
    await night.see(DOOR, "on")
    await night.wait(5)
    await night.see(DOOR, "off")
    assert night.fpp.heard == []
    await night.wait(20)
    ((name, song, at),) = night.fpp.heard
    assert (name, song) == ("Cars", "Two.fseq") and at <= 12


async def test_not_over_a_psa(night: Spoken) -> None:
    await night.see(DOOR, "off")
    await night.begin(*SONGS)
    await night.say(None, car())
    await night.play(TUNE, "now")
    await night.wait(2)
    await night.see(DOOR, "on")
    await night.wait(5)
    assert night.fpp.heard == []
    await night.wait(30)
    assert [(one[0], one[1]) for one in night.fpp.heard] == [("Cars", "One.fseq")]


async def test_turns(night: Spoken) -> None:
    await night.begin(*SONGS)
    plan = {"every": 2, "unit": "songs", "announcements": [CARS, RADIO]}
    await night.say(plan)
    await night.wait(10)
    assert night.words["left"] == 1 and night.words["next"] == 0
    await night.wait(290)
    heard = [(name, song) for name, song, _ in night.fpp.heard]
    assert heard == [("Cars", "Two.fseq"), ("Radio", "Four.fseq")]
    # People hear the beginning of the song first.
    assert all(at >= 20 for _, _, at in night.fpp.heard)
    await night.say(plan | {"every": 4, "unit": "minutes"})
    assert night.words["left"] is None and night.words["at"] > night.now
    await night.wait(200)
    assert [name for name, *_ in night.fpp.heard] == ["Cars", "Radio", "Cars"]


async def test_gone(night: Spoken, caplog) -> None:
    """It is found again by its name, or left out."""
    await night.see(DOOR, "off")
    await night.begin(*SONGS)
    gone = {"file": "Old.mp3", "name": "Old one"}
    renamed = CARS | {"file": "Cars with a space.mp3"}
    await night.say(
        {"every": 1, "unit": "songs", "announcements": [gone, renamed]},
        gone | {"when": "entity", "entity": DOOR},
    )
    await night.wait(10)
    assert night.words["next"] == 0
    await night.see(DOOR, "on")
    await night.wait(20)
    assert "no announcement called Old one any more" in caplog.text
    assert [name for name, *_ in night.fpp.heard] == ["Cars"]


@pytest.mark.parametrize("end", [150, 121])
async def test_last_song(night: Spoken, end: int) -> None:
    """Also when the time for the end comes long before the end of the song."""
    await night.begin(*SONGS)
    night.fpp.show_end = int(night.now + end)
    await night.entry.runtime_data.status.async_refresh()
    await night.say(
        None,
        RADIO | {"when": "end", "minutes": 2},
        BYE | {"when": "end", "minutes": 0},
    )
    await night.wait(end - 121)
    assert night.fpp.heard == []
    await night.wait(9)
    assert [(one[0], one[1]) for one in night.fpp.heard] == [("Radio", "One.fseq")]
    await night.wait(150 - (end - 112))
    assert len(night.fpp.heard) == 1
    await night.wait(20)
    name, song, at = night.fpp.heard[-1]
    # As late as it can be, and over before the music is
    assert (name, song) == ("Bye", "Three.fseq") and 34 <= at <= 46
    await night.wait(30)
    assert len(night.fpp.heard) == 2 and night.fpp.state == "idle"


async def test_time(night: Spoken, hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 26, 19, 59, 30))
    await night.begin(*SONGS)
    at = {"when": "time"}
    await night.say(None, CARS | at | {"time": "19:58"}, BYE | at | {"time": "20:00"})
    await night.wait(29)
    assert night.fpp.heard == []
    await night.wait(3)
    assert night.fpp.heard[0][0] == "Bye"
    await night.wait(100)
    assert len(night.fpp.heard) == 1


async def test_only_in_a_show(night: Spoken) -> None:
    await night.see(DOOR, "on")
    await night.begin("One")
    await night.say(
        {"every": 1, "unit": "songs", "announcements": [RADIO]}, car(lasts=5)
    )
    await night.wait(100)
    assert night.fpp.heard == [] and night.words["left"] is None


async def test_without_the_plugin(night: Spoken) -> None:
    night.fpp.plugins = []
    await night.see(DOOR, "on")
    await night.begin(*SONGS)
    await night.say(None, car())
    await night.wait(30)
    assert night.fpp.heard == [] and len(night.words["moments"]) == 1


class Phones:
    """Two phones with the app, and everything that they get."""

    def __init__(self, hass: HomeAssistant, *names: str) -> None:
        self.got: list[tuple[str, dict[str, Any]]] = []
        self.entities = []
        for number, name in enumerate(names):
            entry = MockConfigEntry(domain="mobile_app", data={"device_name": name})
            entry.add_to_hass(hass)
            entity = er.async_get(hass).async_get_or_create(
                "notify", "mobile_app", f"phone {number}", config_entry=entry
            )
            self.entities.append(entity.entity_id)

        async def get(call: ServiceCall) -> None:
            self.got.append((call.service, dict(call.data)))

        for name in ("send_message", "mobile_app_pat_s_phone", "mobile_app_old"):
            hass.services.async_register(
                "notify", name, get, supports_response=SupportsResponse.NONE
            )


@pytest.fixture
def camera(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Stand in for the cameras of Home Assistant, which need more than is here."""
    image = SimpleNamespace(content_type="image/jpeg", content=b"a car")
    take = AsyncMock(return_value=image)
    cameras = SimpleNamespace(async_get_image=take)
    monkeypatch.setitem(sys.modules, "homeassistant.components.camera", cameras)
    return take


async def test_alert(
    night: Spoken, hass: HomeAssistant, camera: AsyncMock, hass_client
) -> None:
    """At once, with what the camera saw at that moment, and as rarely."""
    phones = Phones(hass, "Pat's phone", "Old", "Old")
    targets = [*phones.entities[:2], "notify.chat"]
    await night.see(DOOR, "off", friendly_name="Driveway Vehicle detected")
    await night.see(CAMERA, "idle")
    await night.begin(*SONGS)
    options = {**night.entry.options, "notify": targets}
    hass.config_entries.async_update_entry(night.entry, options=options)
    await night.say(None, car(alert=True, camera=CAMERA, lasts=5))
    await night.wait(45)
    await night.see(DOOR, "on", friendly_name="Driveway Vehicle detected")
    await night.wait(7)
    # The announcement waits for the next song, the message does not.
    assert night.fpp.heard == [] and len(phones.got) == 3
    text = {
        "title": "Driveway Vehicle detected",
        "message": "Keep the driveway clear plays over the music.",
    }
    service, data = phones.got[0]
    assert service == "mobile_app_pat_s_phone"
    address = data.pop("data")["image"]
    assert data == text and address.endswith(".jpg")
    # Nobody knows which of two phones with the same name it would be.
    for one, target in zip(phones.got[1:], targets[1:], strict=True):
        assert one == ("send_message", text | {"entity_id": target})
    client = await hass_client()
    answer = await client.get(address)
    assert await answer.read() == b"a car"
    assert answer.headers["Content-Type"] == "image/jpeg"
    gone = await client.get(snapshots.ADDRESS.format(key="other"))
    assert gone.status == HTTPStatus.NOT_FOUND
    await night.wait(60)
    assert len(night.fpp.heard) == 1 and len(phones.got) == 3


async def test_picture_needs_a_login(
    night: Spoken, hass: HomeAssistant, camera: AsyncMock, hass_client_no_auth
) -> None:
    await night.see(CAMERA, "idle")
    await night.begin(*SONGS)
    address = await snapshots.async_take(hass, CAMERA)
    client = await hass_client_no_auth()
    assert (await client.get(address)).status == HTTPStatus.UNAUTHORIZED


async def test_picture_goes_by_the_camera(
    night: Spoken, hass: HomeAssistant, camera: AsyncMock, hass_client, hass_admin_user
) -> None:
    """Someone who may not see the camera does not see its picture."""
    await night.see(CAMERA, "idle")
    await night.begin(*SONGS)
    address = await snapshots.async_take(hass, CAMERA)
    hass_admin_user.groups = []
    hass_admin_user.invalidate_cache()
    client = await hass_client()
    assert (await client.get(address)).status == HTTPStatus.FORBIDDEN


@pytest.mark.parametrize("trouble", [HomeAssistantError("no"), TimeoutError()])
async def test_no_picture(
    night: Spoken, hass: HomeAssistant, camera: AsyncMock, trouble: Exception
) -> None:
    """The message goes out all the same."""
    phones = Phones(hass, "Pat's phone")
    camera.side_effect = trouble
    await night.see(CAMERA, "idle")
    await night.see(WIND, "10")
    await night.begin(*SONGS)
    options = {**night.entry.options, "notify": phones.entities}
    hass.config_entries.async_update_entry(night.entry, options=options)
    above = {"entity": WIND, "above": 30.5, "alert": True, "camera": CAMERA}
    await night.plan(None, {"file": TUNE, "when": "entity"} | above)
    await night.wait(5)
    await night.see(WIND, "31")
    assert phones.got == [
        (
            "send_message",
            {
                "entity_id": phones.entities[0],
                "title": "wind is above 30.5",
                "message": "Tune to 88.1 plays after this song.",
            },
        )
    ]
    await night.see(CAMERA, "unavailable")
    camera.reset_mock()
    assert await snapshots.async_take(hass, CAMERA) is None
    camera.assert_not_called()


async def test_keeps_only_some(hass: HomeAssistant, camera: AsyncMock, freezer) -> None:
    hass.http = Mock()
    snapshots.async_setup_snapshots(hass)
    hass.states.async_set(CAMERA, "idle")
    for _ in range(30):
        last = await snapshots.async_take(hass, CAMERA)
    known = hass.data[snapshots.DATA_SNAPSHOTS]
    assert len(known) == snapshots.MOST and list(known)[-1] in last
    freezer.tick(timedelta(days=1))
    await snapshots.async_take(hass, CAMERA)
    assert len(known) == 1


async def test_card(night: Spoken, hass: HomeAssistant, hass_ws_client) -> None:
    await night.begin(*SONGS)
    client = await hass_ws_client(hass)

    async def save(turns: Any, *moments: Any) -> bool:
        plan = {"turns": turns, "moments": list(moments)}
        await client.send_json_auto_id(
            {"type": "fpp/announcement/plan", "entity_id": PLAYER, **plan}
        )
        return (await client.receive_json())["success"]

    turns = {"every": 3, "unit": "songs", "announcements": [CARS]}
    moment = {"key": "a"} | car(alert=True, camera=CAMERA, lasts=20)
    assert await save(turns, moment)
    assert night.entry.options["voice_turns"] == turns
    assert night.entry.options["voice_moments"] == [moment | {"pause": 15}]
    # Those between the songs stay as they are.
    assert night.entry.options["psas"] == PSAS
    for wrong in (
        {"entity": "sensor.wind"},
        {"camera": "light.porch"},
        {"when": "end", "minutes": 5},
        {"lasts": 0},
        {"name": ""},
    ):
        assert not await save(None, moment | wrong)
    text = str((await async_get_config_entry_diagnostics(hass, night.entry))["entry"])
    assert DOOR not in text and CAMERA not in text and CARS["name"] not in text
    assert await save(None)
    assert not {"voice_turns", "voice_moments"} & set(night.entry.options)


async def test_follows_the_entry(night: Spoken, hass: HomeAssistant) -> None:
    """Nothing is left behind when the entry goes."""
    await night.see(DOOR, "off")
    await night.begin(*SONGS)
    await night.say(None, car(lasts=30))
    await night.wait(5)
    await night.see(DOOR, "on")
    await hass.config_entries.async_unload(night.entry.entry_id)
    assert hass.data[DATA_AUTOPLAYS].get(night.entry)._timer is None
    assert dt_util.utcnow()


async def test_setup(hass: HomeAssistant, fpp: Speaker) -> None:
    """Without a camera in Home Assistant, all the rest is there."""
    fpp.begin(SONGS)
    await add(hass, fpp)
    assert hass.data[snapshots.DATA_SNAPSHOTS] == {}
