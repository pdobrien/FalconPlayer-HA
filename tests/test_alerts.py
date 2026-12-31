"""Messages that the integration sends by itself."""

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp.const import DOMAIN
from custom_components.fpp.entity import device_id
from custom_components.fpp.watch import AGAIN as TWICE

from .conftest import add
from .fake_fpp import FakeFpp, song
from .harness import MockConfigEntry, async_fire_time_changed
from .test_plugins import _addresses, details, listener, request, update  # noqa: F401

PHONE = "notify.phone"
AGAIN = TWICE.removeprefix(" for the second time.")
PSA = {"file": "Lights off.fseq", "name": "Lights off"}


@pytest.fixture
def sent(hass: HomeAssistant) -> list[tuple[str, str, str]]:
    """The messages, as target, title and text."""
    messages: list[tuple[str, str, str]] = []

    async def send(call: ServiceCall) -> None:
        if call.data["entity_id"] == "notify.broken":
            raise HomeAssistantError("No internet")
        messages.append(
            (call.data["entity_id"], call.data["title"], call.data["message"])
        )

    hass.services.async_register("notify", "send_message", send)
    return messages


async def configure(hass: HomeAssistant, entry: MockConfigEntry, **new: Any) -> None:
    """Fill in the form."""
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "show"}
    )
    await hass.config_entries.options.async_configure(flow["flow_id"], new)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_check(hass: HomeAssistant, fpp: FakeFpp, sent) -> None:
    """It takes no more than choosing a phone."""
    fpp.restart_flag = 0
    fpp.plugins = []
    start = int(dt_util.utcnow().timestamp()) + 1805
    fpp.shows = [("Christmas Show", start, start + 9000)]
    fpp.contents = {"Christmas Show": ["Carol of the Bells"]}
    entry = await add(hass, fpp, options={"check_minutes": 0})

    async def press() -> None:
        await hass.services.async_call(
            "button", "press", {"entity_id": "button.fpp_check_show_now"}, blocking=True
        )
        await hass.async_block_till_done()

    await press()
    assert sent == []
    await configure(hass, entry, check_minutes=0, notify=["notify.broken", PHONE])
    await press()
    assert sent == [
        (PHONE, "Ready for the show", "Christmas Show starts in 30 minutes.")
    ]
    sent.clear()
    await configure(hass, entry, check_minutes=0, notify=[PHONE], alert_ready=False)
    await press()
    assert sent == []
    fpp.contents = {"Christmas Show": ["Gone"]}
    fpp.warnings = ["Hot"]
    await press()
    assert sent == [
        (
            PHONE,
            "The show is not ready",
            (
                "FPP does not have Gone\nChristmas Show starts in 30 minutes.\n"
                "Good to know: FPP: Hot"
            ),
        )
    ]
    # Emptying the field ends it.
    await configure(hass, entry, check_minutes=0)
    assert "notify" not in entry.options


async def test_requests(
    hass: HomeAssistant, fpp: FakeFpp, sent, freezer: FrozenDateTimeFactory
) -> None:
    """Right away with the API, and only once."""
    fpp.show_details = details()
    fpp.listener = listener()
    entry = await add(
        hass,
        fpp,
        options={
            "notify": [PHONE],
            "remote_falcon_token": "t",
            "remote_falcon_secret": "s" * 32,
        },
    )
    fpp.show_details = details(request("Snow", 1))
    await update(hass, entry)
    assert sent == [(PHONE, "Song request", "Snow! by Band")]
    now = int(dt_util.utcnow().timestamp())
    fpp.listener = listener(lastInsert={"at": now, "ok": True, "sequence": "Snow"})
    fpp.show_details = details(request("Deck", 1))
    await update(hass, entry, 2)
    assert len(sent) == 1  # too soon after the first
    freezer.tick(timedelta(minutes=11))
    fpp.show_details = details(request("Bells", 1))
    await update(hass, entry)
    assert sent[1][2] == "Bells! by Band"


async def test_requests_without_api(hass: HomeAssistant, fpp: FakeFpp, sent) -> None:
    entry = await add(hass, fpp, options={"notify": [PHONE], "request_pause": 0})
    now = int(dt_util.utcnow().timestamp())
    for at, name, kind in ((now, "Snow", "request"), (now + 1, "Deck", "vote")):
        fpp.listener = listener(
            lastFetch={"at": now, "kind": kind, "error": False},
            lastInsert={"at": at, "ok": True, "sequence": name},
        )
        await update(hass, entry, 2)
    assert sent == [
        (PHONE, "Song request", "Snow is about to play"),
        (PHONE, "Voted for by visitors", "Deck is about to play"),
    ]


