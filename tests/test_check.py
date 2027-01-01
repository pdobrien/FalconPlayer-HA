"""The check before a show."""

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
import time
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import Context, Event, HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import api, check
from custom_components.fpp.check import (
    DATA_CHECKS,
    ShowChecks,
    controller_problems,
)
from custom_components.fpp.const import EVENT_SHOW_CHECK
from custom_components.fpp.journal import DATA_JOURNALS
from custom_components.fpp.relay import is_there
from custom_components.fpp.versions import DATA_VERSIONS

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import MockConfigEntry, async_fire_time_changed
from .test_alerts import PHONE, sent  # noqa: F401
from .test_plugins import connector2, listener, phone  # noqa: F401

CHECK = "sensor.fpp_show_check"
# What the check waits for
PAUSES: list[tuple[datetime, asyncio.Future[None]]] = []
START = datetime(2026, 12, 26, 22, 30, tzinfo=dt_util.UTC)


@pytest.fixture
def told(hass: HomeAssistant) -> list[dict[str, Any]]:
    """The results that were announced."""
    events: list[dict[str, Any]] = []

    async def note(event: Event) -> None:
        events.append(event.data)

    hass.bus.async_listen(EVENT_SHOW_CHECK, note)
    return events


@pytest.fixture(autouse=True)
def _evening(
    freezer: FrozenDateTimeFactory, monkeypatch: pytest.MonkeyPatch, fpp: FakeFpp
) -> None:
    """Noon before a show. Time only moves by hand, also in the check."""
    freezer.move_to(START - timedelta(hours=5))
    start = int(START.timestamp())
    day = 86400
    fpp.shows = [
        ("Christmas Show", start + n * day, start + n * day + 16140) for n in range(3)
    ]
    fpp.contents = {"Christmas Show": ["Wizards", "Carol of the Bells"]}

    PAUSES.clear()

    async def pause(seconds: float) -> None:
        future = asyncio.get_running_loop().create_future()
        PAUSES.append((dt_util.utcnow() + timedelta(seconds=seconds), future))
        await future

    monkeypatch.setattr(check, "_pause", pause)


async def move(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, to: datetime
) -> None:
    """Let time pass."""
    freezer.move_to(to)
    async_fire_time_changed(hass)
    for until, future in PAUSES:
        if until <= to and not future.done():
            future.set_result(None)
    for _ in range(40):  # the clock of the event loop stands still
        await hass.async_add_executor_job(time.sleep, 0.01)
        await hass.async_block_till_done()


def before(minutes: float) -> datetime:
    return START - timedelta(minutes=minutes)


async def test_ready(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, freezer, told
) -> None:
    fpp.restart_flag = 0
    await add(hass, fpp)
    await add(hass, second)
    state = hass.states.get(CHECK)
    assert state.state == "unknown"
    assert state.attributes["next_show"] == "Christmas Show"
    assert state.attributes["next_check"] == before(30).isoformat()
    assert hass.states.get("sensor.garage_show_check") is None
    await move(hass, freezer, before(31))
    assert told == []
    second.warnings = ["Something to know"]
    await move(hass, freezer, before(29.9))
    assert hass.states.get(CHECK).state == "ready"
    (event,) = told
    assert event["ready"] is True
    assert event["show"] == "Christmas Show"
    assert event["notes"] == [
        "Garage: Something to know",
        "Garage wants a restart to apply changed settings",
    ]
    # It goes on, and a problem has to last.
    second.running = False
    await move(hass, freezer, before(20))
    assert hass.states.get(CHECK).state == "not_ready"
    await move(hass, freezer, before(18))
    assert len(told) == 1
    await move(hass, freezer, before(16.9))
    assert told[1]["problems"] == ["FPP is not running on Garage"]
    second.running = True
    await move(hass, freezer, before(11))
    assert len(told) == 2
    await move(hass, freezer, before(10))
    assert told[2]["ready"] is True
    # The last look tells what is different, however new it is.
    second.running = False
    await move(hass, freezer, before(1.4))
    assert told[3]["ready"] is False
    # Then it waits for the next day.
    await move(hass, freezer, START + timedelta(minutes=2))
    assert len(told) == 4
    following = hass.states.get(CHECK).attributes["next_check"]
    assert following == (before(30) + timedelta(days=1)).isoformat()


