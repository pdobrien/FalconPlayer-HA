"""Remote Falcon and PulseMesh."""

from base64 import b64encode
from datetime import timedelta
import json
from pathlib import Path
import shutil
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    template,
)
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import jwt
import pytest
import voluptuous as vol

from custom_components.fpp import api, plugins, psa
from custom_components.fpp.check import service_problems
from custom_components.fpp.const import EVENT_SHOW_PROBLEM
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.entity import device_id
from custom_components.fpp.favorites import DATA_FAVORITES, FavoritesStore
from custom_components.fpp.history import DATA_HISTORIES

from .conftest import add
from .fake_fpp import FakeFpp, song
from .harness import (
    MockConfigEntry,
    MockModule,
    async_fire_time_changed,
    mock_integration,
    mock_platform,
)

FALCON = "binary_sensor.fpp_remote_falcon"
MESH = "binary_sensor.fpp_pulsemesh"
REQUEST = "event.fpp_song_request"
NOW = 1_798_269_364
SECRETS = (
    "the-connector-token",
    "api-token",
    "a-secret-that-is-long-enough",
    "38.897676",
)


def listener(**more: Any) -> dict[str, Any]:
    """What a healthy listener reports."""
    return {
        "ok": True,
        "now": NOW,
        "status": {
            "pluginVersion": "2026.10.17.01",
            "updatedAt": NOW - 2,
            "viewerControlMode": "jukebox",
            "modeConfirmed": True,
            "modeError": None,
            "lastHeartbeat": {"at": NOW - 2, "ok": True},
            "remotePlaylist": "Jukebox",
            "remotePlaylistWarning": None,
            "lastFetch": {"at": NOW - 90, "kind": "request", "error": False},
            **more,
        },
    }


def connector(**more: Any) -> dict[str, Any]:
    """What a healthy connector reports, with its secret."""
    return {
        "connected": True,
        "message": "",
        "token": "the-connector-token",
        "fileStatus": "ready",
        "connectorVersion": "1.4.4",
        "playerStatus": {"checks": [{"key": "fpp.multisync", "state": "on"}]},
        **more,
    }


def connector2(**more: Any) -> dict[str, Any]:
    """What version 2 reports, with the account's details."""
    song = {"media_id": "id", "media_name": "Snow - Dean.mp3", "state": "ready"}
    return {
        "connected": True,
        "fileStatus": "ready",
        "connectorVersion": "2.2.1",
        "clock": {"lock_state": "locked"},
        "player_status": {"checks": [{"key": "fpp.multisync", "state": "on"}]},
        "session": {
            "state": "active",
            "unlinked": False,
            "owner_email": "owner@example.com",
            "display_id": "the-display",
        },
        "readiness": [song, {**song, "media_name": "Deck.mp3"}],
        "media_problems": [],
        "uploads": [],
        **more,
    }


def request(name: str, position: int, **more: Any) -> dict[str, Any]:
    return {
        "sequence": {"name": name, "displayName": f"{name}!", "artist": "Band"},
        "position": position,
        "viewerRequested": "someone",
        "ownerRequested": False,
        **more,
    }


def details(*requests: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {
        "preferences": {
            "viewerControlEnabled": True,
            "viewerControlMode": "JUKEBOX",
            "showLatitude": 38.897676,  # does not look like a time
            **more,
        },
        "requests": list(requests),
        "votes": [],
    }


@pytest.fixture(autouse=True)
def _addresses(monkeypatch: pytest.MonkeyPatch, fpp: FakeFpp) -> None:
    monkeypatch.setattr(api, "PULSEMESH_PORT", fpp.port)
    monkeypatch.setattr(plugins, "REMOTE_FALCON_URL", f"{fpp.url}/rf")
    fpp.plugins = ["remote-falcon", "fpp-PulseMesh"]
    fpp.listener, fpp.pulsemesh = listener(), connector()


def state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


def problems(hass: HomeAssistant, entity_id: str) -> list[str]:
    return hass.states.get(entity_id).attributes["problems"]


async def update(hass: HomeAssistant, entry, times: int = 1) -> None:
    for _ in range(times):
        await entry.runtime_data.plugins.async_refresh()
        if entry.runtime_data.show:
            await entry.runtime_data.show.async_refresh()
        await hass.async_block_till_done(wait_background_tasks=True)


async def test_healthy(hass: HomeAssistant, fpp: FakeFpp) -> None:
    entry = await add(hass, fpp)
    assert state(hass, FALCON) == state(hass, MESH) == "on"
    falcon = hass.states.get(FALCON).attributes
    assert (falcon["mode"], falcon["playlist"]) == ("jukebox", "Jukebox")
    assert hass.states.get(MESH).attributes["files"] == "ready"
    # These need the API of Remote Falcon.
    assert hass.states.get("switch.fpp_viewer_control") is None
    assert hass.states.get("sensor.fpp_songs_waiting") is None

    fpp.show_details = details()
    dump = json.dumps(
        await async_get_config_entry_diagnostics(hass, entry), default=str
    )
    dump += str([item.as_dict() for item in hass.states.async_all()])
    assert not [secret for secret in SECRETS if secret in dump]


async def test_not_installed(hass: HomeAssistant, second: FakeFpp) -> None:
    await add(hass, second)
    assert hass.states.get("binary_sensor.garage_remote_falcon") is None
    assert hass.states.get("binary_sensor.garage_pulsemesh") is None


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"updatedAt": NOW - 600}, "The listener stopped reporting 10 minutes ago"),
        ({"lastHeartbeat": {"at": NOW, "ok": False}}, "Remote Falcon does not answer"),
        (
            {"modeConfirmed": False, "modeError": {"failures": 3}},
            "Remote Falcon does not tell the viewer control mode",
        ),
        (
            {"lastFetch": {"at": NOW - 20, "kind": "vote", "error": True}},
            "Could not ask Remote Falcon for requests",
        ),
        (
            {"lastInsert": {"at": NOW - 20, "ok": False, "sequence": "Snow"}},
            "FPP did not accept Snow",
        ),
        ({"remotePlaylistWarning": "WARNING - No playlist"}, "No playlist"),
    ],
)
async def test_remote_falcon_problems(
    hass: HomeAssistant, fpp: FakeFpp, change: dict[str, Any], expected: str
) -> None:
    entry = await add(hass, fpp)
    fpp.listener = listener(**change)
    await update(hass, entry)
    assert state(hass, FALCON) == "on"  # it may be over the next time
    await update(hass, entry)
    assert state(hass, FALCON) == "off"
    assert problems(hass, FALCON) == [expected]
    fpp.listener = listener()
    await update(hass, entry)
    assert (state(hass, FALCON), problems(hass, FALCON)) == ("on", [])


