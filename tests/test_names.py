"""Controllers with a name that ends in .local."""

import socket
from unittest.mock import AsyncMock

import aiohttp
from aiohttp.abc import AbstractResolver
from homeassistant.core import HomeAssistant
import pytest
from zeroconf import DNSAddress, DNSCache

from custom_components.fpp import names
from custom_components.fpp.api import FppClient, FppConnectionError
from custom_components.fpp.names import LocalName, async_get_local_name

from .fake_fpp import FakeFpp


class Network(AbstractResolver):
    """Multicast that can stop working, like on weak Wi-Fi."""

    def __init__(self) -> None:
        self.cache = DNSCache()
        self.works = True
        self.asked = 0

    def announce(self) -> None:
        self.cache.async_add_records(
            [DNSAddress("fpp.local.", 1, 1, 120, socket.inet_aton("127.0.0.1"))]
        )

    async def resolve(self, host, port=0, family=socket.AF_INET):
        assert host == "fpp.local"
        self.asked += 1
        if not self.works:
            raise OSError(None, "MDNS lookup failed")
        self.announce()
        return [
            {
                "hostname": host,
                "host": "127.0.0.1",
                "port": port,
                "family": socket.AF_INET,
                "proto": 0,
                "flags": 0,
            }
        ]

    async def close(self) -> None:
        pass


@pytest.fixture
async def network(monkeypatch: pytest.MonkeyPatch):
    found = Network()

    class Resolver(names.AddressResolverIPv4):
        async def async_request(self, *_) -> bool:
            if found.works:
                found.announce()
            return found.works

    monkeypatch.setattr(names, "AddressResolverIPv4", Resolver)
    return found


async def test_name_gets_lost(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, network: Network, freezer
) -> None:
    url = f"http://fpp.local:{fpp.port}"
    connector = aiohttp.TCPConnector(
        resolver=network, use_dns_cache=False, force_close=True
    )
    async with aiohttp.ClientSession(connector=connector) as session:
        name = LocalName(hass, network, session, url, fpp.uuid, None, None)
        client = FppClient(session, url, address=name)
        await client.get_status()
        assert await name.async_get_url() is None  # The name works.

        # The name is no longer valid, and looking it up fails.
        network.works = False
        freezer.tick(130)
        asked = network.asked
        fpp.requests.clear()
        for _ in range(3):
            await client.get_status()
        assert network.asked == asked
        # Once, it makes sure that this is still the same controller.
        assert [path for _, path in fpp.requests].count("system/info") == 1
        await client.get_plugins()

        # Something else has the address now.
        uuid, fpp.uuid = fpp.uuid, second.uuid
        fpp.off = True
        with pytest.raises(FppConnectionError):
            await client.get_status()
        fpp.off = False
        with pytest.raises(FppConnectionError):
            await client.get_status()
        fpp.uuid = uuid
        await client.get_status()

        # The name is back.
        network.works = True
        await client.get_status()
        await hass.async_block_till_done(wait_background_tasks=True)
        assert await name.async_get_url() is None


async def test_only_for_local_names(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(names.zeroconf, "async_get_instance", AsyncMock())
    for url, wanted in (
        ("http://fpp.local", True),
        ("http://FPP.local:8080", True),
        ("http://192.168.1.5", False),
        ("http://fpp.example.com", False),
        ("https://fpp.local", False),
    ):
        found = await async_get_local_name(hass, None, url, "uuid", None, None)
        assert (found is not None) is wanted, url
