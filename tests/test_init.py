"""Status, control, and what happens when things go wrong."""

from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp.const import DOMAIN
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.sensor import Steady

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import async_fire_mqtt_message, async_fire_time_changed

PLAYER = "media_player.fpp"


def test_steady() -> None:
    """What only flickers is not told, but what moves slowly is."""
    volts = Steady("V")
    values = [12.02, 12.08, 12.0, 12.12, 12.05, None, 12.05, 11.96, 11.95]
    assert [volts(value) for value in values] == [
        *(12.02, 12.02, 12.02, 12.12, 12.12),
        *(None, 12.05, 12.05, 11.95),
    ]
    # Anything else stays as it is.
    amps = Steady("mA")
    assert [amps(value) for value in (1, 2, 2, 1)] == [1, 2, 2, 1]


async def call(hass: HomeAssistant, domain: str, name: str, response=False, **data):
    data.setdefault("entity_id", PLAYER)
    return await hass.services.async_call(
        domain, name, data, blocking=True, return_response=response
    )


async def later(hass: HomeAssistant, seconds: float = 1) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


def state(hass: HomeAssistant, entity_id: str) -> str:
    result = hass.states.get(entity_id)
    assert result is not None, sorted(hass.states.async_entity_ids())
    return result.state


async def test_entities(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.warnings = ["Low disk space"]
    entry = await add(hass, fpp)
    assert state(hass, PLAYER) == "idle"
    assert state(hass, "sensor.fpp_status") == "idle"
    assert state(hass, "sensor.fpp_mode") == "player"
    assert state(hass, "sensor.fpp_playlist") == "unknown"
    assert state(hass, "sensor.fpp_next_scheduled_playlist") == "Christmas Show"
    assert state(hass, "sensor.fpp_next_scheduled_start").startswith("2026-12-27T")
    assert state(hass, "sensor.fpp_storage_used") == "75.0"
    cpu = hass.states.get("sensor.fpp_cpu_temperature")
    assert cpu.attributes["state_class"] == "measurement"
    assert cpu.attributes["device_class"] == "temperature"
    assert hass.states.get("sensor.fpp_input").attributes["device_class"] == "voltage"
    assert state(hass, "binary_sensor.fpp_playing") == "off"
    assert state(hass, "binary_sensor.fpp_fpp_service") == "on"
    assert state(hass, "binary_sensor.fpp_power_supply") == "off"
    assert state(hass, "binary_sensor.fpp_restart_needed") == "on"
    warnings = hass.states.get("binary_sensor.fpp_warnings")
    assert warnings.state == "on"
    assert warnings.attributes["warnings"] == ["Low disk space"]
    assert hass.states.get("button.fpp_preset_garage_on")
    assert hass.states.get("button.fpp_preset_lights_50")

    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert (device.model, device.sw_version) == ("PocketBeagle2", "9.5.3")
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert sorted(e.entity_id for e in entities if e.disabled) == [
        "button.fpp_shut_down",
        "button.fpp_switch_to_remote_mode",
    ]
    assert state(hass, "sensor.fpp_cpu_usage") == "12.5"
    assert state(hass, "binary_sensor.fpp_mqtt") == "unknown"

    diagnostics = str(await async_get_config_entry_diagnostics(hass, entry))
    assert fpp.uuid not in diagnostics
    assert "127.0.0.1" not in diagnostics

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_nothing_scheduled(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.scheduled = 0
    fpp.presets = None
    await add(hass, fpp)
    assert state(hass, "sensor.fpp_next_scheduled_playlist") == "unknown"
    assert state(hass, "sensor.fpp_next_scheduled_start") == "unknown"


async def test_playback(hass: HomeAssistant, fpp: FakeFpp) -> None:
    await add(hass, fpp)
    with pytest.raises(ServiceValidationError, match="Nothing has played yet"):
        await call(hass, "media_player", "media_play")
    await call(hass, "media_player", "select_source", source="Halloween")
    assert fpp.calls[-1] == ("Start Playlist", ["Halloween", "false", "false", "false"])
    await later(hass)
    player = hass.states.get(PLAYER)
    assert player.state == "playing"
    assert player.attributes["source"] == "Halloween"
    assert player.attributes["media_title"] == "Carol"
    assert player.attributes["media_duration"] == 180
    assert player.attributes["playlist_item"] == 2
    assert player.attributes["source_list"] == ["Christmas Show", "Halloween"]
    assert state(hass, "binary_sensor.fpp_playing") == "on"

    for service, command, expected in (
        ("media_pause", "Pause Playlist", "paused"),
        ("media_play", "Resume Playlist", "playing"),
        ("media_next_track", "Next Playlist Item", "playing"),
        ("media_previous_track", "Prev Playlist Item", "playing"),
        ("media_stop", "Stop Now", "idle"),
    ):
        await call(hass, "media_player", service)
        await later(hass)
        assert fpp.calls[-1] == (command, [])
        assert state(hass, PLAYER) == expected

    await call(hass, "media_player", "media_play")  # starts what played last
    assert fpp.calls[-1][1][0] == "Halloween"
    await call(hass, "media_player", "volume_set", volume_level=0.29)
    assert fpp.calls[-1] == ("Volume Set", ["29"])

    play = {"media_content_type": "playlist"}
    for enqueue, command in (
        ("next", "Insert Playlist After Current"),
        ("play", "Insert Playlist Immediate"),
    ):
        await call(
            hass,
            "media_player",
            "play_media",
            media_content_id="Wizards",
            enqueue=enqueue,
            **play,
        )
        assert fpp.calls[-1] == (command, ["Wizards.fseq"])


async def test_position_is_stable(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    fpp.play("Halloween")
    entry = await add(hass, fpp)
    before = hass.states.get(PLAYER)
    for elapsed in (10, 21, 30):
        freezer.tick(10)
        fpp.elapsed = elapsed
        await entry.runtime_data.status.async_refresh()
    assert hass.states.get(PLAYER) is before  # nothing written while it plays on
    fpp.elapsed = 100
    await entry.runtime_data.status.async_refresh()
    assert hass.states.get(PLAYER).attributes["media_position"] == 100
    fpp.elapsed = 0
    fpp.song = "Wizards.mp3"
    await entry.runtime_data.status.async_refresh()
    assert hass.states.get(PLAYER).attributes["media_position"] == 0


async def test_actions(hass: HomeAssistant, fpp: FakeFpp) -> None:
    await add(hass, fpp)
    await call(
        hass,
        "fpp",
        "start_playlist",
        playlist="Christmas Show",
        repeat=True,
        start_item=3,
    )
    assert fpp.calls[-1] == (
        "Start Playlist At Item",
        ["Christmas Show", "3", "true", "false", "false"],
    )
    for when, expected in (
        ("now", ("Stop Now", [])),
        ("after_item", ("Stop Gracefully", ["false"])),
        ("after_loop", ("Stop Gracefully", ["true"])),
    ):
        await call(hass, "fpp", "stop_playlist", when=when)
        assert fpp.calls[-1] == expected

    with pytest.raises(ServiceValidationError, match="no playlist or sequence"):
        await call(hass, "fpp", "start_playlist", playlist="Easter")
    fpp.playlists.append("Easter")  # created a moment ago
    await call(hass, "fpp", "start_playlist", playlist="Easter")
    assert fpp.calls[-1][1][0] == "Easter"

    result = await call(
        hass,
        "fpp",
        "run_command",
        True,
        command="Volume Set",
        arguments=[55],
    )
    assert result == {PLAYER: {"result": "OK"}}
    assert fpp.calls[-1] == ("Volume Set", ["55"])
    with pytest.raises(HomeAssistantError, match="No Command: Nope"):
        await call(hass, "fpp", "run_command", command="Nope")
    result = await call(hass, "fpp", "get_commands", True)
    assert "Stop Now" in [item["name"] for item in result[PLAYER]["commands"]]

    await call(hass, "button", "press", entity_id="button.fpp_preset_lights_50")
    assert fpp.calls[-1] == ("Trigger Command Preset", ["Lights: 50%"])


@pytest.mark.parametrize("legacy", [True, False])
async def test_restart_button(hass: HomeAssistant, fpp: FakeFpp, legacy: bool) -> None:
    """FPP 9 only takes GET here, newer releases want POST."""
    fpp.legacy_get_only = legacy
    await add(hass, fpp)
    await call(hass, "button", "press", entity_id="button.fpp_restart_fpp_service")
    assert fpp.calls == [("system/fppd/restart", [])]


async def test_repeat_needs_support(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.extra_commands = ["Set Playlist Repeat"]
    fpp.play("Halloween")
    await add(hass, fpp)
    await call(hass, "media_player", "repeat_set", repeat="all")
    await later(hass)
    assert fpp.calls[-1] == ("Set Playlist Repeat", ["true"])
    assert hass.states.get(PLAYER).attributes["repeat"] == "all"


async def test_browse(hass: HomeAssistant, fpp: FakeFpp, hass_ws_client) -> None:
    await add(hass, fpp)
    client = await hass_ws_client()
    request = {"type": "media_player/browse_media", "entity_id": PLAYER}
    await client.send_json_auto_id(request)
    root = (await client.receive_json())["result"]
    assert [child["title"] for child in root["children"]] == ["Playlists", "Sequences"]
    await client.send_json_auto_id(
        request | {"media_content_type": "library", "media_content_id": "sequences"}
    )
    folder = (await client.receive_json())["result"]
    assert folder["children"][1]["title"] == "Wizards"
    assert folder["children"][1]["media_content_id"] == "Wizards.fseq"


async def test_two_controllers_at_once(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp
) -> None:
    await add(hass, fpp)
    await add(hass, second)
    both = [PLAYER, "media_player.garage"]
    await call(hass, "fpp", "run_command", command="Stop Now", entity_id=both)
    assert fpp.calls == second.calls == [("Stop Now", [])]
    with pytest.raises(ServiceValidationError, match="remote mode"):
        await call(
            hass,
            "fpp",
            "start_playlist",
            playlist="Halloween",
            entity_id="media_player.garage",
        )


async def test_fppd_stops(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.running = False
    entry = await add(hass, fpp)
    assert entry.state is ConfigEntryState.LOADED
    assert state(hass, PLAYER) == "off"
    assert state(hass, "sensor.fpp_status") == "not_running"
    assert state(hass, "binary_sensor.fpp_fpp_service") == "off"
    assert state(hass, "button.fpp_stop_after_loop") == "unavailable"
    assert state(hass, "button.fpp_restart_fpp_service") == "unknown"
    with pytest.raises(HomeAssistantError, match="not running"):
        await call(hass, "fpp", "run_command", command="Stop Now")

    fpp.running = True
    await later(hass, 61)
    assert state(hass, PLAYER) == "idle"
    assert state(hass, "sensor.fpp_cpu_temperature") == "51.12"
    assert hass.states.get("button.fpp_preset_garage_on")


async def test_interruption(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    """Ask more often until it is over, and then as usual."""
    entry = await add(hass, fpp, options={"scan_interval": 60})
    status = entry.runtime_data.status
    updates: list[bool] = []
    entry.async_on_unload(status.async_add_listener(lambda: updates.append(True)))
    fpp.off = True
    await status.async_refresh()
    assert (status.update_interval, updates) == (timedelta(seconds=10), [])
    freezer.tick(20)
    await status.async_refresh()
    assert status.last_update_success
    fpp.off = False
    await status.async_refresh()
    assert (status.answers, status.update_interval) == (True, timedelta(seconds=60))
    assert updates == []
    # Who needs to know right away asks a few times.
    fpp.off = True
    await status.async_ask()
    assert status.last_update_success is False


async def test_unreachable(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    entry = await add(hass, fpp)
    port = fpp.port
    await fpp.stop()
    # On Wi-Fi, a missing answer is normal.
    await later(hass, 11)
    assert state(hass, PLAYER) == "idle"
    assert entry.runtime_data.status.answers is False
    freezer.tick(31)
    await later(hass, 11)
    assert state(hass, PLAYER) == "unavailable"
    assert state(hass, "sensor.fpp_cpu_temperature") == "unavailable"
    assert entry.state is ConfigEntryState.LOADED

    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert port


async def test_mqtt(hass: HomeAssistant, fpp: FakeFpp, mqtt_mock) -> None:
    fpp.settings = {"MQTTHost": "broker", "MQTTPrefix": "show"}
    entry = await add(hass, fpp)
    base = "show/falcon/player/FPP"
    assert entry.runtime_data.push.topic == base

    def polls() -> int:
        return fpp.requests.count(("GET", "fppd/status"))

    before = polls()
    fpp.play("Halloween")
    for topic, payload in (
        ("playlist/media/status", "Carol.mp3"),
        ("playlist/media/title", "Carol of the Bells"),
        ("playlist/media/artist", "Trans-Siberian Orchestra"),
        ("playlist/name/status", "Halloween"),
        ("status", "playing"),
    ):
        async_fire_mqtt_message(hass, f"{base}/{topic}", payload)
    await later(hass)
    assert polls() == before + 1  # one look for the whole burst
    player = hass.states.get(PLAYER)
    assert player.state == "playing"
    assert player.attributes["media_title"] == "Carol of the Bells"
    assert player.attributes["media_artist"] == "Trans-Siberian Orchestra"

    before = polls()
    async_fire_mqtt_message(hass, f"{base}/fppd_status", "{}")
    async_fire_mqtt_message(hass, f"{base}/status", "idle", retain=True)
    await later(hass)
    assert polls() == before
    await hass.config_entries.async_unload(entry.entry_id)


async def test_mqtt_configured_later(
    hass: HomeAssistant, fpp: FakeFpp, mqtt_mock
) -> None:
    entry = await add(hass, fpp)
    assert entry.runtime_data.push.topic is None
    fpp.settings = {"MQTTHost": "broker"}
    await later(hass, 11)
    assert entry.runtime_data.push.topic == "falcon/player/FPP"


async def test_new_version_and_preset(hass: HomeAssistant, fpp: FakeFpp) -> None:
    entry = await add(hass, fpp)
    fpp.version = "10.0"
    fpp.presets = ["Snow"]
    await later(hass, 61)
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.sw_version == "10.0"
    assert state(hass, "button.fpp_preset_snow") == "unknown"
    assert state(hass, "button.fpp_preset_garage_on") == "unavailable"


PLAYER_ONLY = (
    "sensor.garage_playlist",
    "sensor.garage_next_scheduled_start",
    "binary_sensor.garage_scheduler",
    "button.garage_stop_after_loop",
    "button.garage_restart_playlist_item",
)


async def test_remote(hass: HomeAssistant, second: FakeFpp) -> None:
    """A remote has no playlist or schedule, until it becomes a player."""
    await add(hass, second)
    assert state(hass, "sensor.garage_mode") == "remote"
    assert state(hass, "media_player.garage") == "idle"
    for entity_id in PLAYER_ONLY:
        assert hass.states.get(entity_id) is None

    second.mode = "player"
    await later(hass, 11)
    for entity_id in PLAYER_ONLY:
        assert hass.states.get(entity_id)

    second.mode = "remote"
    await later(hass, 11)
    for entity_id in PLAYER_ONLY:
        assert hass.states.get(entity_id) is None
        assert er.async_get(hass).async_get(entity_id) is None


async def test_remote_with_fppd_down(hass: HomeAssistant, second: FakeFpp) -> None:
    second.running = False
    await add(hass, second)
    assert hass.states.get("sensor.garage_playlist") is None
    second.running = True
    await later(hass, 11)
    assert hass.states.get("sensor.garage_playlist") is None
    assert state(hass, "media_player.garage") == "idle"


async def test_wifi(hass: HomeAssistant, fpp: FakeFpp) -> None:
    signal = "sensor.fpp_wi_fi_signal"
    entry = await add(hass, fpp)
    assert hass.states.get(signal) is None  # It uses a cable.

    async def become(
        *levels: int, unit: str = "dBm", times: int = 5
    ) -> tuple[str, str | None]:
        fpp.wifi = [{"interface": "x", "level": n, "unit": unit} for n in levels]
        for _ in range(times):
            await entry.runtime_data.system.async_refresh()
        await hass.async_block_till_done()
        found = hass.states.get(signal)
        return found.state, found.attributes["quality"]

    assert await become(-58) == ("-58", "good")
    assert await become(-45) == ("-45", "excellent")
    assert await become(-69) == ("-69", "fair")
    assert await become(-70) == ("-70", "weak")
    # A little better is not yet good news.
    assert await become(-68) == ("-68", "weak")
    assert await become(-66) == ("-66", "fair")
    # Not connected, and a second one that is
    assert await become(0, -55) == ("-55", "good")
    # Some adapters report much less now and then.
    assert await become(-85, times=3) == ("-55", "good")
    assert await become(-85, times=1) == ("-85", "weak")
    assert await become(-55, times=1) == ("-85", "weak")
    assert await become(-55, times=1) == ("-55", "good")
    assert await become(60, unit="pct") == ("-70", "weak")
    assert await become() == ("unknown", None)
    # Nor is one reading enough to say that it is weak.
    assert await become(-85, times=2) == ("-85", "fair")
    assert await become(-85, times=1) == ("-85", "weak")


async def test_ignored_warnings(
    hass: HomeAssistant, fpp: FakeFpp, hass_ws_client
) -> None:
    """Someone knows better than FPP that it is harmless."""
    rate = "Sequence frame rate ({} fps) is higher than the pixels can show (~{} fps)"
    ping = "Cannot ping 10.0.0.{}"
    fpp.warnings = [rate.format(40, 38.2), ping.format(14)]
    entry = await add(hass, fpp)
    entity_id = "binary_sensor.fpp_warnings"
    client = await hass_ws_client(hass)

    async def ignore(warning: str, value: bool) -> tuple[str, list[str], list[str]]:
        await client.send_json_auto_id(
            {
                "type": "fpp/ignore_warning",
                "entity_id": "media_player.fpp",
                "warning": warning,
                "ignore": value,
            }
        )
        assert (await client.receive_json())["success"]
        return look()

    def look() -> tuple[str, list[str], list[str]]:
        found = hass.states.get(entity_id)
        return (
            found.state,
            found.attributes["warnings"],
            found.attributes["ignored"],
        )

    first, second = fpp.warnings
    assert look() == ("on", [first, second], [])
    assert await ignore(first, True) == ("on", [second], [first])
    assert entry.state is ConfigEntryState.LOADED
    assert await ignore(second, True) == ("off", [], [second, first])
    # The measured numbers differ each time, but another address is another problem.
    fpp.warnings = [rate.format(50, 41), ping.format(15)]
    await entry.runtime_data.status.async_refresh()
    await hass.async_block_till_done()
    assert look() == ("on", [ping.format(15)], [rate.format(50, 41)])

    # The options can also take it back, when the warning is not there.
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "general"}
    )
    options = flow["data_schema"].schema["ignored_warnings"].config["options"]
    assert options == [first, second, ping.format(15)]
    await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {"scan_interval": 10, "use_mqtt": True, "ignored_warnings": [second]},
    )
    await hass.async_block_till_done()
    assert look()[0] == "on"
    assert len(look()[1]) == 2
    await ignore(second, False)
    assert "ignored_warnings" not in entry.options


async def test_too_old(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """Someone with an old FPP hears that it needs an update."""
    fpp.version = "8.5.1-24-gfeb557eb"
    entry = await add(hass, fpp)
    issues = ir.async_get(hass)
    key = (DOMAIN, f"old_fpp_{entry.entry_id}")
    assert issues.async_get_issue(*key).translation_placeholders == {
        "name": "FPP",
        "version": "8.5.1-24-gfeb557eb",
        "oldest": "9.5",
    }
    fpp.version = "9.5.3"
    await entry.runtime_data.system.async_refresh()
    assert issues.async_get_issue(*key) is None
