"""What the logs tell, and what stays out."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import journal as journal_module
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.journal import DATA_JOURNALS, Happening, Journal, Journals
from custom_components.fpp.logs import clean, parse_log

from .conftest import add
from .fake_fpp import FakeFpp, song
from .harness import async_fire_time_changed

ZONE = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 27, 1, 0, tzinfo=UTC)  # 8 PM


def tell(name: str, *lines: str) -> list[tuple[str, str, bool, str]]:
    return [
        (
            datetime.fromtimestamp(event.at, ZONE).strftime("%d %H:%M:%S"),
            event.source,
            event.problem,
            event.text,
        )
        for event in parse_log(name, lines, ZONE, NOW)
    ]


def test_fppd() -> None:
    at = "2026-12-26 17:17:38.513"
    assert tell(
        "fppd.log",
        f"{at} fppd(1098) [General] log.cpp:757: ==========",
        f"{at} fppd(1098) [General] log.cpp:758: FPP 10.5.1",
        f"{at} fppd(1433) [Control] mqtt.cpp:565: Mosquitto Disconnected. Will try",
        f'{at} fppd(1) [Command] commands/Commands.cpp:743: Running command "All Lights Off()"',
        f'{at} fppd(1) [Command] commands/Commands.cpp:961: GET /api/command/x from ::1: running command "Volume Set(5)"',
        f'{at} fppd(1) [Command] commands/Commands.cpp:961: GET /api/command/x from ::1: running command "Insert Playlist After Current(Jukebox,4,4)"',
        f'{at} fppd(1) [Command] commands/Commands.cpp:961: GET /api/command/x from ::1: running command "Media Slot Status()"',
        f'{at} fppd(1) [Command] commands/Commands.cpp:961: GET /api/command/x from ::1: running command "Set Slot Volume(1,25)"',
        f'{at} fppd(1) [Command] commands/Commands.cpp:741: Running command "Shutdown(true)"',
        f"{at} fppd(1) [ChannelOut] channeloutput/x.cpp:943: Sequence is 26 frames behind the media position and cannot catch up",
        f"{at} fppd(1) [Playlist] playlist/Playlist.cpp:726: SanitizeMedia: Unable to find Media: (December.mp3)",
        f"{at} fppd(1) [Plugin] src/FPPMonitorPlugin.cpp:5738: FPPMon - Could not refresh token",
        f"{at} fppinit(532) [Network] something failed",
        "#13 a line of something else that failed",
    ) == [
        ("26 17:17:38", "fpp", problem, text)
        for problem, text in (
            (False, "FPP 10.5.1 started"),
            (True, "Lost the connection to MQTT"),
            (False, "Command: All Lights Off"),
            (False, "Command: Volume Set (5)"),
            (False, "Command: Shutdown"),
            (True, "The lights were behind the music and skipped ahead"),
            (True, "SanitizeMedia: Unable to find Media: (December.mp3)"),
        )
    ]


def test_remote_falcon() -> None:
    assert tell(
        "plugin-remote-falcon.log",
        "2026-12-26 05:17:37 PM: Starting Remote Falcon Plugin v2026.10.17.01",
        "2026-12-26 05:17:37 PM: Remote Playlist: Jukebox",
        "2026-12-26 05:23:21 PM: WARNING - Remote Falcon call to /x/y failed (no response).",
        "2026-12-26 05:23:21 PM: ERROR - Failed to update what's playing to: https://x.com/y",
        "2026-12-26 05:29:42 PM: Remote Falcon is responding again (after 11 failed calls)",
        "2026-12-26 07:30:19 PM: Queuing requested sequence Snow - Dean at index 42",
        "2026-12-26 07:31:00 PM: WARNING - Remote playlist 'Old' was not found in FPP.",
    ) == [
        ("26 17:17:37", "remote_falcon", False, "Listener 2026.10.17.01 started"),
        ("26 17:23:21", "remote_falcon", True, "Remote Falcon does not answer"),
        ("26 17:23:21", "remote_falcon", True, "Remote Falcon does not answer"),
        (
            "26 17:29:42",
            "remote_falcon",
            False,
            "Answers again (after 11 failed calls)",
        ),
        ("26 19:30:19", "remote_falcon", False, "Request plays next: Snow - Dean"),
        (
            "26 19:31:00",
            "remote_falcon",
            True,
            "Remote playlist 'Old' was not found in FPP.",
        ),
    ]


def test_pulsemesh() -> None:
    """Version 2 uses UTC, and version 1 the time of the controller."""
    secret = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
    events = tell(
        "pulsemesh-connector.log",
        "2026/12/20 15:29:04 INFO Failed to dial WebSocket time sync server: x",
        "2026-12-26T22:18:48.244512Z  WARN pm_uplink: authority session ended; "
        f"reconnecting session={secret} error=no frame",
        "2026-12-26T22:29:35.447619Z  INFO pm_uplink: authority session connected "
        f'session={secret} display_id="x" mode="device_token"',
        "2026-12-26T22:30:00.443266Z  INFO pm_timeline: timeline start media=x",
        "2026-12-26T22:30:01.000000Z  WARN pmtime_sync::sync: WebTransport failed: x",
        f"2026-12-26T22:30:02.000000Z ERROR pm_new: odd thing token={secret} for "
        f"someone@example.com at 10.1.2.3:443 with {secret}",
    )
    assert events == [
        (at, "pulsemesh", problem, text)
        for at, problem, text in (
            ("20 15:29:04", True, "Cannot reach the time servers of PulseMesh"),
            ("26 17:18:48", True, "Lost the connection to PulseMesh"),
            ("26 17:29:35", False, "Connected to PulseMesh"),
            ("26 17:30:02", True, "odd thing for … at … with …"),
        )
    ]


def test_tailscale_and_the_system() -> None:
    """Only a few known lines. The rest is nobody's business."""
    old = "Dec 26 17:18:29 garage"
    new = "2026-12-26T17:18:30.169609-05:00 garage"
    assert tell(
        "/var/log/syslog",
        f"{old} tailscaled[322]: Switching ipn state Starting -> Running (x)",
        f"{new} tailscaled[322]: control: AuthURL is https://login.tailscale.com/a/1b2c",
        f"{new} tailscaled[322]: active login: someone@example.com",
        f"{new} tailscaled[322]: Switching ipn state NoState -> NeedsLogin (x)",
        f"{new} tailscaled[322]: health(warnable=warming-up): error: starting",
        f"{new} tailscaled[322]: health(warnable=no-derp-connection): error: Dallas",
        f"{new} tailscaled[322]: health(warnable=no-derp-connection): ok",
        f"{new} wpa_supplicant[3]: wlan0: CTRL-EVENT-DISCONNECTED bssid=1:2 reason=6",
        f"{new} wpa_supplicant[3]: wlan0: CTRL-EVENT-CONNECTED - Connection to 1:2",
        f"{new} sshd[3]: Failed password for fpp from 10.0.0.1",
    ) == [
        ("26 17:18:29", "tailscale", False, "Connected to Tailscale"),
        ("26 17:18:30", "tailscale", True, "Someone has to sign in to Tailscale"),
        (
            "26 17:18:30",
            "tailscale",
            True,
            "Cannot connect to Tailscale's relay servers",
        ),
        (
            "26 17:18:30",
            "tailscale",
            False,
            "No longer: Cannot connect to Tailscale's relay servers",
        ),
        ("26 17:18:30", "fpp", True, "Lost the Wi-Fi"),
        ("26 17:18:30", "fpp", False, "Connected to the Wi-Fi"),
    ]
    assert tell(
        "plugin-fpp-tailscale.log",
        "2026-12-26 16:30:58 - Tailscale installed: 1.106.6",
        "2026-12-26 16:33:05 - Running: tailscale up --hostname=porch",
        "2026-12-26 16:33:09 - Failed: see https://login.tailscale.com/a/1b2c3d",
        "Get:1 https://pkgs.tailscale.com",
    ) == [
        ("26 16:30:58", "tailscale", False, "Tailscale 1.106.6 installed"),
        (
            "26 16:33:09",
            "tailscale",
            True,
            "Failed: see https://login.tailscale.com",
        ),
    ]