async def test_updates(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    freezer,
    sent,  # noqa: F811
    hass_admin_user,
) -> None:
    """The message mentions newer versions, each one once."""
    for fake in (fpp, second):
        fake.restart_flag, fake.version = 0, "10.5.1"
        fake.newer = {"branchUpgradeAvailable": True, "branchUpgradeVersion": "10.6"}
        fake.newer_plugins = {"plugins": []}
    fpp.plugins = ["some-plugin"]
    fpp.newer_plugins = {"plugins": ["some-plugin"]}
    options = {"notify": [PHONE], "alert_updates": False}
    entry = await add(hass, fpp, options=options)
    other = await add(hass, second)
    versions = hass.data[DATA_VERSIONS]
    for each in (entry, other):
        await versions.async_ask(each)
    day = timedelta(days=1)

    async def evening(number: int) -> str:
        """Return the message of the check on that day."""
        sent.clear()
        await move(hass, freezer, before(29.9) + number * day)
        ((_, title, text),) = sent
        assert title == "Ready for the show"
        await move(hass, freezer, START + timedelta(minutes=2) + number * day)
        return text

    assert "update" not in await evening(0)
    hass.config_entries.async_update_entry(entry, options={"notify": [PHONE]})
    await hass.async_block_till_done()
    # Nothing by itself, and not when someone asks for a check
    sent.clear()
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.fpp_check_show_now"},
        context=Context(user_id=hass_admin_user.id),
        blocking=True,
    )
    assert all("update" not in text for *_, text in sent)
    assert (
        "Good to know: You can update FPP to 10.6 (FPP and Garage) "
        "and the plugin Some Plugin (FPP)"
    ) in await evening(1)
    assert "update" not in await evening(2)


@pytest.mark.parametrize("minutes", [15, 45])
async def test_other_time(
    hass: HomeAssistant, fpp: FakeFpp, freezer, told, minutes: int
) -> None:
    entry = await add(hass, fpp, options={"check_minutes": minutes})
    await move(hass, freezer, before(minutes + 0.5))
    assert told == []
    await move(hass, freezer, before(minutes - 0.1))
    assert len(told) == 1
    hass.config_entries.async_update_entry(entry, options={"check_minutes": 0})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(CHECK).attributes["next_check"] is None


async def test_power_comes_with_the_check(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, freezer, told
) -> None:
    """Controllers that start at the time of the check get a few minutes."""
    await add(hass, fpp)
    await add(hass, second)
    fpp.off = second.off = True
    await move(hass, freezer, before(30))
    assert hass.states.get(CHECK).state == "checking"
    await move(hass, freezer, before(29))
    assert told == []
    fpp.off = second.off = False
    await move(hass, freezer, before(28))
    assert [event["ready"] for event in told] == [True]


async def set_up_outlets(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp
) -> list[MockConfigEntry]:
    for name in ("one", "two"):
        hass.states.async_set(f"switch.{name}", "off", {"friendly_name": name})
    entries = [
        await add(hass, fpp, options={"power_switch": "switch.one"}),
        await add(hass, second, options={"power_switch": "switch.two"}),
    ]
    fpp.off = second.off = True
    for entry in entries:
        for _ in range(3):
            await entry.runtime_data.status.async_refresh()
    return entries


async def test_time_to_start(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, freezer, told
) -> None:
    """The check waits until the outlets have been on for five minutes."""
    entry, garage = await set_up_outlets(hass, fpp, second)
    hass.config_entries.async_update_entry(
        entry, options=entry.options | {"check_minutes": 15}
    )
    await move(hass, freezer, before(15))
    hass.states.async_set("switch.one", "on")
    await move(hass, freezer, before(14.5))
    hass.states.async_set("switch.two", "on")
    await move(hass, freezer, before(13))
    state = hass.states.get(CHECK)
    assert (state.state, state.attributes["problems"]) == ("checking", [])
    until = (before(14.5) + timedelta(minutes=5)).isoformat()
    assert state.attributes["waits_until"] == until
    # Nobody hears about it in the meantime, and the logs do not have it either.
    journals = hass.data[DATA_JOURNALS]
    fpp.off = False
    await entry.runtime_data.status.async_refresh()
    assert is_there(entry) and not is_there(garage)
    assert controller_problems(hass, [garage])[0] == ["Garage is still starting"]
    assert journals._problems(entry, True) == {}
    await move(hass, freezer, before(9.6))
    assert hass.states.get(CHECK).state == "checking" and told == []
    second.off = False
    await move(hass, freezer, before(9.4))
    assert [event["ready"] for event in told] == [True]
    assert hass.states.get(CHECK).state == "ready"
    assert hass.states.get(CHECK).attributes["waits_until"] is None


