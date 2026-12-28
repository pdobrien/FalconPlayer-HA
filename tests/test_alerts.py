"""Messages that the integration sends by itself."""

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp.const import DOMAIN

from .conftest import add
from .fake_fpp import FakeFpp, song
from .harness import MockConfigEntry, async_fire_time_changed
from .test_plugins import _addresses, details, listener, request, update  # noqa: F401

PHONE = "notify.phone"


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