def test_before_new_year() -> None:
    now = datetime(2027, 1, 1, 6, tzinfo=UTC)
    line = "Dec 31 22:00:00 garage wpa_supplicant[3]: x CTRL-EVENT-CONNECTED x"
    (event,) = parse_log("/var/log/syslog", [line], ZONE, now)
    assert datetime.fromtimestamp(event.at, ZONE).year == 2026


@pytest.mark.parametrize(
    "private",
    [
        "someone.else@mail.example.com",
        "porch.tail1234.ts.net",
        "192.168.1.10",
        "10.0.0.1:8080",
        "[2606:4700:20::681a:c31]:443",
        "aa:bb:cc:dd:ee:ff",
        "a9f3c1d2e4b5a6978877665544332211",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0",
    ],
)
def test_clean(private: str) -> None:
    assert clean(f"No answer from {private} today") == "No answer from … today"


def test_clean_fields() -> None:
    assert clean('Lost it token="abc" code=5') == "Lost it code=5"
    assert clean("See https://a.com/login?key=5 now") == "See https://a.com now"
    assert len(clean("word " * 100)) == 220


# Keeping it


def test_same_problem_again() -> None:
    """Hundreds of attempts are one line."""
    journal = Journal()

    def happen(at: float, text: str, problem: bool = True) -> Happening | None:
        return journal.add(Happening(at, at, "FPP", "fpp", problem, text))

    first = happen(1000, "Lost")
    assert happen(1010, "Other")
    assert happen(1060, "Lost") is first
    assert (first.until, first.count) == (1060, 2)
    # Read again after a restart
    assert happen(1000, "Lost") is happen(1060, "Lost") is None
    assert happen(1061 + 600, "Lost") is not first
    # Good news is told each time, unless nothing happened in between.
    back = happen(2000, "Back", False)
    assert happen(2010, "Back", False) is back
    assert happen(2020, "Something", False)
    assert happen(2030, "Back", False) is not back


