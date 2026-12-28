"""Adding, discovering and changing controllers."""

from ipaddress import ip_address
from unittest.mock import patch

from homeassistant.config_entries import (
    SOURCE_INTEGRATION_DISCOVERY,
    SOURCE_USER,
    SOURCE_ZEROCONF,
    ConfigEntryState,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
import pytest

from custom_components.fpp.api import FppClient, parse_url
from custom_components.fpp.const import DOMAIN

from .conftest import add
from .fake_fpp import FakeFpp


@pytest.mark.parametrize(
    ("typed", "url"),
    [
        ("192.168.1.50", "http://192.168.1.50"),
        (" fpp.local ", "http://fpp.local"),
        ("fpp.local:8080", "http://fpp.local:8080"),
        ("http://fpp.local/index.php", "http://fpp.local"),
        ("https://fpp.local", "https://fpp.local"),
    ],
)
def test_parse_url(typed: str, url: str) -> None:
    assert parse_url(typed) == url


@pytest.mark.parametrize("typed", ["", "ftp://x", "http://", "a b:c"])
def test_parse_url_invalid(typed: str) -> None:
    with pytest.raises(ValueError):
        parse_url(typed)


async def start(hass: HomeAssistant, source: str = SOURCE_USER, data=None):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": source}, data=data
    )


async def test_user(hass: HomeAssistant, fpp: FakeFpp) -> None:
    flow = await start(hass)
    assert flow["type"] is FlowResultType.FORM
    for bad, error in (("ftp://x", {"host": "invalid_host"}),):
        flow = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"host": bad}
        )
        assert flow["errors"] == error
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": "127.0.0.1:1"}
    )
    assert flow["errors"] == {"base": "cannot_connect"}
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": f"127.0.0.1:{fpp.port}"}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["title"] == "FPP"
    assert flow["data"] == {"url": fpp.url}
    assert flow["result"].unique_id == "M1-1000"
    await hass.async_block_till_done()

    flow = await start(hass)
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": fpp.url}
    )
    assert flow["reason"] == "already_configured"


async def test_not_fpp(hass: HomeAssistant, fpp: FakeFpp) -> None:
    flow = await start(hass)
    with patch.object(fpp, "info", return_value={"name": "WLED"}):
        flow = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"host": fpp.url}
        )
    assert flow["errors"] == {"base": "not_fpp"}


async def test_password(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.password = "secret"
    flow = await start(hass)
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": fpp.url}
    )
    assert flow["step_id"] == "auth"
    assert not flow["errors"]
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"username": "admin", "password": "wrong"}
    )
    assert flow["errors"] == {"base": "invalid_auth"}
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"username": "admin", "password": "secret"}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    entry = flow["result"]
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    # The password changes: Home Assistant asks for the new one.
    fpp.password = "changed"
    await entry.runtime_data.status.async_refresh()
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "reauth_confirm"
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"username": "admin", "password": "changed"}
    )
    assert flow["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def test_peers_are_offered(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp
) -> None:
    peer = {
        "uuid": second.uuid,
        "address": "127.0.0.1",
        "port": second.port,
        "hostname": "Garage",
        "typeId": 0x47,
        "local": 0,
    }
    fpp.peers = [
        {**peer, "uuid": fpp.uuid, "local": 1, "port": fpp.port},
        {**peer, "uuid": fpp.uuid, "port": fpp.port},  # heard on eth1 as well
        {**peer, "port": 1},  # its address on the private show network
        {**peer, "address": "fe80::1%eth0"},
        peer,
        {**peer, "uuid": "F16", "typeId": 0x88},  # not running FPP
        {**peer, "uuid": ""},
    ]
    await add(hass, fpp)
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_INTEGRATION_DISCOVERY
    assert flow["context"]["title_placeholders"] == {"name": "Garage"}
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["data"] == {"url": second.url}
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(hass.config_entries.async_loaded_entries(DOMAIN)) == 2
    assert hass.states.get("sensor.garage_mode").state == "remote"


async def test_peer_with_password(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp
) -> None:
    second.password = "secret"
    fpp.peers = [
        {
            "uuid": second.uuid,
            "address": "127.0.0.1",
            "port": second.port,
            "hostname": "Garage",
            "typeId": 0x47,
        }
    ]
    await add(hass, fpp)
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["title_placeholders"] == {"name": "Garage"}
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert flow["step_id"] == "auth"
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"username": "admin", "password": "secret"}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["result"].unique_id == second.uuid
    await hass.async_block_till_done(wait_background_tasks=True)


def announcement(address: str) -> ZeroconfServiceInfo:
    return ZeroconfServiceInfo(
        ip_address=ip_address(address),
        ip_addresses=[ip_address(address)],
        port=32320,
        hostname="FPP.local.",
        type="_fppd._udp.local.",
        name="FPP._fppd._udp.local.",
        properties={},
    )


async def test_zeroconf(hass: HomeAssistant, fpp: FakeFpp) -> None:
    # Discovery uses port 80; send that to the fake controller.
    real = FppClient.__init__

    def redirect(self, session, url, username=None, password=None, address=None):
        real(self, session, fpp.url, username, password, address)

    with patch.object(FppClient, "__init__", redirect):
        flow = await start(hass, SOURCE_ZEROCONF, announcement("192.168.1.50"))
        assert flow["step_id"] == "confirm"
        flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
        entry = flow["result"]
        assert entry.data == {"url": "http://192.168.1.50"}
        await hass.async_block_till_done()

        # A second address of a controller that works fine changes nothing.
        flow = await start(hass, SOURCE_ZEROCONF, announcement("192.168.1.51"))
        assert flow["reason"] == "already_configured"
        assert entry.data == {"url": "http://192.168.1.50"}

        # One that stopped answering is followed to its new address.
        entry.runtime_data.status.last_update_success = False
        flow = await start(hass, SOURCE_ZEROCONF, announcement("192.168.1.52"))
        assert flow["reason"] == "already_configured"
        assert entry.data == {"url": "http://192.168.1.52"}
        await hass.async_block_till_done()


async def test_reconfigure(hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp) -> None:
    entry = await add(hass, fpp)
    flow = await entry.start_reconfigure_flow(hass)
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": second.url}
    )
    assert flow["reason"] == "wrong_device"
    flow = await entry.start_reconfigure_flow(hass)
    await fpp.stop()
    await fpp.start()  # on another port
    new = fpp.url
    assert entry.data["url"] != new
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": new}
    )
    assert flow["reason"] == "reconfigure_successful"
    assert entry.data["url"] == new
    await hass.async_block_till_done()


async def test_options(hass: HomeAssistant, fpp: FakeFpp) -> None:
    entry = await add(hass, fpp, options={"check_minutes": 15, "mqtt_topic": "old"})
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["type"] is FlowResultType.MENU
    assert flow["menu_options"] == [
        "show",
        "link",
        "daylight",
        "after_show",
        "weather",
        "song_names",
        "general",
    ]
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "general"}
    )
    options = {"scan_interval": 5, "use_mqtt": True, "mqtt_topic": "x/#"}
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], options)
    assert flow["errors"] == {"mqtt_topic": "invalid_topic"}
    options["model_lights"] = True
    options["mqtt_topic"] = "/show/falcon/player/FPP/"
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], options)
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["mqtt_topic"] == "show/falcon/player/FPP"
    assert entry.options["check_minutes"] == 15  # from another form
    assert entry.runtime_data.status.update_interval.total_seconds() == 5