async def test_old_trouble_and_old_plugin(hass: HomeAssistant, fpp: FakeFpp) -> None:
    old = {"at": NOW - 3600, "sequence": "Snow", "kind": "request"}
    fpp.listener = listener(
        lastFetch=old | {"error": True}, lastInsert=old | {"ok": False}
    )
    entry = await add(hass, fpp)
    assert state(hass, FALCON) == "on"
    fpp.listener = {"ok": False, "error": "no_status", "now": NOW}
    await update(hass, entry, 2)
    assert state(hass, FALCON) == "off"
    fpp.listener = None  # a version without the page
    await update(hass, entry)
    assert state(hass, FALCON) == "unknown"


async def test_pulsemesh_problems(
    hass: HomeAssistant, fpp: FakeFpp, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = await add(hass, fpp)
    for change, expected in (
        ({"connected": False}, "Not connected to PulseMesh"),
        ({"connected": False, "message": "Bad token"}, "Bad token"),
        (
            {"playerStatus": {"checks": [{"key": "fpp.multisync", "state": "off"}]}},
            "MultiSync is off in FPP, so PulseMesh cannot follow the show",
        ),
    ):
        fpp.pulsemesh = connector(**change)
        await update(hass, entry, 2)
        assert (state(hass, MESH), problems(hass, MESH)) == ("off", [expected])
    # An answer from some other version is no reason for an alarm.
    fpp.pulsemesh = {"online": 1}
    await update(hass, entry)
    assert state(hass, MESH) == "unknown"
    monkeypatch.setattr(api, "PULSEMESH_PORT", 1)
    await update(hass, entry, 2)
    assert problems(hass, MESH) == ["The Connector is not running"]


async def test_pulsemesh_2(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """Version 2 of the connector has another report."""
    fpp.pulsemesh = connector2()
    entry = await add(hass, fpp)
    found = hass.states.get(MESH)
    assert found.state == "on"
    assert found.attributes["version"] == "2.2.1"
    assert (found.attributes["songs"], found.attributes["songs_not_ready"]) == (2, [])
    # The email address and the IDs stay where they are.
    read = str(await entry.runtime_data.client.get_pulsemesh())
    assert "owner" not in read
    assert "the-display" not in read

    waiting = {"connected": False, "session": {"state": "backing_off"}}
    for change, expected in (
        (waiting, "Not connected to PulseMesh"),
        ({"clock": {"lock_state": "lost"}}, "PulseMesh lost the clock"),
        (
            {"session": {"state": "active", "unlinked": True}},
            "The player is not linked",
        ),
        (
            {"player_status": {"checks": [{"key": "fpp.multisync", "state": "off"}]}},
            "MultiSync is off in FPP",
        ),
        *(
            ({"session": {"state": "backing_off", "disconnect_reason": reason}}, text)
            for reason, text in (
                ("display_archived", "The display is archived"),
                ("takeover_by_other", "Another connector took over"),
                ("new_reason", "PulseMesh refused the connection: new_reason"),
            )
        ),
    ):
        fpp.pulsemesh = connector2(**change)
        await update(hass, entry, 2)
        assert state(hass, MESH) == "off"
        assert len(problems(hass, MESH)) == 1
        assert problems(hass, MESH)[0].startswith(expected)

    # Songs that are still being uploaded are no reason for an alarm.
    fpp.pulsemesh = connector2(
        readiness=[
            {"media_name": "Snow - Dean.mp3", "state": "ready"},
            {"media_name": "Deck.mp3", "state": "not_ready"},
        ],
        media_problems=[{"file_name": "Broken.mp3", "error": "?"}],
        clock=None,
        session="?",
    )
    await update(hass, entry, 2)
    assert state(hass, MESH) == "on"
    waiting = hass.states.get(MESH).attributes["songs_not_ready"]
    assert waiting == ["Deck", "Broken"]
    assert hass.states.get(MESH).attributes["songs"] == 3


TAILSCALE = "binary_sensor.fpp_tailscale"
JOINED = {
    "state": "connected",
    "ip": "100.64.0.7",
    "hostname": "porch",
    "dns_name": "porch.tail1234.ts.net",
    "tailnet": "owner@example.com",
    "account": "owner@example.com",
    "route_conflicts": [],
    "routes_accepted": None,
    "userspace": False,
}


async def test_tailscale(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    """Whether each controller can be reached from elsewhere."""
    fpp.plugins = ["fpp-tailscale"]
    fpp.tailscale = JOINED
    entry = await add(hass, fpp)

    async def later(minutes: int = 2) -> None:
        freezer.tick(timedelta(minutes=minutes))
        await update(hass, entry)

    found = hass.states.get(TAILSCALE)
    assert found.state == "on"
    assert found.attributes["ip"] == "100.64.0.7"
    assert found.attributes["dns_name"] == "porch.tail1234.ts.net"

    # With this link, anyone could connect the controller to their own network.
    link = "https://login.tailscale.com/a/secret"
    fpp.tailscale = {"state": "needs_auth", "auth_url": link}
    await later()
    assert (state(hass, TAILSCALE), problems(hass, TAILSCALE)) == ("off", [])
    await update(hass, entry)
    assert problems(hass, TAILSCALE) == ["Tailscale needs someone to sign in"]
    dump = str([item.as_dict() for item in hass.states.async_all()])
    dump += str(await entry.runtime_data.client.get_tailscale())
    assert "secret" not in dump
    fpp.tailscale = JOINED
    await later()
    dump = str([item.as_dict() for item in hass.states.async_all()])
    dump += str(await entry.runtime_data.client.get_tailscale())
    assert "owner@" not in dump
    dump = str(await async_get_config_entry_diagnostics(hass, entry))
    assert "tail1234" not in dump
    assert "100.64" not in dump
    # It says nothing about the show.
    assert service_problems(entry) == []

    for change, expected in (
        ({"state": "needs_approval"}, "Waits for approval"),
        ({"state": "daemon_down", "start_error": "No TUN"}, "Tailscale is not running"),
        (JOINED | {"route_conflicts": ["10.0.0.0/24"]}, "A route in Tailscale can cut"),
        (JOINED | {"userspace": True}, "FPP's password does not count"),
    ):
        fpp.tailscale = change
        await later()
        await update(hass, entry)
        assert problems(hass, TAILSCALE)[0].startswith(expected)
    # A route that is refused does no harm, and turning it off is a choice.
    fpp.tailscale = JOINED | {"route_conflicts": ["x"], "routes_accepted": False}
    await later()
    assert (state(hass, TAILSCALE), problems(hass, TAILSCALE)) == ("on", [])
    fpp.tailscale = {"state": "disconnected"}
    await later()
    assert (state(hass, TAILSCALE), problems(hass, TAILSCALE)) == ("off", [])
    fpp.tailscale = None
    await later()
    assert state(hass, TAILSCALE) == "unknown"


async def test_tailscale_during_a_show(
    hass: HomeAssistant, fpp: FakeFpp, freezer
) -> None:
    """It takes a small controller some work, so ask less while it plays."""
    fpp.plugins = ["fpp-tailscale", "remote-falcon"]
    fpp.tailscale = JOINED
    fpp.items = [song("Deck")]
    fpp.play_item(1)
    entry = await add(hass, fpp)
    asked = fpp.tailscale_asked
    for _ in range(24):
        freezer.tick(10)
        await update(hass, entry)
    assert fpp.tailscale_asked == asked
    freezer.tick(60)
    await update(hass, entry)
    assert fpp.tailscale_asked == asked + 1
    assert state(hass, FALCON) == "on"


async def test_plugin_icon(hass: HomeAssistant, fpp: FakeFpp, hass_ws_client) -> None:
    """The picture comes from the controller."""
    await add(hass, fpp)
    client = await hass_ws_client(hass)

    async def ask(plugin: str) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": "fpp/plugin_icon", "entity_id": FALCON, "plugin": plugin}
        )
        return await client.receive_json()

    picture = b"\x89PNG\r\n\x1a\n" + b"x" * 40000
    fpp.icons = {
        "remote-falcon": picture,
        "fpp-PulseMesh": b"<svg onload='alert(1)'/>",
        "fpp-tailscale": picture * 10,
    }
    address = (await ask("remote_falcon"))["result"]
    assert address == "data:image/png;base64," + b64encode(picture).decode()
    # Something else than a picture, and one that is far too large
    assert (await ask("pulsemesh"))["result"] is None
    assert (await ask("tailscale"))["result"] is None
    fpp.icons = {}
    assert (await ask("remote_falcon"))["result"] is None
    assert (await ask("../system/info"))["success"] is False


async def test_queued(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """What the plugin gives to FPP."""
    now = int(dt_util.utcnow().timestamp())
    fpp.listener = listener(lastInsert={"at": now - 60, "ok": True, "sequence": "Old"})
    fpp.tags = {"Snow.mp3": {"title": "Let It Snow", "artist": "Dean"}}
    fpp.items = [song("Snow"), song("Deck")]
    fpp.play_item(1)
    entry = await add(hass, fpp)
    today = "sensor.fpp_requested_songs_today"
    # That was before Home Assistant looked.
    assert (state(hass, REQUEST), state(hass, today)) == ("unknown", "0")

    fpp.listener = listener(
        lastFetch={"at": NOW, "kind": "vote", "error": False},
        lastInsert={"at": now, "ok": True, "sequence": "Snow"},
    )
    await update(hass, entry, 2)
    event = hass.states.get(REQUEST).attributes
    assert event["event_type"] == "queued"
    assert (event["title"], event["artist"]) == ("Let It Snow", "Dean")
    assert (event["sequence"], event["voted"]) == ("Snow", True)
    assert state(hass, today) == "1"
    counted = hass.states.get(today).attributes
    assert (counted["sequence"], counted["voted"]) == ("Snow", True)
    assert dt_util.parse_datetime(counted["last_request"]).timestamp() == now


async def set_up_api(hass: HomeAssistant, fpp: FakeFpp) -> MockConfigEntry:
    return await add(
        hass,
        fpp,
        options={
            "remote_falcon_token": "api-token",
            "remote_falcon_secret": "a-secret-that-is-long-enough",
        },
    )


async def test_api(hass: HomeAssistant, fpp: FakeFpp, hass_ws_client) -> None:
    fpp.show_details = details(request("Snow", 1))
    fpp.items = [song("Deck"), song("Bells")]
    fpp.extra_commands = ["Remote Falcon - Turn Viewer Control Off"]
    fpp.play_item(1)
    entry = await set_up_api(hass, fpp)
    assert jwt.decode(
        fpp.authorization.removeprefix("Bearer "),
        "a-secret-that-is-long-enough",
        algorithms=["HS256"],
    ) == {"accessToken": "api-token"}

    waiting = hass.states.get("sensor.fpp_songs_waiting")
    assert waiting.state == "1"
    assert waiting.attributes["songs"] == [
        {"title": "Snow!", "artist": "Band", "image": None}
    ]
    assert state(hass, REQUEST) == "unknown"
    # A request goes before the playlist.
    upcoming = hass.states.get("sensor.fpp_next_item")
    assert (upcoming.state, upcoming.attributes["requested"]) == ("Snow!", True)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "fpp/queue", "entity_id": "media_player.fpp"}
    )
    queue = (await client.receive_json())["result"]
    assert (queue["next"], queue["requested"]) == ("Snow!", True)

    # The owner's own requests are no news to the owner.
    fpp.show_details = details(
        request("Snow", 1), request("Mine", 2, ownerRequested=True), request("Wiz", 3)
    )
    await update(hass, entry)
    event = hass.states.get(REQUEST).attributes
    assert (event["event_type"], event["title"]) == ("requested", "Wiz!")

    dump = json.dumps(
        await async_get_config_entry_diagnostics(hass, entry), default=str
    )
    dump += str([item.as_dict() for item in hass.states.async_all()])
    assert not [s for s in (*SECRETS, "someone") if s in dump]

    assert state(hass, "switch.fpp_viewer_control") == "on"
    fpp.show_details = details(viewerControlEnabled=False)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.fpp_viewer_control"}, blocking=True
    )
    assert fpp.calls[-1] == ("Remote Falcon - Turn Viewer Control Off", [])
    await update(hass, entry)
    assert state(hass, "switch.fpp_viewer_control") == "off"
    assert state(hass, "sensor.fpp_next_item") == "Bells"