async def ask(hass: HomeAssistant, connect: Any, entry: MockConfigEntry, **data: Any):
    """Ask as the card does."""
    client = await connect(hass)
    device = device_id(hass, entry)
    await client.send_json_auto_id(
        {"type": "fpp/remote_falcon/alerts", "device_id": device, **data}
    )
    answer = await client.receive_json()
    await hass.async_block_till_done(wait_background_tasks=True)
    return answer


ALL = {
    "notify": ["notify.tablet"],
    "alert_requests": True,
    "alert_request_plays": True,
    "alert_remote_falcon": True,
    "request_pause": 0,
}


async def test_falcon_options(
    hass: HomeAssistant, fpp: FakeFpp, sent, hass_ws_client
) -> None:
    """Nothing changes with the update, until someone chooses."""
    entry = await add(
        hass, fpp, options={"notify": [PHONE], "alert_problems": False, "x": 1}
    )
    usual = {
        "notify": [PHONE],
        "alert_requests": True,
        "alert_request_plays": False,
        "alert_remote_falcon": False,
        "request_pause": 10,
        "account": False,
    }
    assert (await ask(hass, hass_ws_client, entry))["result"] == usual
    setups = entry.runtime_data
    answer = await ask(hass, hass_ws_client, entry, options=ALL)
    assert answer["result"] == ALL | {"account": False}
    assert entry.runtime_data is setups
    assert entry.options["notify"] == [PHONE] and entry.options["x"] == 1
    assert (await ask(hass, hass_ws_client, entry, test=True))["success"]
    ((phone, title, _),) = sent
    assert (phone, title) == ("notify.tablet", "Remote Falcon")
    # Nobody is a choice, and not the same as none made.
    answer = await ask(hass, hass_ws_client, entry, options=ALL | {"notify": []})
    assert answer["result"]["notify"] == []
    for wrong in ({"notify": ["light.phone"]}, {"request_pause": 241}):
        answer = await ask(hass, hass_ws_client, entry, options=ALL | wrong)
        assert answer["error"]["code"] == "invalid_format"

    # The same in the options of the integration
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "remote_falcon_alerts"}
    )
    new = {key: value for key, value in ALL.items() if key != "notify"}
    await hass.config_entries.options.async_configure(flow["flow_id"], new)
    assert entry.options["remote_falcon_notify"] == []
    assert entry.options["notify"] == [PHONE]


async def play(hass: HomeAssistant, fpp: FakeFpp, entry, name: str) -> None:
    """Let FPP play a sequence."""
    fpp.state, fpp.sequence = "playing", f"{name}.fseq"
    await entry.runtime_data.status.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)


ACCOUNT = {"remote_falcon_token": "t", "remote_falcon_secret": "s" * 32}
FALCON_ALL = {
    ("remote_falcon_notify" if key == "notify" else key): value
    for key, value in ALL.items()
}


async def test_requested_song_plays(hass: HomeAssistant, fpp: FakeFpp, sent) -> None:
    """From asking to playing, and nothing about what the owner adds."""
    fpp.show_details = details()
    fpp.listener = listener()
    entry = await add(hass, fpp, options=ACCOUNT | FALCON_ALL)
    await play(hass, fpp, entry, "Bells")
    fpp.show_details = details(
        request("Snow", 1), request("Deck", 2, ownerRequested=True)
    )
    await update(hass, entry)
    assert [text for *_, text in sent] == ["Snow! by Band"]
    now = int(dt_util.utcnow().timestamp())

    async def queue(name: str, at: int, kind: str = "request") -> None:
        fpp.listener = listener(
            lastFetch={"at": now, "kind": kind, "error": False},
            lastInsert={"at": at, "ok": True, "sequence": name},
        )
        await update(hass, entry, 2)

    sent.clear()
    await queue("Snow", now)
    assert sent == []  # not yet
    await play(hass, fpp, entry, "Snow")
    assert sent == [("notify.tablet", "Playing a request", "Snow")]
    await play(hass, fpp, entry, "Snow")
    await queue("Deck", now + 1)
    await play(hass, fpp, entry, "Deck")
    assert len(sent) == 1
    # The winner of a vote was not told before.
    sent.clear()
    await queue("Bells", now + 2, "vote")
    await play(hass, fpp, entry, "Bells")
    assert sent == [("notify.tablet", "Playing the winner of the vote", "Bells")]
    # The usual playlist is no news.
    sent.clear()
    await play(hass, fpp, entry, "Snow")
    assert sent == []


