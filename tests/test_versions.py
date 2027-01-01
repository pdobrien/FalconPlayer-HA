"""Newer versions of FPP and its plugins."""

from datetime import UTC, datetime, timedelta

from homeassistant.components.update import DOMAIN as UPDATE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp.versions import (
    DATA_VERSIONS,
    newest_release,
    numbers,
    read_notes,
)

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import MockConfigEntry, async_fire_time_changed
from .test_alerts import PHONE, sent  # noqa: F401

NEWER = {
    "branchUpgradeAvailable": True,
    "branchUpgradeTarget": "v10.6",
    "branchUpgradeVersion": "10.6",
    "commitUpdateAvailable": False,
    "remoteCommit": "",
}
SAME = NEWER | {"branchUpgradeAvailable": False, "branchUpgradeVersion": ""}


def plugins(*waiting: str, unchecked: tuple[str, ...] = (), busy: bool = False):
    """What FPP 10 tells about its plugins."""
    return {
        "plugins": list(waiting),
        "unchecked": list(unchecked),
        "sweep": {"result": "in-progress" if busy else "ok"},
    }


async def ask(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Ask a controller right away."""
    await hass.data[DATA_VERSIONS].async_ask(entry)
    await hass.async_block_till_done()


def update(hass: HomeAssistant, name: str = "fpp_software"):
    """Return the update entity."""
    return hass.states.get(f"{UPDATE}.fpp_{name}")


async def test_new_release(hass: HomeAssistant, fpp: FakeFpp, hass_ws_client) -> None:
    fpp.version, fpp.newer, fpp.newer_plugins = "10.5.1", NEWER, plugins()
    fpp.remote_git = "abc"
    entry = await add(hass, fpp)
    assert update(hass).state == "off"  # what FPP tells anyway
    assert hass.states.get("binary_sensor.fpp_fpp_update").state == "off"
    await ask(hass, entry)
    state = update(hass)
    assert state.state == "on"
    assert state.attributes["installed_version"] == "10.5.1"
    assert state.attributes["latest_version"] == "10.6"
    assert state.attributes["release_url"].endswith("/releases/tag/10.6")
    assert hass.states.get("binary_sensor.fpp_fpp_update").state == "on"
    client = await hass_ws_client()
    await client.send_json_auto_id(
        {"type": "update/release_notes", "entity_id": state.entity_id}
    )
    assert "What is in 10.6" in str((await client.receive_json())["result"])

    await client.send_json_auto_id({"type": "fpp/power"})
    await client.receive_json()
    (told,) = (await client.receive_json())["event"].values()
    (one,) = told["updates"]
    assert one["latest"] == "10.6"
    assert one["entity_id"] == state.entity_id
    assert "notes" not in one

    # It stays known while the controller is off.
    fpp.off = True
    await entry.runtime_data.system.async_refresh()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=2))
    await hass.async_block_till_done()
    assert update(hass).state == "on"

    # Someone installed it.
    fpp.off, fpp.version, fpp.newer = False, "10.6", SAME
    await entry.runtime_data.system.async_refresh()
    await hass.async_block_till_done()
    assert update(hass).state == "off"
    assert update(hass).attributes["installed_version"] == "10.6"


async def test_fixes(hass: HomeAssistant, fpp: FakeFpp) -> None:
    commit = "ece480e86b7dd8f2d013248e8f99bb0e8baac197"
    fpp.version, fpp.newer_plugins = "10.5.1", plugins()
    fpp.newer = SAME | {"commitUpdateAvailable": True, "remoteCommit": commit}
    entry = await add(hass, fpp)
    await ask(hass, entry)
    state = update(hass)
    assert state.state == "on"
    assert state.attributes["latest_version"] == "Fixes for 10.5 (ece480e86)"
    assert state.attributes["release_url"].endswith("/commits/v10.5")
    # FPP could not find out, so what was known stays.
    fpp.newer = SAME | {"checked": False}
    await ask(hass, entry)
    assert update(hass).state == "on"
    fpp.newer = SAME
    await ask(hass, entry)
    assert update(hass).state == "off"


async def test_plugins(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.version, fpp.newer = "10.5.1", SAME
    fpp.plugins = ["remote-falcon", "fpp-brightness"]
    fpp.newer_plugins = plugins(unchecked=("remote-falcon", "fpp-brightness"))
    fpp.plugin_notes = {
        "remote-falcon": {
            "release": {
                "name": "Version 5",
                "body": "- Faster",
                "html_url": "https://github.com/someone/remote-falcon/releases/5",
            }
        }
    }
    entry = await add(hass, fpp)
    await ask(hass, entry)
    assert update(hass, "remote_falcon").state == "unknown"
    fpp.newer_plugins = plugins("remote-falcon")
    await ask(hass, entry)
    state = update(hass, "remote_falcon")
    assert state.state == "on"
    assert state.attributes["release_url"].endswith("/releases/5")
    assert state.attributes["supported_features"]
    assert update(hass, "fpp_brightness").state == "off"

    # Skipped until it is installed, and then told again.
    await hass.services.async_call(
        UPDATE, "skip", {"entity_id": state.entity_id}, blocking=True
    )
    assert update(hass, "remote_falcon").state == "off"
    versions = hass.data[DATA_VERSIONS]
    assert versions.async_waiting(entry) == []
    fpp.newer_plugins = plugins()
    await ask(hass, entry)
    fpp.newer_plugins = plugins("remote-falcon")
    await ask(hass, entry)
    assert update(hass, "remote_falcon").state == "on"

    fpp.plugins = ["fpp-brightness"]
    fpp.newer_plugins = plugins()
    await ask(hass, entry)
    assert update(hass, "remote_falcon") is None
    assert er.async_get(hass).async_get("update.fpp_remote_falcon") is None
    assert update(hass, "fpp_brightness").state == "off"


async def test_no_notes(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """FPP reaches one server and not the other, so it tries again."""
    fpp.version, fpp.newer = "10.5.1", SAME
    fpp.plugins, fpp.newer_plugins = ["remote-falcon"], plugins("remote-falcon")
    fpp.plugin_notes = {"remote-falcon": {}}
    entry = await add(hass, fpp)
    await ask(hass, entry)
    state = update(hass, "remote_falcon")
    assert state.state == "on"
    assert state.attributes["supported_features"] == 0
    fpp.plugin_notes = {"remote-falcon": {"text": "Better"}}
    await ask(hass, entry)
    assert update(hass, "remote_falcon").attributes["supported_features"]


async def test_before_fpp_10(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    fpp.plugins = ["remote-falcon", "fpp-brightness"]
    fpp.releases = ["nightly", "10.6", "10.10-beta1", "9.5.3", "8.5"]
    fpp.pullable = ["remote-falcon"]
    entry = await add(hass, fpp)
    await ask(hass, entry)
    assert update(hass).attributes["latest_version"] == "10.6"
    (waiting, plugin) = hass.data[DATA_VERSIONS].async_waiting(entry)
    assert waiting.major
    assert waiting.notes == "What is in 10.6"
    assert plugin.key == "remote-falcon"
    assert update(hass, "fpp_brightness").state == "off"

    # Without the internet, so as not to trouble GitHub
    fpp.requests.clear()
    fpp.fetched = set()
    await ask(hass, entry)
    assert update(hass, "remote_falcon").state == "off"
    assert not any("releases" in path for _, path in fpp.requests)
    assert not any(method == "POST" for method, _ in fpp.requests)

    freezer.tick(timedelta(hours=25))
    await ask(hass, entry)
    assert update(hass, "remote_falcon").state == "on"
    freezer.tick(timedelta(hours=25))
    fpp.pullable = fpp.releases = None  # no internet
    await ask(hass, entry)
    assert update(hass, "remote_falcon").state == "on"
    assert update(hass).state == "on"


async def test_when_to_ask(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    freezer.move_to("2026-12-20 12:00:00+00:00")
    fpp.version, fpp.newer, fpp.newer_plugins = "10.5.1", SAME, plugins()
    fpp.scheduled = int(datetime(2026, 12, 20, 22, 30, tzinfo=UTC).timestamp())
    await add(hass, fpp)

    async def later(minutes: int) -> int:
        """Return how often FPP was asked in that time."""
        fpp.requests.clear()
        for _ in range(minutes // 5):
            freezer.tick(timedelta(minutes=5, seconds=1))
            async_fire_time_changed(hass)
            await hass.async_block_till_done(wait_background_tasks=True)
        return fpp.requests.count(("GET", "system/updateStatus"))

    assert await later(10) == 1
    assert await later(300) == 0
    assert await later(70) == 1
    # Until it is installed, more often
    fpp.newer = NEWER
    assert await later(6 * 60) == 1
    assert await later(65) == 1
    # Not while something plays
    fpp.play("Christmas Show")
    assert await later(120) == 0
    fpp.idle()
    assert await later(10) == 1


async def test_before_a_show(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    """Controllers that only have power around the show are asked after it."""
    fpp.version, fpp.newer, fpp.newer_plugins = "10.5.1", SAME, plugins()
    entry = await add(hass, fpp)
    versions = hass.data[DATA_VERSIONS]
    for day in range(4):
        freezer.move_to(now := datetime(2026, 12, 20 + day, 22, 15, tzinfo=UTC))
        fpp.scheduled = int((now + timedelta(minutes=15)).timestamp())
        await entry.runtime_data.status.async_refresh()
        # Unless there is never time after it
        assert versions._is_time(entry) is (day > 2)


async def test_busy(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    """FPP is still looking, so ask again soon, but not forever."""
    fpp.version, fpp.newer, fpp.newer_plugins = "10.5.1", SAME, plugins(busy=True)
    fpp.scheduled = 0
    await add(hass, fpp)
    fpp.requests.clear()
    for _ in range(12):
        freezer.tick(timedelta(minutes=5, seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert fpp.requests.count(("GET", "plugin/updateStatus")) == 4


async def test_message(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    sent,  # noqa: F811
    freezer,
) -> None:
    for fake in (fpp, second):
        fake.version, fake.newer, fake.newer_plugins = "10.5.1", NEWER, plugins()
    fpp.plugins = ["remote-falcon"]
    fpp.newer_plugins = plugins("remote-falcon")
    entry = await add(hass, fpp, options={"notify": [PHONE]})
    other = await add(hass, second)
    versions = hass.data[DATA_VERSIONS]
    await ask(hass, entry)
    await ask(hass, other)
    now = dt_util.now()
    at = now.replace(hour=9, minute=59, second=0) + timedelta(days=1)
    freezer.move_to(at)
    async_fire_time_changed(hass, at)
    await hass.async_block_till_done()
    assert sent == []
    freezer.move_to(at := at + timedelta(minutes=1))
    async_fire_time_changed(hass, at)
    await hass.async_block_till_done()
    ((target, title, text),) = sent
    assert (target, title) == (PHONE, "Updates for the light show")
    assert text.split("\n")[:2] == [
        "FPP 10.6: FPP and Garage",
        "Plugin Remote Falcon: FPP",
    ]
    versions.async_tell()
    await hass.async_block_till_done()
    assert len(sent) == 1  # once is enough

    # Installed, and then there is another one.
    fpp.newer_plugins = plugins()
    await ask(hass, entry)
    fpp.newer_plugins = plugins("remote-falcon")
    await ask(hass, entry)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "alert_updates": False}
    )
    versions.async_tell()
    await hass.async_block_till_done()
    assert len(sent) == 1
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "alert_updates": True}
    )
    versions.async_tell()
    await hass.async_block_till_done()
    assert sent[1][2].startswith("Plugin Remote Falcon: FPP\n")


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("v10.5-3-gabc", (10, 5, 0)),
        ("9.5.3-19-g7338708d2", (9, 5, 3)),
        ("Unknown", None),
        (None, None),
    ],
)
def test_numbers(version: str | None, expected: tuple[int, ...] | None) -> None:
    assert numbers(version) == expected


def test_texts() -> None:
    assert newest_release(["9.9", "10.10", "10.9.1", "11.0-beta"]) == "10.10"
    assert newest_release(["nightly"]) is None
    commits = [{"subject": "Fix it", "date": "2026-12-01"}, {}]
    assert read_notes({"pending": commits}) == ("- Fix it (2026-12-01)", None)
    assert read_notes({"text": "Hello"}) == ("Hello", None)
    release = {"tag_name": "1.2", "html_url": "javascript:alert(1)"}
    assert read_notes({"release": release}) == ("## 1.2", None)
    assert read_notes({"release": None}) == (None, None)