def offered(name: str, **more: Any) -> dict[str, Any]:
    """Return a song in the list of the viewer page."""
    return {
        "name": name,
        "displayName": f"{name}!",
        "artist": "Band",
        "imageUrl": f"https://example.com/{name}.png",
        "visible": True,
        "active": True,
        "index": 1,
        "visibilityCount": 0,
        **more,
    }


async def test_songs_on_offer(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """The limit of the queue, artwork, and what visitors can choose."""
    fpp.items = [song("Deck"), song("Bells")]
    fpp.play_item(1)
    fpp.show_details = details(
        request("Snow", 1, sequence=offered("Snow")),
        # Announcements that Remote Falcon adds do not take a place.
        request("Hello", 2, viewerRequested=None),
        request("Intro", 3, viewerRequested="LEADER"),
        jukeboxDepth=2,
    ) | {
        "playingNow": "Deck",
        "sequenceGroups": [{"name": "Medley", "visibilityCount": 2}],
        "sequences": [
            offered("Deck", imageUrl="javascript:alert(1)"),
            offered("Snow", visibilityCount=3),
            offered("One", group="Medley"),
            offered("Bells"),
            offered("Hidden", visible=False),
            offered("Old", active=False),
            offered("Unsynced", index=-1),
        ],
        "votes": [vote("Hello"), vote("Ad")],
    }
    entry = await set_up_api(hass, fpp)
    waiting = hass.states.get("sensor.fpp_songs_waiting").attributes
    assert waiting["songs"][0]["image"] == "https://example.com/Snow.png"
    assert (waiting["limit"], waiting["full"]) == (2, False)
    assert (waiting["songs_offered"], waiting["songs_resting"]) == (
        4,
        ["Snow!", "One!"],
    )
    # An announcement is not something that a visitor asked for.
    fpp.show_details["requests"].append(request("Ad", 4, viewerRequested=None))
    await update(hass, entry)
    assert state(hass, REQUEST) == "unknown"
    # A visitor has no address any more as soon as another song plays.
    fpp.show_details["requests"].append(request("Bells", 5, viewerRequested=None))
    await update(hass, entry)
    assert state(hass, REQUEST) != "unknown"
    assert hass.states.get("sensor.fpp_songs_waiting").attributes["full"] is True

    player = "media_player.fpp"
    assert "entity_picture" not in hass.states.get(player).attributes
    fpp.play_item(2)
    await entry.runtime_data.status.async_refresh()
    await hass.async_block_till_done()
    assert "media_player_proxy" in hass.states.get(player).attributes["entity_picture"]
    fpp.idle()
    await entry.runtime_data.status.async_refresh()
    await hass.async_block_till_done()
    assert "entity_picture" not in hass.states.get(player).attributes


def vote(name: str, votes: int = 2000, **more: Any) -> dict[str, Any]:
    """Return a PSA that Remote Falcon added, unless the number says otherwise."""
    return {"sequence": {"name": name}, "votes": votes, "ownerVoted": False, **more}


async def test_psas_from_remote_falcon(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """Those that Remote Falcon plays, and those that someone calls that."""
    fpp.sequences += ["Tune In", "Kids", "PSA2", "Slow Down", "Snow", "Intro"]
    fpp.playlists.append("Parking")
    fpp.show_details = details() | {
        "sequences": [
            offered("Tune In", displayName="Tune to 88.1"),
            offered("Kids", group="PSAs"),
            offered("PSA2", displayName=None),
            offered("Slow Down"),
            offered("Parking"),
            offered("Snow", displayName="Upsala Snow"),
            offered("Intro"),
            offered("Not in FPP", category="PSA"),
        ],
        "votes": [vote("tune in"), vote("Snow", 3), vote("Intro", 2100)],
    }
    entry = await set_up_api(hass, fpp)

    def names() -> dict[str, str]:
        return {psa["file"]: psa["name"] for psa in entry.options.get("psas", [])}

    assert names() == {
        "Tune In.fseq": "Tune to 88.1",
        "Kids.fseq": "Kids!",
        "PSA2.fseq": "PSA2",
    }
    # The people vote for songs, not for these.
    assert [one.sequence for one in entry.runtime_data.show.data.votes] == [
        "Intro",
        "Snow",
    ]
    # Later, it plays another one. What someone took out or renamed stays so.
    psa.async_save_psas(hass, entry, [{"file": "Tune In.fseq", "name": "Radio"}])
    fpp.show_details["requests"] = [
        request("Slow Down", 1, viewerRequested="PSA"),
        request("Parking", 2, viewerRequested=None),
    ]
    fpp.show_details["votes"].append(vote("Parking"))
    await update(hass, entry)
    assert names() == {
        "Tune In.fseq": "Radio",
        "Parking": "Parking!",
        "Slow Down.fseq": "Slow Down!",
    }
    # The card tells where they come from, also one that someone chose by hand before.
    own = [{"file": "Snow.fseq", "name": "Snow"}, {"file": "Intro.fseq", "name": "Hi"}]
    psa.async_save_psas(hass, entry, [*entry.options["psas"], *own])
    fpp.show_details["votes"].append(vote("Intro"))
    await update(hass, entry)
    described = hass.data[psa.DATA_ANNOUNCERS].async_describe(entry)["psas"]
    sources = {one["file"]: one["source"] for one in described}
    assert sources.pop("Snow.fseq") is None
    assert set(sources.values()) == {"remote_falcon"}


async def test_song_names(hass: HomeAssistant, fpp: FakeFpp, hass_ws_client) -> None:
    """The names come from where someone wants them, and else from the next best."""
    fpp.tags = {
        "Snow.mp3": {"title": "Let It Snow", "artist": "Dean", "album": "Winter"},
        "Bells.mp3": {"title": "Carol", "artist": "Lindsey"},
        "Odd.mp3": {"artist": "Someone"},
    }
    fpp.items = [song(name) for name in ("Snow", "Bells", "Odd")]
    fpp.show_details = details()
    fpp.show_details["sequences"] = [
        offered("Snow", imageUrl="https://example.com/snow.png"),
        offered("Bells"),
    ]
    entry = await set_up_api(hass, fpp)
    client = await hass_ws_client(hass)
    player, following = "media_player.fpp", "sensor.fpp_next_item"

    async def names(choice: str | None) -> list[Any]:
        """Return the song that plays, the one after it, and the playlist."""
        if choice:
            flows = hass.config_entries.options
            flow = await flows.async_init(entry.entry_id)
            flow = await flows.async_configure(
                flow["flow_id"], {"next_step_id": "song_names"}
            )
            await flows.async_configure(flow["flow_id"], {"song_names": choice})
            await hass.async_block_till_done(wait_background_tasks=True)
        await entry.runtime_data.status.async_refresh()
        await hass.async_block_till_done(wait_background_tasks=True)
        now = hass.states.get(player).attributes
        await client.send_json_auto_id({"type": "fpp/queue", "entity_id": player})
        queue = (await client.receive_json())["result"]
        assert now["entity_picture"]  # always from Remote Falcon
        assert queue["pending"] is False
        assert queue["next"] == state(hass, following)
        return [
            (now["media_title"], now.get("media_artist")),
            (queue["next"], queue["next_artist"]),
            [item["title"] for item in queue["items"]],
        ]

    fpp.playlist = "Christmas Show"
    fpp.play_item(1)
    odd = "Odd"
    assert await names(None) == [
        ("Snow!", "Band"),
        ("Bells!", "Band"),
        ["Snow!", "Bells!", odd],
    ]
    assert hass.states.get(player).attributes["media_album_name"] == "Winter"
    # What Remote Falcon names is not looked up in the files, except what plays.
    assert not any("Bells.mp3" in path for _, path in fpp.requests)
    assert await names("tags") == [
        ("Let It Snow", "Dean"),
        ("Carol", "Lindsey"),
        ["Let It Snow", "Carol", odd],
    ]
    assert await names("file") == [
        ("Snow", None),
        ("Bells", None),
        ["Snow", "Bells", odd],
    ]
    await names("remote_falcon")
    fpp.play_item(3)
    await entry.runtime_data.status.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    now = hass.states.get(player).attributes
    assert (now["media_title"], now["media_artist"]) == ("Odd", "Someone")


async def test_wrong_song(hass: HomeAssistant, fpp: FakeFpp, freezer) -> None:
    """The viewer page shows something else than what plays."""
    fpp.items = [song("Deck"), song("Bells")]
    fpp.play_item(1)
    fpp.show_details = details() | {"playingNow": "deck"}
    entry = await set_up_api(hass, fpp)

    async def later(seconds: int) -> None:
        freezer.tick(seconds)
        await update(hass, entry)

    await later(70)
    assert state(hass, FALCON) == "on"
    # After a song change, the plugin needs a moment.
    fpp.show_details["playingNow"] = "Bells"
    await later(10)
    await later(50)
    assert state(hass, FALCON) == "on"
    await later(15)
    assert state(hass, FALCON) == "off"
    assert problems(hass, FALCON) == ["The viewer page shows the wrong song"]
    assert service_problems(entry) == [
        "Remote Falcon: The viewer page shows the wrong song"
    ]
    fpp.show_details["playingNow"] = " "
    await later(10)
    assert problems(hass, FALCON) == ["The viewer page says that nothing is playing"]
    # Nobody knows while Remote Falcon does not answer.
    fpp.show_status = 503
    await later(10)
    assert problems(hass, FALCON) == []
    fpp.show_status = 200
    await later(10)
    assert problems(hass, FALCON) == []
    fpp.idle()
    await entry.runtime_data.status.async_refresh()
    await later(120)
    await later(120)
    assert state(hass, FALCON) == "on"


async def test_most_requested(
    hass: HomeAssistant, fpp: FakeFpp, freezer, hass_storage
) -> None:
    """Count what visitors choose, by day and by season."""
    freezer.move_to("2026-12-26T20:00:00-05:00")
    await hass.config.async_set_time_zone("America/New_York")
    top = "sensor.fpp_most_requested_song"
    at = dt_util.utcnow().timestamp()

    async def insert(name: str, seconds: float) -> None:
        nonlocal at
        freezer.tick(seconds)
        at += seconds
        fpp.listener = listener(lastInsert={"at": at, "ok": True, "sequence": name})
        await update(hass, entry)

    def counts(what: str) -> list[tuple[str, int]]:
        found = hass.states.get(top).attributes[what]
        return [(item["title"], item["count"]) for item in found]

    fpp.listener = listener(lastInsert={"at": at, "ok": True, "sequence": "Old"})
    fpp.tags = {"Snow.mp3": {"title": "Let It Snow", "artist": "Dean"}}
    fpp.items = [song("Snow")]
    fpp.play_item(1)
    entry = await add(hass, fpp)
    # Nobody knows when that was asked for.
    assert (state(hass, top), counts("season")) == ("unknown", [])

    await insert("Deck", 60)
    await update(hass, entry, 3)  # still the same one
    await insert("Snow", 60)
    await insert("Snow", 60)
    assert state(hass, top) == "Let It Snow"
    assert counts("today") == counts("season") == [("Let It Snow", 2), ("Deck", 1)]

    # That goes into the history, too.
    [show] = hass.data[DATA_HISTORIES].get(entry).shows
    assert show.requests == {"Deck": 1, "Snow": 2}

    # The next day, also after a restart
    freezer.tick(86400)
    at += 86400
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert counts("today") == []
    await insert("Deck", 60)
    assert counts("today") == [("Deck", 1)]
    assert counts("season") == [("Deck", 2), ("Let It Snow", 2)]
    assert hass.states.get(top).attributes["season_total"] == 4
    assert hass.states.get(top).attributes["since"] == "2026-12-26"

    store = hass.data[DATA_FAVORITES]
    freezer.tick(20)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    saved = FavoritesStore(hass)
    await saved.async_load()
    assert saved.get(entry).as_dict() == store.get(entry).as_dict()
    assert hass_storage["fpp.favorites"]["data"][entry.entry_id]["season"]

    # Someone resets the season.
    store.async_start_season(entry)
    assert counts("season") == counts("today") == []
    await update(hass, entry)  # still the last one, which was counted before
    assert counts("season") == []
    await insert("Snow", 60)
    assert counts("season") == [("Let It Snow", 1)]

    # A new season. The jumps in time cut off requests for tags.
    freezer.tick(40)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    await insert("Snow", 300 * 86400)
    assert counts("season") == [("Let It Snow", 1)]

    await hass.config_entries.async_remove(entry.entry_id)
    assert store.get(entry).as_dict()["season"] == {}


async def test_new_artwork(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """Artwork that someone adds in Remote Falcon shows up by itself."""
    at = dt_util.utcnow().timestamp()
    fpp.listener = listener(lastInsert={"at": at, "ok": True, "sequence": "Old"})
    fpp.show_details = details() | {"sequences": [offered("Snow", imageUrl=None)]}
    entry = await set_up_api(hass, fpp)
    fpp.listener = listener(lastInsert={"at": at + 9, "ok": True, "sequence": "Snow"})
    await update(hass, entry)

    def image() -> str | None:
        top = hass.states.get("sensor.fpp_most_requested_song")
        return top.attributes["season"][0]["image"]

    assert image() is None
    fpp.show_details["sequences"] = [offered("Snow")]
    await update(hass, entry)
    assert image() == "https://example.com/Snow.png"


async def test_api_down(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """The controller works without Remote Falcon."""
    fpp.show_status = 503
    entry = await set_up_api(hass, fpp)
    assert state(hass, "media_player.fpp") == "idle"
    assert state(hass, "switch.fpp_viewer_control") == "unavailable"
    fpp.show_status, fpp.show_details = 200, details()
    await update(hass, entry)
    assert state(hass, "switch.fpp_viewer_control") == "on"


async def test_votes(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.show_details = details(viewerControlMode="VOTING") | {
        "votes": [request("Snow", 0, votes=2), request("Deck", 0, votes=5)]
    }
    await set_up_api(hass, fpp)
    votes = hass.states.get("sensor.fpp_songs_waiting").attributes["votes"]
    assert [(item["title"], item["votes"]) for item in votes] == [
        ("Deck!", 5),
        ("Snow!", 2),
    ]


async def test_options(hass: HomeAssistant, fpp: FakeFpp) -> None:
    entry = await add(hass, fpp)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["menu_options"] == [
        "show",
        "link",
        "daylight",
        "after_show",
        "weather",
        "song_names",
        "remote_falcon",
        "remote_falcon_alerts",
        "general",
    ]
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "remote_falcon"}
    )
    # What is saved is in the form, so nobody should be able to read it there.
    for field in flow["data_schema"].schema.values():
        assert (field.config["type"], field.config["autocomplete"]) == (
            "password",
            "off",
        )
    both = {"remote_falcon_token": " api-token ", "remote_falcon_secret": "x" * 32}

    async def submit(**more: Any) -> Any:
        return await hass.config_entries.options.async_configure(flow["flow_id"], more)

    result = await submit(remote_falcon_token="api-token")
    assert result["errors"] == {"remote_falcon_token": "remote_falcon_both"}
    for status, error in ((401, "auth"), (403, "blocked"), (500, "connect")):
        fpp.show_status = status
        result = await submit(**both)
        assert result["errors"] == {"remote_falcon_token": f"remote_falcon_{error}"}
    fpp.show_status, fpp.show_details = 200, details()
    result = await submit(**both)
    assert result["data"]["remote_falcon_token"] == "api-token"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "switch.fpp_viewer_control") == "on"
    # Emptying the fields takes them out.
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "remote_falcon"}
    )
    await submit()
    assert "remote_falcon_token" not in entry.options


