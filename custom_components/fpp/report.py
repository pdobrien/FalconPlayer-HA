"""A file for people who want to report a problem.

GitHub has no way to attach a file from here: that needs someone who is signed in
there. So the card makes this file, and opens GitHub with everything filled in.

Issues are public. So this takes out what tells where or who someone is, and what
opens a door. That goes over the finished text, because nobody can know in advance
where a message of Home Assistant or FPP mentions an address.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from datetime import timedelta
from ipaddress import ip_address
import json
import re
from secrets import token_hex
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from aiohttp import web
from homeassistant.components.http import (
    KEY_HASS,
    KEY_HASS_USER,
    HomeAssistantView,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME, __version__
from homeassistant.core import HomeAssistant
from homeassistant.helpers.json import ExtendedJSONEncoder
from homeassistant.helpers.system_info import async_get_system_info
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import (
    CONF_REMOTE_FALCON_SECRET,
    CONF_REMOTE_FALCON_TOKEN,
    DOMAIN,
    LOGGER,
)
from .diagnostics import async_get_config_entry_diagnostics
from .entity import is_remote
from .journal import DATA_JOURNALS

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry

ADDRESS = "/api/fpp/report/{key}/{name}"
# How much of the logs goes in
DAYS = timedelta(days=3)
LINES = 400
SYSTEM_LOG = "system_log"

SECRETS = (
    CONF_PASSWORD,
    CONF_USERNAME,
    CONF_REMOTE_FALCON_TOKEN,
    CONF_REMOTE_FALCON_SECRET,
)
# Everyone may know these.
PUBLIC = ("github.com", "home-assistant.io", "remotefalcon.com", "pulsemesh.io")
SITE = re.compile(
    r"\b((?:https?|wss?|mqtts?|rtsps?)://)([^/\s\"'\\<>?#]+)", re.IGNORECASE
)
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MAC = re.compile(r"\b[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}\b", re.IGNORECASE)
IP4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?!\.?\d)")
IP6 = re.compile(
    r"(?<![\w:.])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![\w:])", re.IGNORECASE
)
HOST = re.compile(
    r"\b(?:[\w-]+\.)+(?:local|lan|home|internal|localdomain|ts\.net|nabu\.casa|"
    r"duckdns\.org|remotefalcon\.com)\b",
    re.IGNORECASE,
)
# Tokens and the like: long, with letters and digits
TOKEN = re.compile(r"\b(?=[A-Za-z]*\d)(?=\d*[A-Za-z])[A-Za-z0-9]{24,}\b")


class Cleaner:
    """Takes out what should not be public.

    The same address gets the same number everywhere, so that it can still be seen
    which lines belong together.
    """

    def __init__(self, secrets: list[str]) -> None:
        """Initialize, with what must not appear in any case."""
        self._known: dict[str, str] = {}
        # In the text, they look the way JSON writes them.
        written = {json.dumps(secret)[1:-1] for secret in secrets if len(secret) > 3}
        self._secrets = sorted(written, key=len, reverse=True)

    def _number(self, kind: str) -> Callable[[re.Match[str]], str]:
        def name(match: re.Match[str]) -> str:
            return self._name(kind, match[0])

        return name

    def _name(self, kind: str, value: str) -> str:
        value = value.casefold()
        if value not in self._known:
            count = sum(name.startswith(f"<{kind} ") for name in self._known.values())
            self._known[value] = f"<{kind} {count + 1}>"
        return self._known[value]

    def _site(self, match: re.Match[str]) -> str:
        host = match[2].rpartition("@")[2]
        name = host.partition(":")[0].casefold()
        if any(name in (site, f"www.{site}", f"docs.{site}") for site in PUBLIC):
            return match[1] + host
        return match[1] + self._name("address", host)

    def _ip(self, match: re.Match[str]) -> str:
        try:
            address = ip_address(match[0])
        except ValueError:
            return match[0]  # such as a time
        if address.is_loopback or address.is_unspecified:
            return match[0]
        return self._name("address", match[0])

    def clean(self, text: str) -> str:
        """Return the text without them."""
        for secret in self._secrets:
            text = text.replace(secret, "<removed>")
        text = SITE.sub(self._site, text)
        text = MAIL.sub("<mail>", text)
        text = MAC.sub(self._number("device"), text)
        text = IP4.sub(self._ip, text)
        text = IP6.sub(self._ip, text)
        text = HOST.sub(self._number("address"), text)
        return TOKEN.sub("<removed>", text)


def _secrets(hass: HomeAssistant) -> list[str]:
    """Return what must not be in it, wherever it appears."""
    # A short number would be found everywhere.
    places = str(hass.config.latitude), str(hass.config.longitude)
    found = [place for place in places if len(place) > 6]
    for entry in hass.config_entries.async_entries(DOMAIN):
        values = {**entry.data, **entry.options}
        found += [str(values[key]) for key in SECRETS if values.get(key)]
        if host := urlsplit(values.get(CONF_URL) or "").hostname:
            # An address becomes a number below. This is for a name of its own.
            found += [host] if "." in host and not host[-1].isdigit() else []
    for url in (hass.config.internal_url, hass.config.external_url):
        if url and (host := urlsplit(url).hostname):
            found.append(host)
    return [one for one in found if one != "localhost"]


async def _async_describe(hass: HomeAssistant, entry: FppConfigEntry) -> dict[str, Any]:
    """Return everything about one controller, also when something is wrong with it."""
    loaded = entry.state is ConfigEntryState.LOADED
    since = (dt_util.utcnow() - DAYS).timestamp()
    data: dict[str, Any] = {
        "name": entry.title,
        "state": entry.state.value,
        "reason": entry.reason,
        "logs": [
            f"{dt_util.as_local(dt_util.utc_from_timestamp(one.at)):%m-%d %H:%M:%S} "
            f"{'! ' if one.problem else ''}{one.controller or entry.title} ({one.source}): {one.text}"
            + (f" ({one.count} times)" if one.count > 1 else "")
            for one in hass.data[DATA_JOURNALS].get(entry).happenings
            if one.until >= since
        ][-LINES:],
    }
    if loaded:
        try:
            data["diagnostics"] = await async_get_config_entry_diagnostics(hass, entry)
        except Exception as error:  # noqa: BLE001 - it may be what they want to report
            LOGGER.exception("Could not get the diagnostics of %s", entry.title)
            data["diagnostics"] = f"{type(error).__name__}: {error}"
    return data


def _system_log(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return what Home Assistant logged about this integration."""
    records = getattr(hass.data.get(SYSTEM_LOG), "records", None)
    if records is None:
        return []
    return [
        record | {"timestamp": dt_util.utc_from_timestamp(record["timestamp"])}
        for record in records.to_list()
        if f"custom_components.{DOMAIN}" in str(record.get("name"))
        or f"custom_components/{DOMAIN}/" in str(record)
    ]