async def test_does_not_start(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, freezer, told
) -> None:
    """After that time, it is a problem at once."""
    await set_up_outlets(hass, fpp, second)
    for name in ("one", "two"):
        hass.states.async_set(f"switch.{name}", "on")
    fpp.off = False
    freezer.move_to(before(30))
    hass.states.async_set("switch.two", "off")
    hass.states.async_set("switch.two", "on")
    await move(hass, freezer, before(30))
    await move(hass, freezer, before(25.1))
    assert told == []
    await move(hass, freezer, before(24.9))
    (event,) = told
    assert event["problems"] == ["Garage cannot be reached"]


async def test_power_just_before_the_show(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, freezer, told, hass_admin_user
) -> None:
    """The last look does not wait."""
    await set_up_outlets(hass, fpp, second)
    await move(hass, freezer, before(30))
    await move(hass, freezer, before(24.9))
    assert not told.pop()["ready"]
    await move(hass, freezer, before(4))
    for name in ("one", "two"):
        hass.states.async_set(f"switch.{name}", "on")
    fpp.off = False
    for minutes in (3, 2):
        await move(hass, freezer, before(minutes))
        assert hass.states.get(CHECK).state == "checking"
    assert not told
    # Someone who asks in the meantime sees the result, and keeps it.
    user = Context(user_id=hass_admin_user.id)
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.fpp_check_show_now"},
        blocking=True,
        context=user,
    )
    await move(hass, freezer, before(1.8))
    state = hass.states.get(CHECK)
    assert (state.state, state.attributes["problems"]) == (
        "not_ready",
        ["Garage is still starting"],
    )
    assert not told
    await move(hass, freezer, before(1.4))
    (event,) = told
    assert event["problems"] == ["Garage is still starting"]


async def test_everything_restarts(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, freezer, told, hass_admin_user
) -> None:
    """On the way back, there are several problems that are over in a moment."""
    await add(hass, fpp)
    await add(hass, second)
    await move(hass, freezer, before(30))
    assert [event["ready"] for event in told] == [True]
    user = Context(user_id=hass_admin_user.id)
    for off, running in ((True, True), (False, False), (False, True), (False, True)):
        fpp.off = second.off = off
        fpp.running = second.running = running
        freezer.tick(60)
        await move(hass, freezer, dt_util.utcnow())
        # Someone who looks again and again sees the result right there.
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": "button.fpp_check_show_now"},
            blocking=True,
            context=user,
        )
        await hass.async_block_till_done()
        assert hass.states.get(CHECK).state == (
            "ready" if running and not off else "not_ready"
        )
    assert len(told) == 1


async def test_already_told(
    hass: HomeAssistant, hass_storage, fpp: FakeFpp, freezer, told
) -> None:
    """After a restart of Home Assistant, not again."""
    entry = await add(hass, fpp)
    await move(hass, freezer, before(30))
    assert len(told) == 1
    old = hass.data[DATA_CHECKS]
    old._save()
    freezer.tick(60)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    old._stop(entry.entry_id)
    checks = hass.data[DATA_CHECKS] = ShowChecks(hass)
    await checks.async_load()
    checks.async_start()
    for minutes in (28, 27, 20, 1.4):
        await move(hass, freezer, before(minutes))
    assert len(told) == 1


async def test_player_stays_off(
    hass: HomeAssistant, hass_storage, fpp: FakeFpp, freezer, told
) -> None:
    """Home Assistant restarted while the player was off."""
    entry = await add(hass, fpp)
    fpp.off = True
    await hass.config_entries.async_unload(entry.entry_id)
    old = hass.data[DATA_CHECKS]
    old._save()
    freezer.tick(60)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    old._stop(entry.entry_id)
    checks = hass.data[DATA_CHECKS] = ShowChecks(hass)
    await checks.async_load()
    checks.async_start()
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state.value == "setup_retry"
    await move(hass, freezer, before(30))
    await move(hass, freezer, before(26))
    assert told == []
    await move(hass, freezer, before(24.9))
    (event,) = told
    assert event["problems"] == ["FPP cannot be reached"]
    assert event["start"] == START.isoformat()
    assert event["device_id"]
    # It says so once, not every minute.
    await move(hass, freezer, before(20))
    assert len(told) == 1