async def test_options_without_plugin(hass: HomeAssistant, second: FakeFpp) -> None:
    entry = await add(hass, second)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    # A remote has no shows either, so there is nothing to choose from.
    assert flow["step_id"] == "general"


class PhoneActions:
    """Stands in for the Mobile App integration, which needs a lot installed.

    It takes and renders the same as homeassistant.components.mobile_app.
    """

    ACTION_SCHEMA = cv.DEVICE_ACTION_BASE_SCHEMA.extend(
        {
            vol.Required("type"): "notify",
            vol.Required("message"): cv.template,
            vol.Optional("title"): cv.template,
            vol.Optional("data"): cv.template_complex,
        }
    )

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def async_get_actions(self, hass: HomeAssistant, device_id: str) -> list:
        return []

    async def async_call_action_from_config(
        self, hass: HomeAssistant, config: Any, variables: Any, context: Any
    ) -> None:
        self.sent.append(
            {
                key: template.render_complex(config[key], variables)
                for key in ("message", "title", "data")
                if key in config
            }
        )


@pytest.fixture
async def phone(hass: HomeAssistant):
    """A phone, and the messages it gets."""
    actions = PhoneActions()
    mock_integration(hass, MockModule("mobile_app"))
    mock_platform(hass, "mobile_app.device_action", actions)
    entry = MockConfigEntry(domain="mobile_app", data={})
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("mobile_app", "phone")}
    )
    folder = Path(hass.config.path("blueprints/automation/fpp"))
    source = Path(__file__).parents[1] / "blueprints/automation/fpp"
    await hass.async_add_executor_job(
        lambda: shutil.copytree(source, folder, dirs_exist_ok=True)
    )

    async def automate(name: str, **inputs: Any) -> list[dict[str, Any]]:
        blueprint = {"path": f"fpp/{name}.yaml", "input": {"phone": device.id} | inputs}
        assert await async_setup_component(
            hass, "automation", {"automation": {"use_blueprint": blueprint}}
        )
        await hass.async_block_till_done()
        assert hass.states.get("automation.automation_0").state == "on"
        return actions.sent

    yield automate
    await hass.async_add_executor_job(shutil.rmtree, folder)


