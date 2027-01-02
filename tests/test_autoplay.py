"""PSAs that play by themselves."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import autoplay as module
from custom_components.fpp.autoplay import DATA_AUTOPLAYS
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.plugins import parse_show

from .harness import async_fire_time_changed
from .test_psa import KIDS, NEXT, NOW, PLAYER, PSAS, TUNE, Show, Stage

DOOR, GUSTS = "binary_sensor.driveway", "weather.home"
SONGS = ["One", "Two", "Three", "Four", "Five"]


class Evening(Stage):
    """A show from the schedule, with everything that a real FPP tells about it."""

    def status(self) -> dict[str, Any]:
        """Add how many items there are, and what goes on afterwards."""
        main = self.stack and self.stack[-1].playlist == "Show"
        self.parents = [] if main or len(self.stack) < 2 else ["Show"]
        status = super().status()
        if self.stack and "current_playlist" in status:
            status["current_playlist"]["count"] = str(len(self.songs) if main else 1)
        return status


@pytest.fixture
async def fpp() -> AsyncGenerator[Evening]:
    stage = Evening()
    await stage.start()
    yield stage
    await stage.stop()


class Night(Show):
    """An evening with a plan."""

    async def plan(
        self, turns: dict[str, Any] | None = None, *moments: dict[str, Any]
    ) -> None:
        """Save it in the way of the card."""
        moments = tuple({"key": f"m{i}"} | one for i, one in enumerate(moments))
        module.async_save_plan(
            self.hass, self.entry, turns, [module.MOMENT(one) for one in moments]
        )
        await self.hass.async_block_till_done(wait_background_tasks=True)

    @property
    def now(self) -> float:
        """Return what time it is."""
        return dt_util.utcnow().timestamp()

    @property
    def told(self) -> dict[str, Any]:
        """Return what the card gets."""
        return self.hass.data[DATA_AUTOPLAYS].get(self.entry).async_describe(self.entry)


@pytest.fixture
def night(hass: HomeAssistant, fpp: Evening, freezer) -> Night:
    freezer.move_to(datetime(2026, 12, 26, 23, 0, 0))
    return Night(hass, fpp, freezer)


def turns(every: int, unit: str = "songs", *files: str) -> dict[str, Any]:
    """Return what plays in turn."""
    return {"every": every, "unit": unit, "files": list(files or (TUNE, KIDS))}


async def test_after_some_songs(night: Night) -> None:
    await night.begin(*SONGS)
    await night.plan(turns(2))
    await night.wait(10)
    assert night.told["left"] == 1 and night.told["next"] == TUNE
    assert not night.waiting
    await night.wait(60)
    # It can be seen and taken back during the whole song.
    assert night.waiting == [TUNE] and not night.inserted
    await night.wait(265)
    assert night.fpp.played == [
        *("One.fseq", "Two.fseq", TUNE, "Three.fseq", "Four.fseq"),
        *("Thank you.fseq", "Five.fseq"),
    ]
    assert night.told["next"] == TUNE


async def test_taken_back(night: Night, hass: HomeAssistant) -> None:
    """Then it is the turn of the next one, and not of the same one right away."""
    await night.begin(*SONGS)
    await night.plan(turns(2))
    await night.wait(80)
    assert night.waiting == [TUNE]
    assert hass.data["fpp_announcers"].get(night.entry).async_cancel(TUNE)
    await night.wait(50)
    assert not night.waiting
    await night.wait(60)
    assert night.waiting == [KIDS]
    assert not night.inserted


async def test_someone_plays_one(night: Night) -> None:
    """The next one takes as long as after one of ours."""
    await night.begin(*SONGS)
    await night.plan(turns(2))
    await night.wait(20)
    await night.play("Thank you")
    await night.wait(75)
    assert night.fpp.played == ["One.fseq", "Thank you.fseq", "Two.fseq"]
    assert not night.waiting and night.told["left"] == 1
    await night.wait(60)
    assert night.waiting == [TUNE]


async def test_minutes(night: Night) -> None:
    await night.begin(*SONGS)
    await night.plan(turns(3, "minutes", TUNE))
    began = night.now
    await night.wait(110)
    assert not night.waiting
    assert night.told["left"] is None and night.told["at"] == pytest.approx(
        began + 180, abs=11
    )
    await night.wait(30)  # The third song ends at three minutes.
    assert night.waiting == [TUNE]
    await night.wait(70)
    assert night.fpp.played[3] == TUNE and night.fpp.played.count(TUNE) == 1


async def test_only_in_a_show(night: Night) -> None:
    """Someone who tries a single sequence wants to see just that."""
    await night.begin("One")
    await night.plan(turns(1))
    await night.wait(100)
    assert not night.waiting and not night.inserted and night.told["left"] is None


async def test_end_of_show(night: Night) -> None:
    await night.begin(*SONGS)
    night.fpp.show_end = int(night.now + 215)
    await night.entry.runtime_data.status.async_refresh()
    await night.plan(turns(1, "songs", KIDS), {"file": TUNE, "when": "end"} | END)
    await night.wait(5)
    # The first one is over about three minutes before the end.
    assert night.waiting == [TUNE]
    await night.wait(70)
    assert night.fpp.played == ["One.fseq", TUNE]
    await night.wait(130)
    # Nothing plays after the last song, and the moment does not come twice.
    assert night.fpp.played == [
        *("One.fseq", TUNE, "Two.fseq", "Thank you.fseq", "Three.fseq"),
    ]
    assert not night.waiting
    # Someone extends the show.
    night.fpp.show_end += 600
    await night.wait(10)
    assert night.waiting == [KIDS]


END = {"minutes": 3}


async def test_time(night: Night, hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 26, 19, 58, 30))
    await night.begin(*SONGS)
    at = {"file": TUNE, "when": "time"}
    await night.plan(
        None,
        at | {"time": "19:50"},  # That was before anyone knew about it.
        at | {"time": "20:00", "file": KIDS},
        at | {"time": "21:00"},
    )
    await night.wait(20)
    assert night.waiting == [KIDS]  # The song ends at 19:59:30.
    await night.wait(200)
    assert night.fpp.played.count("Thank you.fseq") == 1
    assert TUNE not in night.fpp.played


async def test_sensor(night: Night, hass: HomeAssistant) -> None:
    """Also a short signal counts, and not each of them."""
    hass.states.async_set(DOOR, "off")
    await night.begin(*SONGS)
    when = {"file": TUNE, "when": "entity", "entity": DOOR, "pause": 2}
    await night.plan(None, when)
    await night.wait(5)
    assert not night.waiting
    for state in ("on", "off"):
        hass.states.async_set(DOOR, state)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert night.waiting == [TUNE]
    await night.wait(80)
    hass.states.async_set(DOOR, "on")
    await night.wait(20)
    assert night.fpp.played.count(TUNE) == 1 and not night.waiting
    await night.wait(28)  # It is still on after two minutes.
    assert not night.waiting  # But people heard it one minute ago.
    await night.wait(64)  # Two minutes after the end of it
    assert night.waiting == [TUNE]


async def test_in_the_middle(night: Night, hass: HomeAssistant) -> None:
    hass.states.async_set(GUSTS, "windy", {"wind_speed": 20, "wind_gust_speed": None})
    await night.begin(*SONGS)
    when = {"file": TUNE, "when": "entity", "entity": GUSTS, "above": 30}
    await night.plan(None, when | {"now": True, "pause": 0})
    await night.wait(10)
    assert not night.inserted
    hass.states.async_set(GUSTS, "windy", {"wind_speed": 20, "wind_gust_speed": 41})
    await night.wait(1)
    assert night.inserted == [(NOW, TUNE)]
    await night.wait(240)
    assert night.inserted == [(NOW, TUNE)]  # Once in a show


async def test_not_after_the_show(night: Night, hass: HomeAssistant) -> None:
    hass.states.async_set(DOOR, "off")
    await night.begin(*SONGS)
    when = {"file": TUNE, "when": "entity", "entity": DOOR, "now": True}
    await night.plan(None, when)
    night.fpp.stack.clear()
    night.fpp.show()
    hass.states.async_set(DOOR, "on")
    await night.wait(90)
    assert not night.inserted
    # The next evening begins anew.
    hass.states.async_set(DOOR, "off")
    await night.plan(turns(2))
    night.fpp.begin(SONGS)
    await night.wait(15)
    assert night.told["left"] == 1


async def test_next_evening_without_an_end(night: Night, freezer) -> None:
    """The power goes off, and nobody sees the show end."""
    await night.begin(*SONGS)
    await night.plan(turns(3))
    await night.wait(70)
    assert night.told["left"] == 1
    night.fpp.off = True
    await night.entry.runtime_data.status.async_refresh()
    freezer.tick(timedelta(hours=20))
    night.fpp.off = False
    night.fpp.begin(SONGS)
    async_fire_time_changed(night.hass)
    await night.wait(20)
    assert night.told["left"] == 2


async def test_remote_falcon_has_its_own(night: Night, monkeypatch) -> None:
    """Its PSA takes the place of ours at the last moment. One is enough."""
    await night.begin(*SONGS)
    await night.plan(turns(1, "songs", TUNE))
    await night.wait(52)
    assert night.inserted == [(NEXT, TUNE)]
    night.fpp.slot = KIDS
    await night.wait(20)
    assert night.fpp.played == ["One.fseq", "Thank you.fseq"]
    assert night.inserted == [(NEXT, TUNE)] and not night.waiting


def test_recognize_remote_falcon() -> None:
    song = {"sequence": {"name": "Tune In"}}
    assert not parse_show({"votes": [song | {"votes": 3}]}).lines_up_psa
    assert parse_show({"votes": [song | {"votes": 2000}]}).lines_up_psa
    own = song | {"votes": 2000, "ownerVoted": True}
    assert not parse_show({"votes": [own]}).lines_up_psa
    assert parse_show({"requests": [song | {"viewerRequested": "PSA"}]}).lines_up_psa


async def test_rests_while_remote_falcon_does_it(night: Night) -> None:
    await night.begin(*SONGS)
    autoplay = night.hass.data[DATA_AUTOPLAYS].get(night.entry)
    autoplay._falcon = True
    await night.plan(turns(1))
    await night.wait(130)
    assert not night.waiting and night.told["falcon"]


def test_is_so() -> None:
    def state(value: str, entity: str = "sensor.wind", **more: Any) -> State:
        return State(entity, value, more)

    assert not module.is_so(None, None)
    assert module.is_so(state("on", DOOR), None)
    assert not module.is_so(state("unavailable", DOOR), None)
    assert module.is_so(state("31"), 30) and not module.is_so(state("30"), 30)
    assert not module.is_so(state("unavailable"), 30)
    assert module.is_so(state("windy", GUSTS, wind_speed=31), 30)


async def test_card(night: Night, hass: HomeAssistant, hass_ws_client) -> None:
    await night.begin(*SONGS)
    client = await hass_ws_client(hass)

    async def save(turns: Any, *moments: Any) -> bool:
        plan = {"turns": turns, "moments": list(moments)}
        await client.send_json_auto_id(
            {"type": "fpp/psa/plan", "entity_id": PLAYER, **plan}
        )
        return (await client.receive_json())["success"]

    moment = {"key": "a", "file": TUNE, "when": "entity", "entity": DOOR}
    assert await save(turns(5), moment, moment | {"key": "b"} | AT)
    assert night.entry.options["psa_turns"] == turns(5)
    assert night.entry.options["psa_moments"][0] == moment | {
        "pause": 15,
        "now": False,
    }
    for wrong in (
        {"when": "time"},
        {"when": "end"},
        {"when": "time", "time": "25:00"},
        {"above": 3},
        {"entity": "sensor.wind"},
        {"entity": "light.porch"},
    ):
        assert not await save(None, moment | wrong)
    assert not await save(turns(5) | {"files": []})
    text = str((await async_get_config_entry_diagnostics(hass, night.entry))["entry"])
    assert DOOR not in text and "Tune" not in text

    # What is no PSA any more does not play, and comes back with it.
    options = {**night.entry.options, "psas": [PSAS[1]]}
    hass.config_entries.async_update_entry(night.entry, options=options)
    assert night.told["moments"] == [] and night.told["turns"]["files"] == [KIDS]
    assert await save(None)
    assert not {"psa_turns", "psa_moments"} & set(night.entry.options)


AT = {"when": "time", "time": "20:30"}


class Nine(Evening):
    """FPP 9, which goes on with the show after a stop, as measured with 9.5.3."""

    def _command(self, body: dict[str, Any]) -> Any:
        answer = super()._command(body)
        if body["command"] == "Stop Now":
            self.stack.pop()
            self.show()
        return answer


@pytest.mark.parametrize("old", [True, False])
async def test_stop_during_a_visitors_song(
    hass: HomeAssistant, freezer, old: bool
) -> None:
    stage = Nine() if old else Evening()
    await stage.start()
    night = Night(hass, stage, freezer)
    await night.begin(*SONGS)
    for name in ("Request A.fseq", KIDS):
        stage.push(stage.insert(name))
    assert stage.status()["breadcrumbs"] == ["Show"]
    await hass.services.async_call(
        "media_player", "media_stop", {"entity_id": PLAYER}, blocking=True
    )
    assert stage.calls == [("Stop Now", [])] * (3 if old else 1)
    assert stage.state == "idle"
    await stage.stop()
