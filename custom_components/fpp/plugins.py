"""Remote Falcon and PulseMesh, which run as plugins on the player."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
import json
from typing import TYPE_CHECKING, Any

import aiohttp
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
import jwt

from .api import FppClient, FppConnectionError, FppError, FppResponseError
from .const import (
    ACTIVE_STATES,
    DOMAIN,
    LOGGER,
    PLUGIN_PULSEMESH,
    PLUGIN_REMOTE_FALCON,
    REMOTE_FALCON_URL,
)

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry, FppStatusCoordinator

# During a show, and the rest of the time
PLUGIN_INTERVALS = (timedelta(seconds=10), timedelta(seconds=30))
# Remote Falcon asks for 5 seconds or slower.
SHOW_INTERVALS = (timedelta(seconds=10), timedelta(seconds=60))
# Look this often for plugins that were added or removed
INSTALLED_INTERVAL = timedelta(minutes=5)
# The listener reports every 10 seconds. Its own page warns after this long.
LISTENER_SILENT = 90
# Before a show, look at a new problem again after this many seconds.
CONFIRM_DELAY = 5
# A song that went wrong says something about the connection for this long.
RECENT = 15 * 60

MULTISYNC_PROBLEMS = {
    "off": "MultiSync is off in FPP, so PulseMesh cannot follow the show",
    "restart_pending": "Restart FPP to turn on MultiSync, which PulseMesh needs",
    "remote_mode": "PulseMesh has to run on the player, not on a remote",
}
# Why PulseMesh turns a connector away
REFUSALS = {
    "cloud_player_display": "The display is set to a Cloud Player on pulsemesh.io",
    "not_designated_connector": "The display follows another player on pulsemesh.io",
    "not_paired_to_display": "The player is no longer paired with the display",
    "display_archived": "The display is archived on pulsemesh.io",
    "display_not_found": "PulseMesh cannot find the display",
    "role_mismatch": "PulseMesh wants the player to be paired again",
    "entitlement_denied": "The PulseMesh plan or display settings do not allow this",
}


@dataclass(frozen=True, slots=True)
class QueuedSong:
    """A song that visitors chose, as Remote Falcon handed it to FPP."""

    sequence: str
    at: datetime
    voted: bool = False


@dataclass(frozen=True, slots=True)
class RemoteFalcon:
    """What the plugin's listener reports about itself."""

    problems: tuple[str, ...] = ()
    mode: str | None = None
    playlist: str | None = None
    version: str | None = None
    queued: QueuedSong | None = None


@dataclass(frozen=True, slots=True)
class PulseMesh:
    """What the PulseMesh Connector reports about itself."""

    problems: tuple[str, ...] = ()
    files: str | None = None
    version: str | None = None
    # Since version 2: how many songs it has, and which ones phones cannot play yet
    songs: int | None = None
    songs_not_ready: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FppPluginData:
    """The plugins, as far as they are installed and could be read."""

    installed: frozenset[str] = frozenset()
    remote_falcon: RemoteFalcon | None = None
    pulsemesh: PulseMesh | None = None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _time(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) else 0


def parse_remote_falcon(data: dict[str, Any]) -> RemoteFalcon:
    """Judge the listener's report the way the plugin's own page does."""
    if not (status := _dict(data.get("status"))):
        return RemoteFalcon(problems=("The listener has not reported anything yet",))
    # Both times come from FPP, so its clock does not have to be right.
    now = _time(data.get("now"))
    fetch, insert = _dict(status.get("lastFetch")), _dict(status.get("lastInsert"))
    problems = []
    silent = now - _time(status.get("updatedAt"))
    if silent > LISTENER_SILENT:
        problems.append(
            f"The listener stopped reporting {max(silent // 60, 1)} minutes ago"
        )
    elif _dict(status.get("lastHeartbeat")).get("ok") is False:
        problems.append("Remote Falcon does not answer")
    elif status.get("modeError") and not status.get("modeConfirmed"):
        problems.append("Remote Falcon does not tell the viewer control mode")
    elif fetch.get("error") and now - _time(fetch.get("at")) < RECENT:
        problems.append("Could not ask Remote Falcon for requests")
    if insert.get("ok") is False and now - _time(insert.get("at")) < RECENT:
        problems.append(f"FPP did not accept {insert.get('sequence')}")
    if warning := _text(status.get("remotePlaylistWarning")):
        problems.append(warning.removeprefix("WARNING - "))

    queued = None
    if insert.get("ok") and (sequence := _text(insert.get("sequence"))):
        queued = QueuedSong(
            sequence.removesuffix(".fseq"),
            datetime.fromtimestamp(_time(insert.get("at")), UTC),
            fetch.get("kind") == "vote",
        )
    return RemoteFalcon(
        problems=tuple(problems),
        mode=_text(status.get("viewerControlMode")),
        playlist=_text(status.get("remotePlaylist")),
        version=_text(status.get("pluginVersion")),
        queued=queued,
    )