async def test_problem_alert(hass: HomeAssistant, fpp: FakeFpp, phone) -> None:
    entry = await add(hass, fpp)
    other = "media_player.other"
    # Automations from before 0.11.0 still have what is no longer asked.
    old = {"sensors": [FALCON, MESH], "wait": {"minutes": 1}}
    sent = await phone("problem_alert", player=["media_player.fpp"], **old)

    async def fire(solved: bool, *problems: str, device: str | None = None) -> None:
        device = device or device_id(hass, entry)
        data = {"device_id": device, "name": "FPP", "problems": list(problems)}
        hass.bus.async_fire(EVENT_SHOW_PROBLEM, data | {"solved": solved})
        await hass.async_block_till_done()

    await fire(False, "Fuse tripped on FPP: Port 1", "Garage cannot be reached")
    message = sent.pop()
    assert (message["title"], message["message"]) == (
        "Light show problem",
        "Fuse tripped on FPP: Port 1\nGarage cannot be reached",
    )
    await fire(True, "Garage cannot be reached", "FPP is not running on FPP")
    message = sent.pop()
    assert (message["title"], message["message"]) == (
        "Light show: solved",
        "No longer: Garage cannot be reached\nNo longer: FPP is not running on FPP",
    )
    await fire(False, "Something", device=other)
    assert sent == []