async def test_show(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    freezer,
    hass_storage: dict[str, Any],
    hass_ws_client,
    hass_admin_user,
) -> None:
    """From the start of a show until the controllers are off."""
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to(datetime(2026, 12, 26, 17, 0, tzinfo=ZONE))
    falcon = fpp.logs["plugin-remote-falcon.log"] = [
        "2026-12-26 04:50:00 PM: Starting Remote Falcon Plugin v1"
    ]
    fpp.tags = {"Snow.mp3": {"title": "Let It Snow", "artist": "Dean"}}
    fpp.items = [song("Snow"), song("Deck")]
    entry = await add(hass, fpp)
    garage = await add(hass, second)
    journals = hass.data[DATA_JOURNALS]
    # It saw a show before, so it knows that this one is new.
    journals.get(entry).seen = 1.0

    async def wait(seconds: int) -> None:
        for _ in range(seconds // 15):
            freezer.tick(15)
            for item in (entry, garage):
                await item.runtime_data.status.async_refresh()
            async_fire_time_changed(hass)
            await hass.async_block_till_done(wait_background_tasks=True)

    def texts() -> list[str]:
        found = sorted(journals.get(entry).happenings, key=lambda item: item.at)
        return [item.text for item in found]

    access = await hass.auth.async_create_refresh_token(hass_admin_user, "https://x")

    def token() -> str:
        return hass.auth.async_create_access_token(access)

    await wait(30)
    assert texts() == ["Listener 1 started"]
    client = await hass_ws_client(hass, token())
    await client.send_json_auto_id(
        {"type": "fpp/logs", "entity_id": "media_player.fpp"}
    )
    assert (await client.receive_json())["success"]
    first = (await client.receive_json())["event"]
    assert first["all"] is True
    assert first["since"] is None
    assert [item["text"] for item in first["events"]] == ["Listener 1 started"]

    fpp.play_item(1)
    second.state, second.sequence = "playing", "Snow.fseq"
    await wait(30)
    event = (await client.receive_json())["event"]
    assert event["all"] is False
    assert event["since"] == journals.get(entry).started - 1800
    assert event["events"][0]["text"] == "Show started: Christmas Show"

    falcon.append("2026-12-26 05:01:10 PM: Queuing requested sequence Deck at index 4")
    second.off = True
    fpp.play_item(2)
    await wait(90)
    second.off, second.sequence = False, "Deck.fseq"
    await wait(60)
    fpp.idle()
    await wait(90)
    assert texts() == [
        "Listener 1 started",
        "Show started: Christmas Show",
        "Playing Let It Snow by Dean",
        "Request plays next: Deck",
        "Playing Deck",
        "Garage cannot be reached",
        "No longer: Garage cannot be reached",
        "Show ended",
    ]

    await client.close()

    # It is still there when everything is off, also after a restart.
    fpp.off = second.off = True
    await wait(120)
    assert texts()[-1] == "Show ended"
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    again = Journals(hass)
    await again.async_load()
    assert again.get(entry).as_dict() == journals.get(entry).as_dict()
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state.value == "setup_retry"
    client = await hass_ws_client(hass, token())
    await client.send_json_auto_id(
        {"type": "fpp/logs", "entity_id": "media_player.fpp"}
    )
    assert (await client.receive_json())["success"]
    assert len((await client.receive_json())["event"]["events"]) == 8

    await client.close()

    await hass.config_entries.async_remove(entry.entry_id)
    assert journals.get(entry).happenings == []


async def test_only_what_is_new(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    """Read little, and only when a log grew."""
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to(datetime(2026, 12, 26, 17, 0, tzinfo=ZONE))
    line = "2026-12-26 04:{:02}:00 PM: Queuing requested sequence S{} at index 1"
    log = fpp.logs["plugin-remote-falcon.log"] = [line.format(n, n) for n in range(5)]
    log += ["1999-01-01 04:00:00 PM: Starting Remote Falcon Plugin v1"]
    entry = await add(hass, fpp)
    journals = hass.data[DATA_JOURNALS]

    async def collect() -> int:
        fpp.requests.clear()
        await journals._async_collect(journals._following[entry.entry_id])
        return sum(path.startswith("file/Logs") for _, path in fpp.requests)

    assert await collect() == 1
    assert len(journals.get(entry).happenings) == 5
    assert await collect() == 0
    log.append(line.format(5, 5))
    assert await collect() == 1
    assert [item.count for item in journals.get(entry).happenings] == [1] * 6
    # A new file with the same name
    log[:] = [line.format(6, 6)]
    assert await collect() == 1
    assert len(journals.get(entry).happenings) == 7
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["logs"] == 7
    # Old things go.
    freezer.tick(journal_module.KEEP + timedelta(hours=2))
    journals.async_add(entry, "fpp", False, "New")
    assert [item.text for item in journals.get(entry).happenings] == ["New"]


async def test_dimming_is_no_news(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    """Brightness by daylight takes many small steps. Only show the large ones."""
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to(datetime(2026, 12, 26, 18, 0, tzinfo=ZONE))
    line = (
        "2026-12-26 17:{:02}:00.100 fppd(812) [Command] commands/Commands.cpp:743: "
        'Running command "Brightness({})"'
    )
    levels = [100, 97, 94, 93, 60, 58, 100]
    fpp.logs["fppd.log"] = [line.format(n, level) for n, level in enumerate(levels)]
    entry = await add(hass, fpp)
    journals = hass.data[DATA_JOURNALS]
    await journals._async_collect(journals._following[entry.entry_id])
    assert [item.text for item in journals.get(entry).happenings] == [
        "Command: Brightness (100)",
        "Command: Brightness (60)",
        "Command: Brightness (100)",
    ]


async def test_continues_after_restart(
    hass: HomeAssistant, fpp: FakeFpp, freezer
) -> None:
    """A show that goes on is not started again."""
    fpp.items = [song("Snow")]
    fpp.play_item(1)
    entry = await add(hass, fpp)
    journal = hass.data[DATA_JOURNALS].get(entry)

    async def tick() -> None:
        freezer.tick(15)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)

    await tick()
    assert journal.running
    # The first time, nobody knows since when it goes on.
    assert journal.started is None
    assert [item.text for item in journal.happenings] == ["Playing Snow"]
    await hass.config_entries.async_reload(entry.entry_id)
    await tick()
    assert "Show started: Christmas Show" not in [
        item.text for item in journal.happenings
    ]
    # But the one of the next day is.
    await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(86400)
    await hass.config_entries.async_setup(entry.entry_id)
    await tick()
    assert journal.started == pytest.approx(dt_util.utcnow().timestamp(), abs=5)