async def test_problems(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, freezer, told
) -> None:
    fpp.plugins = ["remote-falcon"]
    fpp.listener = listener(remotePlaylist="Jukebox", lastHeartbeat={"ok": False})
    fpp.ports = [{"name": "Port 1", "enabled": True, "status": False, "ma": 0}]
    second.sequences = ["Carol of the Bells"]
    second.test = ["1000", "RGB Chase", "1-3", "R-G-B"]
    await add(hass, fpp)
    await add(hass, second)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.fpp_check_show_now"}, blocking=True
    )
    assert told[0]["problems"] == [
        "Fuse tripped on FPP: Port 1",
        "A light test is still running on Garage",
        "Remote Falcon: Remote Falcon does not answer",
        "The playlist Jukebox does not exist",
        "Garage does not have Wizards",
    ]


async def test_songs_not_on_phones_yet(
    hass: HomeAssistant, fpp: FakeFpp, monkeypatch: pytest.MonkeyPatch, told
) -> None:
    """The show can start, but its listeners would miss a song."""
    monkeypatch.setattr(api, "PULSEMESH_PORT", fpp.port)
    fpp.plugins = ["fpp-PulseMesh"]
    fpp.pulsemesh = connector2(
        readiness=[{"media_name": "Wizards.mp3", "state": "not_ready"}]
    )
    await add(hass, fpp)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.fpp_check_show_now"}, blocking=True
    )
    assert told[0]["problems"] == []
    assert "PulseMesh cannot play these yet: Wizards" in told[0]["notes"]


async def test_schedule_turned_off(
    hass: HomeAssistant, fpp: FakeFpp, freezer, told
) -> None:
    entry = await add(hass, fpp)
    fpp.scheduler_enabled = 0
    await entry.runtime_data.status.async_refresh()
    await entry.runtime_data.system.async_refresh()
    await move(hass, freezer, before(30))
    await move(hass, freezer, before(24.9))
    assert told[0]["problems"] == [
        "The schedule is turned off in FPP, so nothing will start"
    ]
    # One warning is enough.
    await move(hass, freezer, START + timedelta(minutes=2))
    assert hass.states.get(CHECK).attributes["next_check"] is None


async def test_back_to_back(hass: HomeAssistant, fpp: FakeFpp, freezer, told) -> None:
    """A show that follows another needs no check."""
    start = int(START.timestamp())
    fpp.shows = [
        ("Halloween", start, start + 3600),
        ("Late", start + 3600, start + 7200),
    ]
    await add(hass, fpp)
    await move(hass, freezer, START + timedelta(minutes=1))
    assert hass.states.get(CHECK).attributes["next_show"] == "Late"
    assert hass.states.get(CHECK).attributes["next_check"] is None


async def test_options_on_the_card(
    hass: HomeAssistant, fpp: FakeFpp, freezer, told, hass_ws_client, hass_admin_user
) -> None:
    entry = await add(hass, fpp, options={"song_names": "tags"})
    client = await hass_ws_client(hass)

    async def ask(**data: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": "fpp/check_options", "entity_id": "media_player.fpp", **data}
        )
        return await client.receive_json()

    options = {
        "check_minutes": 30,
        "notify": [],
        "alert_ready": True,
        "alert_not_ready": True,
        "alert_problems": True,
        "alert_updates": True,
    }
    assert (await ask())["result"] == options

    # A new time counts at once, without setting up the controller again.
    setups = entry.runtime_data
    options |= {"check_minutes": 45, "notify": ["notify.phone"], "alert_ready": False}
    assert (await ask(options=options))["result"] == options
    assert entry.options == {"song_names": "tags", **options}
    assert entry.runtime_data is setups
    attributes = hass.states.get(CHECK).attributes
    assert attributes["next_check"] == before(45).isoformat()

    # A card from before does not know all of them, and changes no others.
    old = {key: options[key] for key in options if key != "alert_problems"}
    assert (await ask(options=options | {"alert_problems": False}))["success"]
    assert (await ask(options=old))["result"]["alert_problems"] is False

    # Turned off while it waits for a controller
    fpp.off = True
    await move(hass, freezer, before(44.9))
    assert hass.states.get(CHECK).state in ("checking", "unavailable")
    await ask(options=options | {"check_minutes": 0})
    checks = hass.data[DATA_CHECKS]
    assert checks.get(entry).result is None
    assert not checks.is_busy(entry)
    assert checks.next_check(entry) is None
    assert told == []

    for wrong in ({"check_minutes": 241}, {"notify": ["light.phone"]}):
        assert not (await ask(options=options | wrong))["success"]
    hass_admin_user.groups = []
    hass_admin_user.mock_policy({"entities": True})
    assert (await ask())["success"]
    assert (await ask(options=options))["error"]["code"] == "unauthorized"
    assert entry.options["check_minutes"] == 0