async def _async_versions(hass: HomeAssistant, browser: str) -> list[str]:
    """Return what everybody asks first."""
    integration = await async_get_integration(hass, DOMAIN)
    system = await async_get_system_info(hass)
    lines = [
        f"FalconPlayer-HA {integration.version}",
        f"Home Assistant {__version__} ({system.get('installation_type')})",
    ]
    entry: FppConfigEntry
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is not ConfigEntryState.LOADED:
            lines.append("A controller that is off or cannot be reached")
            continue
        info = entry.runtime_data.system.data.info
        role = "Remote" if is_remote(entry) else "Player"
        lines.append(f"{role}: FPP {info.version} on {info.model}")
        lines += [
            f"  {board['model']}" for board in entry.runtime_data.boards.describe()
        ]
    # One line for many of the same
    counted = {line: lines.count(line) for line in lines}
    lines = [f"{line} ({n}x)" if n > 1 else line for line, n in counted.items()]
    return [*lines, *([f"Browser: {browser}"] if browser else [])]


class Reports:
    """Keeps the last few until someone fetched them."""

    def __init__(self) -> None:
        """Initialize."""
        self._made: deque[tuple[str, str, str]] = deque(maxlen=3)

    def get(self, key: str) -> tuple[str, str] | None:
        """Return the name and the text of one."""
        return next((made for known, *made in self._made if known == key), None)

    async def async_make(
        self, hass: HomeAssistant, told: str, card: dict[str, Any]
    ) -> dict[str, Any]:
        """Put everything together."""
        now = dt_util.now()
        versions = await _async_versions(hass, str(card.get("browser") or ""))
        report = {
            "made": now,
            "told": told,
            "versions": versions,
            "card": card,
            "controllers": [
                await _async_describe(hass, entry)
                for entry in hass.config_entries.async_entries(DOMAIN)
            ],
            "home_assistant_log": _system_log(hass),
        }
        cleaner = Cleaner(_secrets(hass))

        def write() -> str:
            text = json.dumps(
                report, cls=ExtendedJSONEncoder, indent=1, ensure_ascii=False
            )
            return cleaner.clean(text)

        text = await hass.async_add_executor_job(write)
        key, name = token_hex(16), f"falconplayer-report-{now:%Y%m%d-%H%M}.json"
        self._made.append((key, name, text))
        return {
            "path": ADDRESS.format(key=key, name=name),
            "name": name,
            "size": len(text.encode()),
            # For the form, which is as public as the file
            "told": cleaner.clean(told),
            "versions": cleaner.clean("\n".join(versions)),
        }


DATA_REPORTS: HassKey[Reports] = HassKey(f"{DOMAIN}_reports")


class ReportView(HomeAssistantView):
    """Gives the file to the browser or the app."""

    url = ADDRESS
    name = "api:fpp:report"

    async def get(self, request: web.Request, key: str, name: str) -> web.Response:
        """Return one, to look at it or to keep it."""
        if not request[KEY_HASS_USER].is_admin:
            raise web.HTTPForbidden
        if not (made := request.app[KEY_HASS].data[DATA_REPORTS].get(key)):
            raise web.HTTPNotFound
        name, text = made
        return web.Response(
            text=text,
            content_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
            },
        )
