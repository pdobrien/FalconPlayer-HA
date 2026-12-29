"""A controller that only Home Assistant cannot reach."""

from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
import pytest

from custom_components.fpp.const import DOMAIN
from custom_components.fpp.journal import DATA_JOURNALS
from custom_components.fpp.relay import DATA_RELAY

from .conftest import add
from .fake_fpp import FakeFpp, song
from .harness import async_fire_time_changed
from .test_alerts import PHONE, sent

__all__ = ["sent"]  # a fixture

STALLED = "fppd main loop is stalled"
STILL_PLAYS = (
    "FPP cannot be reached, but it still plays. Look at its Wi-Fi or its cable"
)


def connect(one: FakeFpp, other: FakeFpp) -> None:
    """Put them on a network of their own, next to the one of the house."""
    for number, (this, that) in enumerate(((one, other), (other, one)), 1):
        address = f"10.0.0.{number}"
        this.wired = {address: that}
        this.peers = [
            {
                "address": item,
                "hostname": that.name,
                "typeId": 1,
                "uuid": that.uuid,
                "local": 0,
            }
            for item in (f"192.168.1.{number}", address)
        ]


@pytest.fixture
async def show(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    freezer: FrozenDateTimeFactory,
) -> Any:
    """A show with two controllers. Return how to let time pass."""
    fpp.plugins = []
    fpp.items = [song("Snow", duration=9000)]
    await add(hass, fpp, options={"notify": [PHONE]})
    await add(hass, second)
    connect(fpp, second)
    fpp.play_item(1)
    second.state, second.sequence = "playing", "Snow.fseq"

    async def wait(seconds: int) -> None:
        for _ in range(seconds // 15):
            freezer.tick(15)
            for item in hass.config_entries.async_entries(DOMAIN):
                if item.state is ConfigEntryState.LOADED:
                    await item.runtime_data.status.async_refresh()
            async_fire_time_changed(hass)
            await hass.async_block_till_done(wait_background_tasks=True)

    await wait(60)
    return wait


def log(hass: HomeAssistant) -> list[str]:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    return [item.text for item in hass.data[DATA_JOURNALS].get(entry).happenings]


async def test_player(
    hass: HomeAssistant,
    fpp: FakeFpp,
    show: Any,
    sent,
    hass_ws_client,
) -> None:
    """The Wi-Fi of the player is gone, and the show goes on."""
    player, _ = hass.config_entries.async_entries(DOMAIN)

    async def heard() -> list[Any]:
        client = await hass_ws_client(hass)
        await client.send_json_auto_id({"type": "fpp/power"})
        assert (await client.receive_json())["success"]
        event = (await client.receive_json(timeout=5))["event"]
        await client.close()
        return [one["heard"] for one in event.values()]

    assert await heard() == [None, None]
    fpp.unreachable = True
    await show(180)
    assert [text for _, _, text in sent] == [STILL_PLAYS]
    about = {
        "by": "Garage",
        "running": True,
        "plays": True,
        "playing": "Snow",
        "warnings": [],
    }
    assert await heard() == [about, None]

    # What hung there was not to be seen so far.
    fpp.warnings = [STALLED, "MQTT Disconnected"]
    await show(30)
    assert "FPP hangs on FPP" in log(hass)
    assert await heard() == [about | {"warnings": fpp.warnings}, None]
    fpp.warnings = []
    await show(30)
    assert log(hass)[-1] == "No longer: FPP hangs on FPP"
    assert await heard() == [about, None]

    # Then its power goes, too. That is worse, and not solved.
    sent.clear()
    fpp.off = True
    await show(180)
    assert [text for _, _, text in sent] == ["FPP cannot be reached"]
    assert await heard() == [None, None]
    assert not any(text.startswith(f"No longer: {STILL_PLAYS}") for text in log(hass))

    sent.clear()
    fpp.off = fpp.unreachable = False
    await show(180)
    assert {title for _, title, _ in sent} == {"Light show: solved"}
    assert hass.data[DATA_RELAY].get(player) is None


async def test_show_ends(hass: HomeAssistant, fpp: FakeFpp, show: Any, sent) -> None:
    """After the end of the show, nobody wants to hear about it any more."""
    fpp.unreachable = True
    await show(180)
    assert len(sent) == 1
    fpp.idle()
    await show(180)
    fpp.off = True
    sent.clear()
    await show(600)
    assert sent == []


async def test_remote(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    show: Any,
    sent,
) -> None:
    """The player tells about a remote, also when it got lost for good."""
    second.unreachable = True
    await show(180)
    assert [text for _, _, text in sent] == [
        "Garage cannot be reached, but it still plays. Look at its Wi-Fi or its cable"
    ]
    sent.clear()
    second.off = True
    await show(180)
    assert [(title, text) for _, title, text in sent] == [
        ("Light show problem", "Garage cannot be reached")
    ]


@pytest.mark.parametrize(
    ("change", "state"),
    [({"password": "x"}, (True, False)), ({"running": False}, (False, False))],
)
async def test_after_a_restart(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    show: Any,
    change: dict[str, Any],
    state: tuple[bool, bool],
) -> None:
    """Home Assistant starts while it is out of reach, and it tells little."""
    entry = hass.config_entries.async_entries(DOMAIN)[1]
    second.unreachable = True
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    for key, value in change.items():
        setattr(second, key, value)
    await show(30)
    heard = hass.data[DATA_RELAY].get(entry)
    assert (heard.status.running, heard.plays) == state


async def test_does_not_ask_all_the_time(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, show: Any
) -> None:
    """A controller may be off for days, or on purpose."""
    second.off = True
    await show(600)
    # This one also reads that list now and then.
    player = hass.config_entries.async_entries(DOMAIN)[0]
    await player.runtime_data.boards.async_shutdown()
    fpp.requests.clear()
    await show(1800)
    asked = fpp.requests.count(("GET", "fppd/multiSyncSystems"))
    assert 5 <= asked <= 7
    hass.states.async_set("switch.garage", "off")
    entry = hass.config_entries.async_entries(DOMAIN)[1]
    hass.config_entries.async_update_entry(
        entry, options={"power_switch": "switch.garage"}
    )
    fpp.requests.clear()
    await show(900)
    assert ("GET", "fppd/multiSyncSystems") not in fpp.requests