async def test_alert(hass: HomeAssistant, phone) -> None:  # noqa: F811
    sent = await phone("show_check")  # noqa: F811
    data = {
        "name": "FPP",
        "ready": False,
        "problems": ["Garage cannot be reached", "Fuse tripped on FPP: Port 3"],
        "notes": ["FPP: Something"],
        "show": "Christmas",
        "start": (dt_util.utcnow() + timedelta(minutes=30, seconds=20)).isoformat(),
    }
    hass.bus.async_fire(EVENT_SHOW_CHECK, data)
    await hass.async_block_till_done()
    message = sent.pop()
    assert message["title"] == "The show is not ready"
    assert message["message"] == (
        "Garage cannot be reached\nFuse tripped on FPP: Port 3\n"
        "Christmas starts in 30 minutes.\nGood to know: FPP: Something"
    )
    hass.bus.async_fire(
        EVENT_SHOW_CHECK, data | {"ready": True, "problems": [], "notes": []}
    )
    await hass.async_block_till_done()
    assert sent.pop()["title"] == "Ready for the show"


async def test_weak_wifi(hass: HomeAssistant, fpp: FakeFpp, told) -> None:
    """It may still work, so it is no more than good to know."""
    fpp.restart_flag = 0
    fpp.wifi = [{"interface": "wlan0", "level": -84, "unit": "dBm", "desc": "weak"}]
    fpp.warnings = ["Something harmless"]
    entry = await add(hass, fpp, options={"ignored_warnings": ["Something harmless"]})
    for _ in range(2):
        await entry.runtime_data.system.async_refresh()
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.fpp_check_show_now"}, blocking=True
    )
    assert told[0]["ready"] is True
    assert told[0]["notes"] == ["The Wi-Fi of FPP is weak (-84 dBm)"]


async def test_choose_outlet(
    hass: HomeAssistant, fpp: FakeFpp, hass_ws_client, hass_admin_user
) -> None:
    entry = await add(hass, fpp)
    client = await hass_ws_client(hass)
    events: list[dict[str, Any]] = []

    async def ask(kind: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"fpp/{kind}", **data})
        while (answer := await client.receive_json())["type"] != "result":
            events.append(answer["event"])
        return answer

    assert (await ask("power"))["success"]
    known = (await client.receive_json())["event"]
    device = next(iter(known))
    assert known[device]["outlet"] is None
    assert [
        (item["key"], item["name"], item["props"], item["outlet"])
        for item in known[device]["receivers"]
    ] == [
        ("45", "45-48 A", ["Tree 1"], None),
        ("45B", "45-48 B", ["Tree 5"], None),
    ]
    choice = {"device_id": device, "outlet": "switch.outlet"}
    assert (await ask("power/choose", **choice))["success"]
    assert entry.options == {"power_switch": "switch.outlet"}
    assert events[-1][device]["outlet"] == "switch.outlet"
    for receiver in ("45", "45B"):
        assert (await ask("power/choose", **choice, receiver=receiver))["success"]
    assert entry.options["receiver_power"] == {
        "45": "switch.outlet",
        "45B": "switch.outlet",
    }
    assert events[-1][device]["receivers"][1]["outlet"] == "switch.outlet"
    always = choice | {"outlet": "always"}
    assert (await ask("power/choose", **always))["success"]
    assert (await ask("power/choose", **always, receiver="45"))["success"]
    assert entry.options == {
        "always_powered": True,
        "receiver_power": {"45": "always", "45B": "switch.outlet"},
    }
    assert events[-1][device]["outlet"] == "always"
    assert hass.states.get("binary_sensor.fpp_receiver_45_48_a").state == "on"
    assert (await ask("power/choose", **choice))["success"]
    assert "always_powered" not in entry.options
    nothing = choice | {"outlet": None}
    assert (await ask("power/choose", **nothing))["success"]
    assert (await ask("power/choose", **nothing, receiver="45"))["success"]
    assert entry.options == {"receiver_power": {"45B": "switch.outlet"}}
    assert (await ask("power/choose", **nothing, receiver="45B"))["success"]
    assert entry.options == {}

    for wrong in ({"device_id": "x"}, {"receiver": "33"}):
        answer = await ask("power/choose", **choice | wrong)
        assert answer["error"]["code"] == "not_found"
    assert not (await ask("power/choose", **choice | {"outlet": "lock.door"}))[
        "success"
    ]
    hass_admin_user.groups = []
    assert (await ask("power/choose", **choice))["error"]["code"] == "unauthorized"