def _refusal(reason: str) -> str:
    if reason.startswith(("takeover", "superseded")):
        return "Another connector took over the display"
    return REFUSALS.get(reason, f"PulseMesh refused the connection: {reason}")


def parse_pulsemesh(data: dict[str, Any]) -> PulseMesh | None:
    """Judge the Connector's report, of version 1 or 2, like its own page does."""
    if not isinstance(data.get("connected"), bool):
        return None  # not a report that this version understands
    session = _dict(data.get("session"))
    reason = _text(session.get("disconnect_reason"))
    problems = []
    if session.get("unlinked") is True:
        problems.append("The player is not linked to a display on pulsemesh.io")
    elif reason and (session.get("state") == "backing_off" or not data["connected"]):
        problems.append(_refusal(reason))
    elif not data["connected"]:
        problems.append(_text(data.get("message")) or "Not connected to PulseMesh")
    elif _dict(data.get("clock")).get("lock_state") == "lost":
        problems.append("PulseMesh lost the clock that keeps phones in step")
    problems += [
        MULTISYNC_PROBLEMS[state]
        for check in data.get("checks") or []
        if check.get("key") == "fpp.multisync"
        and (state := check.get("state")) in MULTISYNC_PROBLEMS
    ]
    songs = data.get("readiness") or []
    # Songs that are being uploaded or converted, and files it could not read
    waiting = [
        _text(song.get("media_name")) for song in songs if song.get("state") != "ready"
    ] + [
        _text(file.get("file_name")) or _text(file.get("path"))
        for file in data.get("media_problems") or []
    ]
    return PulseMesh(
        problems=tuple(problems),
        files=_text(data.get("fileStatus")),
        version=_text(data.get("connectorVersion")),
        songs=len(songs) + len(data.get("media_problems") or []) or None,
        songs_not_ready=tuple(
            dict.fromkeys(name.rpartition(".")[0] or name for name in waiting if name)
        ),
    )


class FppPluginCoordinator(DataUpdateCoordinator[FppPluginData]):
    """Follows the plugins that a player has."""

    config_entry: FppConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FppConfigEntry,
        client: FppClient,
        status: FppStatusCoordinator,
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{entry.title} plugins",
            update_interval=INSTALLED_INTERVAL,
            always_update=False,
        )
        self.data = FppPluginData()
        self._client = client
        self._status = status
        self._looked: datetime | None = None
        self._suspected: set[str] = set()

    async def async_confirm(self) -> None:
        """Refresh, and find out right away whether a new problem lasts."""
        await self.async_refresh()
        if self._suspected:
            await asyncio.sleep(CONFIRM_DELAY)
            await self.async_refresh()

    async def _async_update_data(self) -> FppPluginData:
        try:
            data = await self._async_read()
        except FppError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        if data.installed & {PLUGIN_PULSEMESH, PLUGIN_REMOTE_FALCON}:
            active = self._status.data.state in ACTIVE_STATES
            self.update_interval = PLUGIN_INTERVALS[0 if active else 1]
        else:
            self.update_interval = INSTALLED_INTERVAL
        return data

    async def _async_read(self) -> FppPluginData:
        now = datetime.now(UTC)
        installed = self.data.installed
        if self._looked is None or now - self._looked >= INSTALLED_INTERVAL:
            installed = frozenset(await self._client.get_plugins())
            self._looked = now

        remote_falcon = pulsemesh = None
        if PLUGIN_REMOTE_FALCON in installed:
            try:
                remote_falcon = parse_remote_falcon(
                    await self._client.get_remote_falcon()
                )
            except FppResponseError as err:
                LOGGER.debug("This Remote Falcon plugin has no status: %s", err)
        if PLUGIN_PULSEMESH in installed:
            try:
                pulsemesh = parse_pulsemesh(await self._client.get_pulsemesh())
            except FppConnectionError:
                # FPP itself did answer, so this is about the Connector.
                pulsemesh = PulseMesh(problems=("The Connector is not running",))
            except FppResponseError as err:
                LOGGER.debug("Unexpected answer from PulseMesh: %s", err)
        return FppPluginData(
            installed,
            self._settle(PLUGIN_REMOTE_FALCON, remote_falcon, self.data.remote_falcon),
            self._settle(PLUGIN_PULSEMESH, pulsemesh, self.data.pulsemesh),
        )

    def _settle[PluginT: (RemoteFalcon, PulseMesh)](
        self, name: str, new: PluginT | None, old: PluginT | None
    ) -> PluginT | None:
        """Only report a problem that is still there the next time."""
        if new is None or not new.problems:
            self._suspected.discard(name)
        elif name not in self._suspected and old is not None and not old.problems:
            self._suspected.add(name)
            return replace(new, problems=())
        return new


# Remote Falcon's own service