async def test_problem_alert_without_solved(hass: HomeAssistant, phone) -> None:
    sent = await phone("problem_alert", solved=False)
    data = {"device_id": "any", "name": "FPP", "problems": ["Something"]}
    for solved in (False, True):
        hass.bus.async_fire(EVENT_SHOW_PROBLEM, data | {"solved": solved})
        await hass.async_block_till_done()
    assert [item["message"] for item in sent] == ["Something"]


async def test_song_alert(
    hass: HomeAssistant, phone, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set(REQUEST, "unknown")
    sent = await phone("song_request", request=REQUEST, pause=10)

    async def fire(kind: str, title: str) -> None:
        freezer.tick(timedelta(minutes=4))
        song = {"event_type": kind, "title": title, "artist": "Dean", "voted": False}
        hass.states.async_set(REQUEST, dt_util.utcnow().isoformat(), song)
        await hass.async_block_till_done()

    await fire("requested", "Snow")
    assert sent == []
    await fire("queued", "Snow")
    assert sent.pop()["message"] == "Snow by Dean is about to play"
    await fire("queued", "Deck")
    await fire("queued", "Bells")
    assert sent == []
    await fire("queued", "Wizards")
    assert len(sent) == 1


async def test_song_alert_after_interruptions(
    hass: HomeAssistant, phone, freezer: FrozenDateTimeFactory
) -> None:
    """Tell about what is new, and never twice."""
    hass.states.async_set(REQUEST, "unknown")
    sent = await phone("song_request", request=REQUEST, moment="requested", pause=0)

    def ask(title: str) -> str:
        freezer.tick(0.01)
        at = dt_util.utcnow().isoformat()
        hass.states.async_set(REQUEST, at, {"event_type": "requested", "title": title})
        return at

    # Two at the same moment
    ask("Snow")
    at = ask("Deck")
    await hass.async_block_till_done()
    assert [item["message"] for item in sent] == ["Snow", "Deck"]
    assert len({item["data"]["tag"] for item in sent}) == 2
    sent.clear()

    async def come_back(state: str, title: str) -> None:
        hass.states.async_set(REQUEST, "unavailable")
        await hass.async_block_till_done()
        freezer.tick(10)
        hass.states.async_set(
            REQUEST, state, {"event_type": "requested", "title": title}
        )
        await hass.async_block_till_done()

    await come_back(at, "Deck")
    assert sent == []
    await come_back(dt_util.utcnow().isoformat(), "Bells")
    assert [item["message"] for item in sent] == ["Bells"]
    sent.clear()
    freezer.tick(3600)
    await come_back("2020-01-01T00:00:00+00:00", "Old")
    assert sent == []


async def test_requests_while_the_player_is_away(
    hass: HomeAssistant, fpp: FakeFpp, freezer: FrozenDateTimeFactory
) -> None:
    """They come from Remote Falcon, not from the player."""
    fpp.show_details = details()
    fpp.listener = listener()
    entry = await set_up_api(hass, fpp)
    entity = "event.fpp_song_request"
    fpp.plugins_away = True
    await entry.runtime_data.plugins.async_refresh()
    freezer.tick(31)
    await update(hass, entry)
    assert entry.runtime_data.plugins.last_update_success is False
    fpp.show_details = details(request("Snow", 1))
    await update(hass, entry)
    assert hass.states.get(entity).attributes["title"] == "Snow!"