async def test_outlet_is_off(hass: HomeAssistant, fpp: FakeFpp, freezer, told) -> None:
    """The check tells why there is no answer."""
    entry = await add(hass, fpp, options={"power_switch": "switch.outlet"})
    hass.states.async_set("switch.outlet", "off", {"friendly_name": "Porch outlet"})
    fpp.off = True
    await move(hass, freezer, before(29.9))
    await move(hass, freezer, before(24.9))
    assert told[-1]["problems"] == ["FPP has no power: Porch outlet is off"]
    # An outlet that does not answer may well be on.
    hass.states.async_set("switch.outlet", "unavailable")
    await move(hass, freezer, before(20))
    assert "FPP cannot be reached" in hass.data[DATA_CHECKS].get(entry).problems


async def test_receivers(hass: HomeAssistant, fpp: FakeFpp, freezer, told) -> None:
    """They cannot tell whether they have power, but their outlets can."""
    outlet = "switch.yard"
    hass.states.async_set(outlet, "on", {"friendly_name": "Yard"})
    options = {"receiver_power": {"45": outlet, "45B": outlet}, "use_mqtt": False}
    entry = await add(hass, fpp, options=options)
    first, second = (f"binary_sensor.fpp_receiver_45_48_{x}" for x in "ab")
    state = hass.states.get(first)
    assert state.state == "on"
    assert state.name == "FPP Receiver 45-48 A"
    assert state.attributes["props"] == ["Tree 1"]
    assert state.attributes["ports"] == ["45A"]

    hass.states.async_set(outlet, "off", {"friendly_name": "Yard"})
    await hass.async_block_till_done()
    assert hass.states.get(first).state == hass.states.get(second).state == "off"
    await move(hass, freezer, before(29.9))
    await move(hass, freezer, before(24.9))
    assert told[-1]["problems"] == [
        "Receivers 45-48 A, 45-48 B of FPP have no power: Yard is off"
    ]
    hass.config_entries.async_update_entry(
        entry, options={"receiver_power": {"45": outlet}, "use_mqtt": False}
    )
    await hass.async_block_till_done()
    assert hass.states.get(second).state == "unknown"
    await move(hass, freezer, before(20))
    problems = hass.data[DATA_CHECKS].get(entry).problems
    assert problems == ["Receiver 45-48 A of FPP has no power: Yard is off"]

    # The controller goes off, but the receiver has an outlet of its own.
    fpp.off = True
    for _ in range(5):
        freezer.tick(15)
        await entry.runtime_data.status.async_refresh()
        await entry.runtime_data.system.async_refresh()
    hass.states.async_set(outlet, "on")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.fpp_status").state == "unavailable"
    assert hass.states.get(first).state == "on"
    fpp.off = False

    # Someone takes the second one out of FPP's setup.
    outputs = deepcopy(fpp.strings)
    for port in outputs["channelOutputs"][0]["outputs"]:
        if port.pop("virtualStringsB", None):
            port["differentialType"] = 1
    fpp.strings = outputs
    await entry.runtime_data.status.async_refresh()
    await entry.runtime_data.system.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(second) is None
    assert hass.states.get(first).state == "on"