async def test_one_message_without_api(hass: HomeAssistant, fpp: FakeFpp, sent) -> None:
    """Then nobody knows about a request before it is about to play."""
    fpp.listener = listener()
    entry = await add(hass, fpp, options=FALCON_ALL | {"psas": [PSA]})
    now = int(dt_util.utcnow().timestamp())
    for at, name in ((now, "Snow"), (now + 1, "Lights off")):
        fpp.listener = listener(lastInsert={"at": at, "ok": True, "sequence": name})
        await update(hass, entry, 2)
        await play(hass, fpp, entry, name)
    assert sent == [("notify.tablet", "Playing a request", "Snow")]


async def test_falcon_problems_during_a_show(
    hass: HomeAssistant, fpp: FakeFpp, sent, freezer: FrozenDateTimeFactory
) -> None:
    """They go to who wants them, and also tell when Home Assistant hears nothing."""
    fpp.listener, fpp.show_details = listener(), details()
    fpp.items = [song("Snow", duration=9000)]
    entry = await add(hass, fpp, options=ACCOUNT | FALCON_ALL | {"notify": [PHONE]})
    events = []
    hass.bus.async_listen("fpp_show_problem", lambda event: events.append(event.data))

    async def wait(seconds: int) -> list[tuple[str, str, str]]:
        sent.clear()
        for _ in range(seconds // 15):
            freezer.tick(15)
            fpp.listener = {
                **listener(**more),
                "now": int(dt_util.utcnow().timestamp()),
            }
            fpp.listener["status"]["updatedAt"] = fpp.listener["now"] - 2
            await entry.runtime_data.status.async_refresh()
            await update(hass, entry)
            async_fire_time_changed(hass)
            await hass.async_block_till_done()
        return list(sent)

    more: dict[str, Any] = {}
    fpp.show_status = 503
    assert await wait(180) == []  # no show
    fpp.show_status = 200
    fpp.play_item(1)
    assert await wait(180) == []
    more = {"lastHeartbeat": {"at": 1, "ok": False}}
    fpp.show_status = 503
    problem = ("notify.tablet", "Remote Falcon problem")
    assert await wait(120) == [(*problem, "Remote Falcon does not answer")]
    assert events[-1]["problems"] == ["Remote Falcon: Remote Falcon does not answer"]
    # The plugin has it back, but Home Assistant does not.
    more = {}
    fpp.show_status = 401
    messages = await wait(120)
    lost = "The API token is not accepted any more. You do not hear about new requests"
    assert (*problem, lost) in messages
    solved = ("notify.tablet", "Remote Falcon: solved")
    assert (*solved, "No longer: Remote Falcon does not answer") in messages
    fpp.show_status = 200
    assert await wait(120) == [(*solved, f"No longer: {lost}")]
    # A problem of both kinds makes two messages, each for its own phone.
    fpp.ports = [{"name": "Port 1", "enabled": True, "status": False, "ma": 0}]
    await entry.runtime_data.hardware.async_refresh()
    more = {"lastHeartbeat": {"at": 1, "ok": False}}
    assert sorted(await wait(180)) == [
        (PHONE, "Light show problem", "Fuse tripped on FPP: Port 1"),
        (*problem, "Remote Falcon does not answer for the second time." + AGAIN),
    ]


async def test_problems_during_a_show(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    sent,
    freezer: FrozenDateTimeFactory,
) -> None:
    fpp.plugins = ["remote-falcon"]
    fpp.listener = listener()
    fpp.items = [song("Snow", duration=9000)]
    await add(hass, fpp, options={"notify": [PHONE]})
    await add(hass, second)
    entries = hass.config_entries.async_entries(DOMAIN)

    async def wait(seconds: int) -> list[tuple[str, str]]:
        """Let time pass, and return the messages of it."""
        sent.clear()
        for _ in range(seconds // 15):
            freezer.tick(15)
            for item in entries:
                await item.runtime_data.status.async_refresh()
                await item.runtime_data.hardware.async_refresh()
                await item.runtime_data.plugins.async_refresh()
            async_fire_time_changed(hass)
            await hass.async_block_till_done()
        return [(title, text) for _, title, text in sent]

    # Without a show, nothing is a problem.
    second.off = True
    assert await wait(180) == []
    second.off = False
    fpp.play_item(1)
    second.state, second.sequence = "playing", "Snow.fseq"
    assert await wait(180) == []

    # An interruption, and then problems that stay. A missing controller takes
    # longer, because a missing answer is normal at first.
    second.off = True
    assert await wait(45) == []
    second.off = False
    assert await wait(120) == []
    second.off = True
    fpp.ports = [{"name": "Port 1", "enabled": True, "status": False, "ma": 0}]
    assert await wait(240) == [
        ("Light show problem", "Fuse tripped on FPP: Port 1"),
        ("Light show problem", "Garage cannot be reached"),
    ]
    second.off = False
    fpp.ports = []
    messages = await wait(240)
    assert {title for title, _ in messages} == {"Light show: solved"}
    assert "No longer: Garage cannot be reached" in "".join(
        text for _, text in messages
    )

    # When the player drops out, that is all there is to tell.
    fpp.off = True
    assert await wait(240) == [("Light show problem", "FPP cannot be reached")]
    fpp.off = False
    assert await wait(240) == [
        ("Light show: solved", "No longer: FPP cannot be reached")
    ]

    # FPP crashes, and starts again.
    fpp.running = False
    assert await wait(180) == [("Light show problem", "FPP is not running on FPP")]
    fpp.running = True
    assert await wait(180) == [
        ("Light show: solved", "No longer: FPP is not running on FPP")
    ]

    # What comes and goes is told once more, and then only when it lasts.
    fpp.off = True
    ((_, text),) = await wait(180)
    assert text.startswith("FPP cannot be reached for the second time.")
    fpp.off = False
    assert await wait(300) == []
    for _ in range(3):
        fpp.off = True
        assert await wait(180) == []
        fpp.off = False
        assert await wait(120) == []
    assert await wait(600) == [
        ("Light show: solved", "No longer: FPP cannot be reached")
    ]
    fpp.off = True
    assert await wait(300) == []
    assert await wait(420) == [("Light show problem", "FPP cannot be reached")]
    fpp.off = False
    await wait(660)

    # After the show, everything goes off.
    fpp.idle()
    assert await wait(120) == []
    fpp.off = second.off = True
    assert await wait(240) == []


async def test_outlets_during_a_show(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, sent, freezer
) -> None:
    fpp.plugins = []
    fpp.items = [song("Snow", duration=9000)]
    hass.states.async_set("switch.porch", "on", {"friendly_name": "Porch"})
    hass.states.async_set("switch.garage", "on", {"friendly_name": "Garage outlet"})
    await add(hass, fpp, options={"notify": [PHONE], "power_switch": "switch.porch"})
    await add(hass, second, options={"power_switch": "switch.garage"})
    entries = hass.config_entries.async_entries(DOMAIN)

    async def wait(seconds: int) -> list[str]:
        sent.clear()
        for _ in range(seconds // 15):
            freezer.tick(15)
            for item in entries:
                await item.runtime_data.status.async_refresh()
            async_fire_time_changed(hass)
            await hass.async_block_till_done()
        return [text for _, _, text in sent]

    fpp.play_item(1)
    second.state, second.sequence = "playing", "Snow.fseq"
    assert await wait(120) == []
    # Part of the show stays dark.
    hass.states.async_set("switch.garage", "off", {"friendly_name": "Garage outlet"})
    second.off = True
    assert await wait(240) == ["Garage has no power: Garage outlet is off"]
    # Someone ends the show at the plug.
    hass.states.async_set("switch.porch", "off", {"friendly_name": "Porch"})
    fpp.off = True
    assert await wait(600) == []


async def test_diagnostics_leave_out_the_phone(hass: HomeAssistant, fpp: FakeFpp):
    from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics

    entry = await add(hass, fpp, options={"notify": ["notify.pats_phone"]})
    assert "pats_phone" not in str(
        await async_get_config_entry_diagnostics(hass, entry)
    )