class RemoteFalconError(Exception):
    """The service could not be asked."""


class RemoteFalconAuthError(RemoteFalconError):
    """The token or the secret is wrong."""


class RemoteFalconBlockedError(RemoteFalconError):
    """The protection in front of the service turned the request away."""


@dataclass(frozen=True, slots=True)
class RemoteFalconSong:
    """A song that visitors can choose."""

    sequence: str
    title: str
    artist: str | None = None
    # Added by the owner, not by a visitor
    by_owner: bool = False
    votes: int | None = None


@dataclass(frozen=True, slots=True)
class RemoteFalconShow:
    """What visitors can do now, and what they chose."""

    viewer_control: bool
    voting: bool = False
    requests: tuple[RemoteFalconSong, ...] = ()
    votes: tuple[RemoteFalconSong, ...] = ()


def _song(item: dict[str, Any], **more: Any) -> RemoteFalconSong | None:
    sequence = _dict(item.get("sequence"))
    if not (name := _text(sequence.get("name"))):
        return None
    return RemoteFalconSong(
        name.removesuffix(".fseq"),
        _text(sequence.get("displayName")) or name,
        _text(sequence.get("artist")),
        **more,
    )


def parse_show(data: dict[str, Any]) -> RemoteFalconShow:
    """Parse showDetails.

    The answer also identifies visitors and tells where the show is. None of
    that is kept.
    """
    preferences = _dict(data.get("preferences"))
    requests = sorted(
        map(_dict, data.get("requests") or []),
        key=lambda item: _time(item.get("position")),
    )
    votes = sorted(
        map(_dict, data.get("votes") or []), key=lambda item: -_time(item.get("votes"))
    )
    return RemoteFalconShow(
        viewer_control=bool(preferences.get("viewerControlEnabled")),
        voting=preferences.get("viewerControlMode") == "VOTING",
        requests=tuple(
            song
            for item in requests
            if (song := _song(item, by_owner=bool(item.get("ownerRequested"))))
        ),
        votes=tuple(
            song
            for item in votes
            if (song := _song(item, votes=_time(item.get("votes"))))
        ),
    )


async def async_get_show(
    session: aiohttp.ClientSession, token: str, secret: str
) -> RemoteFalconShow:
    """Ask Remote Falcon about the show that the token belongs to."""
    signed = jwt.encode({"accessToken": token}, secret, algorithm="HS256")
    try:
        async with session.get(
            f"{REMOTE_FALCON_URL}/showDetails",
            headers={"Authorization": f"Bearer {signed}", "Accept": "application/json"},
            timeout=aiohttp.ClientTimeout(total=15),
        ) as response:
            status, text = response.status, await response.text(errors="replace")
    except (aiohttp.ClientError, TimeoutError) as err:
        raise RemoteFalconError(str(err) or type(err).__name__) from err
    if status == HTTPStatus.UNAUTHORIZED:
        raise RemoteFalconAuthError("The API token or secret is not accepted")
    if status == HTTPStatus.FORBIDDEN:
        raise RemoteFalconBlockedError("Remote Falcon blocks requests from here")
    if status != HTTPStatus.OK:
        raise RemoteFalconError(f"HTTP {status}")
    try:
        data = json.loads(text)
    except ValueError as err:
        raise RemoteFalconError("The answer is not JSON") from err
    return parse_show(_dict(data))


class RemoteFalconCoordinator(DataUpdateCoordinator[RemoteFalconShow]):
    """Follows the requests and votes, with the owner's API token."""

    config_entry: FppConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FppConfigEntry,
        session: aiohttp.ClientSession,
        token: str,
        secret: str,
        status: FppStatusCoordinator,
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{entry.title} Remote Falcon",
            update_interval=SHOW_INTERVALS[1],
            always_update=False,
            request_refresh_debouncer=Debouncer(
                hass, LOGGER, cooldown=3, immediate=False
            ),
        )
        self._session = session
        self._token = token
        self._secret = secret
        self._status = status

    async def _async_update_data(self) -> RemoteFalconShow:
        active = self._status.data.state in ACTIVE_STATES
        self.update_interval = SHOW_INTERVALS[0 if active else 1]
        try:
            return await async_get_show(self._session, self._token, self._secret)
        except RemoteFalconError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="remote_falcon_failed",
                translation_placeholders={"error": str(err)},
            ) from err


@callback
def next_request(entry: FppConfigEntry) -> RemoteFalconSong | None:
    """Return the request that plays next, which goes before the playlist."""
    data = entry.runtime_data
    status = data.status.data
    if (
        data.show is None
        or not data.show.last_update_success
        or data.show.data is None
        or not data.show.data.viewer_control
        or status.ending
        or status.state != "playing"
    ):
        return None
    playing = (status.sequence or "").removesuffix(".fseq")
    return next(
        (song for song in data.show.data.requests if song.sequence != playing), None
    )
