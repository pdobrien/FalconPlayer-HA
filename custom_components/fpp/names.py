"""Keeps controllers reachable that are set up by a name ending in .local.

Such a name is only valid for two minutes. Then it has to be looked up again
with multicast, which weak Wi-Fi often loses, even when everything else still
gets through. So remember the address, and use it until the name is back.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import aiohttp
from homeassistant.components import zeroconf
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
from yarl import URL
from zeroconf import AddressResolverIPv4, IPVersion, Zeroconf

from .api import FppClient, FppError
from .const import LOGGER

LOOKUP_TIMEOUT = 3000
# After this long without a request, the address may be someone else's.
TRUST = timedelta(minutes=1)


class LocalName:
    """The last known address of one controller."""

    def __init__(
        self,
        hass: HomeAssistant,
        instance: Zeroconf,
        session: aiohttp.ClientSession,
        url: str,
        uuid: str | None,
        username: str | None,
        password: str | None,
    ) -> None:
        """Initialize."""
        self._hass = hass
        self._zeroconf = instance
        self._session = session
        self._url = URL(url)
        self._uuid = uuid
        self._login = (username, password)
        self._addresses: list[str] = []
        self._confirmed: str | None = None
        self._used: datetime | None = None
        self._lock = asyncio.Lock()
        self._lookup: asyncio.Task[bool] | None = None

    async def async_get_url(self) -> str | None:
        """Return the URL with the address, or None to go by the name."""
        name = self._resolver()
        if name.load_from_cache(self._zeroconf):
            self._addresses = name.parsed_addresses(IPVersion.V4Only)
            self._confirmed = None
            return None
        if not self._addresses:
            return None
        self._async_look_up()
        async with self._lock:
            now = dt_util.utcnow()
            if self._used is None or now - self._used > TRUST:
                self._confirmed = None
            if self._confirmed is None:
                self._confirmed = await self._async_confirm()
            self._used = now
            return self._confirmed

    @callback
    def async_failed(self) -> None:
        """Do not trust the address after a request that failed."""
        self._confirmed = None

    def _resolver(self) -> AddressResolverIPv4:
        return AddressResolverIPv4(f"{self._url.host}.")

    @callback
    def _async_look_up(self) -> None:
        """Ask for the name in the meantime."""
        if self._lookup is None or self._lookup.done():
            self._lookup = self._hass.async_create_background_task(
                self._resolver().async_request(self._zeroconf, LOOKUP_TIMEOUT),
                f"fpp look up {self._url.host}",
            )

    async def _async_confirm(self) -> str | None:
        """Return the URL where this controller still is."""
        for address in self._addresses:
            url = str(self._url.with_host(address)).rstrip("/")
            try:
                info = await FppClient(self._session, url, *self._login).get_info()
            except FppError:
                continue
            if info.uuid and info.uuid == self._uuid:
                LOGGER.debug("Using %s until %s is back", address, self._url.host)
                return url
        return None


async def async_get_local_name(
    hass: HomeAssistant,
    session: aiohttp.ClientSession,
    url: str,
    uuid: str | None,
    username: str | None,
    password: str | None,
) -> LocalName | None:
    """Return what keeps this URL working, if it needs that."""
    parsed = URL(url)
    # A certificate is for the name, not for the address.
    if parsed.scheme != "http" or not (parsed.host or "").lower().endswith(".local"):
        return None
    instance = await zeroconf.async_get_instance(hass)
    return LocalName(hass, instance, session, url, uuid, username, password)
