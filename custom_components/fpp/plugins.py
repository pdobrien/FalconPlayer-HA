"""Remote Falcon and PulseMesh, which run as plugins on the player."""

from __future__ import annotations

import asyncio
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
import json
from pathlib import PurePosixPath
import re
from typing import TYPE_CHECKING, Any

import aiohttp
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
import jwt

from .api import (
    FppClient,
    FppConnectionError,
    FppItem,
    FppResponseError,
    music_file,
)
from .const import (
    ACTIVE_STATES,
    CONF_REMOTE_FALCON_SECRET,
    CONF_REMOTE_FALCON_TOKEN,
    CONF_SONG_NAMES,
    DOMAIN,
    LOGGER,
    NAMES_FILE,
    NAMES_REMOTE_FALCON,
    NAMES_TAGS,
    PLUGIN_ANNOUNCEMENTS,
    PLUGIN_PULSEMESH,
    PLUGIN_REMOTE_FALCON,
    PLUGIN_TAILSCALE,
    REMOTE_FALCON_URL,
    STATE_PLAYING,
)
from .coordinator import FppCoordinator
from .psa import psas_of

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry, FppStatusCoordinator

# During a show, and the rest of the time
PLUGIN_INTERVALS = (timedelta(seconds=10), timedelta(seconds=30))
# Remote Falcon asks for 5 seconds or slower.
SHOW_INTERVALS = (timedelta(seconds=10), timedelta(seconds=60))
# Tailscale's status takes a small controller some work, so ask less during a show.
TAILSCALE_INTERVALS = (timedelta(minutes=5), timedelta(minutes=1))
# Someone may be choosing their announcements in FPP.
ANNOUNCEMENTS_INTERVAL = timedelta(minutes=1)
# Its log tells what it played, whoever started it. The first look goes back further.
ANNOUNCEMENTS_LOG = "plugin-fpp-AnnouncementAssistant.log"
PLAYS_INTERVAL = timedelta(minutes=5)
PLAYS_LINES = (2000, 300)
PLAY = re.compile(
    r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\] \[aa_play\] COUNT: \w+ slot=(\d+)"
)
# Look this often for plugins that were added or removed
INSTALLED_INTERVAL = timedelta(minutes=5)
# The listener reports every 10 seconds. Its own page warns after this long.
LISTENER_SILENT = 90
# Before a show, look at a new problem again after this many seconds.
CONFIRM_DELAY = 5
# A song that went wrong says something about the connection for this long.
RECENT = 15 * 60
# After a song change, the plugin can take a while to tell Remote Falcon.
WRONG_SONG_AFTER = timedelta(minutes=1)

# What Remote Falcon gives a PSA as its votes, so that it comes first
PSA_VOTES = 2000
PSA_WORD = re.compile(r"(?<![a-z])psas?(?![a-z])", re.IGNORECASE)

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


TAILSCALE_PROBLEMS = {
    "needs_auth": "Tailscale needs someone to sign in",
    "needs_approval": "Waits for approval in the Tailscale admin console",
    "daemon_down": "Tailscale is not running",
    "not_installed": "Tailscale itself is not installed",
}


@dataclass(frozen=True, slots=True)
class Tailscale:
    """How the Tailscale plugin is connected."""

    state: str
    problems: tuple[str, ...] = ()
    # The address and name of the controller in the network
    ip: str | None = None
    dns_name: str | None = None


@dataclass(frozen=True, slots=True)
class Announcement:
    """A recording that can play over the music."""

    slot: int
    name: str
    # In FPP's folder for music
    file: str
    length: float | None = None
    missing: bool = False
    # Whether it may stop another one
    interrupts: bool = False

    @property
    def spaced(self) -> bool:
        """Return whether its file has a space in its name.

        The command of the plugin takes only what is before it (seen with 1.1.5).
        """
        return any(map(str.isspace, self.file))


@dataclass(frozen=True, slots=True)
class AnnouncementAssistant:
    """What someone set up in the plugin Announcement Assistant."""

    announcements: tuple[Announcement, ...] = ()
    # Seconds in which the plugin leaves out another one
    pause: int = 0
    # How loud the music still is, in percent: the lowest and the highest
    music: tuple[int, int] | None = None
    # How many the plugin has room for
    places: int = 6
    played_today: int = 0
    last_played: datetime | None = None
    last: str | None = None

    @property
    def problems(self) -> list[str]:
        """Return what someone has to put right in FPP."""
        return [
            f"The recording of {one.name} is not in FPP any more"
            if one.missing
            else f"Announcement Assistant cannot play {one.name}, because the file "
            "has a space in its name. Rename it in FPP, and choose it again"
            for one in self.announcements
            if one.missing or one.spaced
        ]


@dataclass(frozen=True, slots=True)
class FppPluginData:
    """The plugins, as far as they are installed and could be read."""

    installed: frozenset[str] = frozenset()
    remote_falcon: RemoteFalcon | None = None
    pulsemesh: PulseMesh | None = None
    tailscale: Tailscale | None = None
    announcements: AnnouncementAssistant | None = None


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


def parse_announcements(data: dict[str, Any]) -> AnnouncementAssistant:
    """Return the places of the plugin that have a recording."""
    behavior = _text(data.get("behavior")) or "ignore"
    buttons = data.get("buttons")
    found, levels = [], []
    for slot, button in enumerate(buttons if isinstance(buttons, list) else []):
        button = _dict(button)
        if file := _text(button.get("file")):
            level = str(button.get("duck") or data.get("duck") or "").strip(" %")
            if level.isdecimal():
                levels.append(int(level))
            found.append(
                Announcement(
                    slot,
                    _text(button.get("label")) or f"Announcement {slot + 1}",
                    music_file(file),
                    interrupts=behavior == "interrupt"
                    or button.get("interrupt") is True,
                )
            )
    pause = data.get("cooldown", 3)
    return AnnouncementAssistant(
        tuple(found),
        int(pause)
        if behavior == "ignore" and isinstance(pause, (int, float)) and pause > 0
        else 0,
        (min(levels), max(levels)) if levels else None,
    )


def parse_plays(text: str) -> set[tuple[datetime, int]]:
    """Return when the plugin played which of its places, on FPP's clock."""
    return {
        (datetime.strptime(at, "%Y-%m-%d %H:%M:%S"), int(slot))
        for at, slot in PLAY.findall(text)
    }


def parse_tailscale(data: dict[str, Any]) -> Tailscale | None:
    """Judge the plugin's status, like its own page does."""
    if not (state := _text(data.get("state"))):
        return None
    problems = []
    if text := TAILSCALE_PROBLEMS.get(state):
        reason = _text(data.get("start_error"))
        problems.append(f"{text}: {reason[:200]}" if reason else text)
    if state == "connected":
        if data.get("route_conflicts") and data.get("routes_accepted") is not False:
            problems.append(
                "A route in Tailscale can cut this controller off from your network"
            )
        if data.get("userspace") is True:
            problems.append("FPP's password does not count for visitors from Tailscale")
    return Tailscale(
        state, tuple(problems), _text(data.get("ip")), _text(data.get("dns_name"))
    )


class FppPluginCoordinator(FppCoordinator[FppPluginData]):
    """Follows the plugins that a player has."""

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
        self._asked_tailscale: datetime | None = None
        self._suspected: set[str] = set()
        self._lengths: dict[str, float] = {}
        self._plays: set[tuple[datetime, int]] = set()
        self._asked_plays: datetime | None = None
        self._played = True

    @callback
    def async_played(self) -> None:
        """Look at the log of the announcements the next time."""
        self._played = True

    async def async_confirm(self) -> None:
        """Refresh, and find out right away whether a new problem lasts."""
        await self.async_refresh()
        if self._suspected:
            await asyncio.sleep(CONFIRM_DELAY)
            await self.async_refresh()

    async def _async_read(self) -> FppPluginData:
        data = await self._async_ask_plugins()
        active = self._status.data.state in ACTIVE_STATES
        if data.installed & {PLUGIN_PULSEMESH, PLUGIN_REMOTE_FALCON}:
            self.update_interval = PLUGIN_INTERVALS[0 if active else 1]
        elif PLUGIN_ANNOUNCEMENTS in data.installed:
            self.update_interval = ANNOUNCEMENTS_INTERVAL
        elif PLUGIN_TAILSCALE in data.installed:
            self.update_interval = TAILSCALE_INTERVALS[0 if active else 1]
        else:
            self.update_interval = INSTALLED_INTERVAL
        return data

    async def _async_ask_plugins(self) -> FppPluginData:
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
                if not self._status.answers:
                    raise
                # FPP itself did answer, so this is about the Connector.
                pulsemesh = PulseMesh(problems=("The Connector is not running",))
            except FppResponseError as err:
                LOGGER.debug("Unexpected answer from PulseMesh: %s", err)
        tailscale = self.data.tailscale if PLUGIN_TAILSCALE in installed else None
        if PLUGIN_TAILSCALE in installed and self._ask_tailscale(now):
            self._asked_tailscale = now
            try:
                tailscale = self._settle(
                    PLUGIN_TAILSCALE,
                    parse_tailscale(await self._client.get_tailscale()),
                    self.data.tailscale,
                )
            except FppResponseError as err:
                LOGGER.debug("This Tailscale plugin has no status: %s", err)
                tailscale = None
            except FppConnectionError as err:
                if not self._status.answers:
                    raise
                # Only Tailscale is stuck, which says nothing about the others.
                LOGGER.debug("Tailscale does not answer: %s", err)
                tailscale = None
        return FppPluginData(
            installed,
            self._settle(PLUGIN_REMOTE_FALCON, remote_falcon, self.data.remote_falcon),
            self._settle(PLUGIN_PULSEMESH, pulsemesh, self.data.pulsemesh),
            tailscale,
            await self._async_ask_announcements()
            if PLUGIN_ANNOUNCEMENTS in installed
            else None,
        )

    async def _async_ask_announcements(self) -> AnnouncementAssistant:
        """Read what can play over the music."""
        try:
            plugin = parse_announcements(await self._client.get_announcement_settings())
        except FppResponseError:
            return AnnouncementAssistant()  # Nobody has set it up yet.
        await self._async_ask_plays()
        found = []
        for one in plugin.announcements:
            if not (length := self._lengths.get(one.file)):
                length = await self._client.get_media_length(one.file)
                if length:
                    self._lengths[one.file] = length
            # FPP does not tell this about recordings in a folder of their own.
            missing = length is None and "/" not in one.file
            found.append(replace(one, length=length, missing=missing))
        plugin = replace(plugin, announcements=tuple(found))
        today = dt_util.now().date()
        self._plays = {play for play in self._plays if play[0].date() >= today}
        if not self._plays:
            return plugin
        at, slot = max(self._plays)
        return replace(
            plugin,
            played_today=len(self._plays),
            last_played=at.replace(tzinfo=dt_util.get_default_time_zone()),
            last=next((one.name for one in found if one.slot == slot), None),
        )

    async def _async_ask_plays(self) -> None:
        """Read what played since the last time, and which recordings are gone."""
        now, asked = dt_util.utcnow(), self._asked_plays
        if asked and not self._played and now - asked < PLAYS_INTERVAL:
            return
        try:
            lines = PLAYS_LINES[1 if asked else 0]
            text = await self._client.get_log(ANNOUNCEMENTS_LOG, lines)
        except FppResponseError:
            text = ""  # It begins with the first one.
        except FppConnectionError:
            return  # This is only good to know, so the next time will do.
        self._plays |= parse_plays(text)
        self._asked_plays, self._played = now, False
        try:
            there = set(await self._client.get_media())
        except (FppConnectionError, FppResponseError):
            return
        self._lengths = {
            file: length
            for file, length in self._lengths.items()
            if file in there or "/" in file
        }

    def _ask_tailscale(self, now: datetime) -> bool:
        """Return whether it is time to ask again."""
        if self._asked_tailscale is None or PLUGIN_TAILSCALE in self._suspected:
            return True
        active = self._status.data.state in ACTIVE_STATES
        # A bit early is better than one round later.
        wait = TAILSCALE_INTERVALS[0 if active else 1] - timedelta(seconds=5)
        return now - self._asked_tailscale >= wait

    def _settle[PluginT: (RemoteFalcon, PulseMesh, Tailscale)](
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
    image: str | None = None
    # Added by the owner or by Remote Falcon itself, not by a visitor
    by_owner: bool = False
    votes: int | None = None


@dataclass(frozen=True, slots=True)
class RemoteFalconShow:
    """What visitors can do now, and what they chose."""

    viewer_control: bool
    voting: bool = False
    requests: tuple[RemoteFalconSong, ...] = ()
    votes: tuple[RemoteFalconSong, ...] = ()
    # How many requests can wait, if there is a limit, and whether it is reached
    limit: int | None = None
    full: bool = False
    # What visitors can choose from, and what takes a break after it played
    offered: int = 0
    resting: tuple[str, ...] = ()
    # What the viewer page says is playing
    playing: str | None = None
    # What visitors see that is not right
    problems: tuple[str, ...] = ()
    # The PSAs that it told about so far
    psas: tuple[RemoteFalconSong, ...] = ()
    # Whether it lines one up right now
    lines_up_psa: bool = False
    # Every song by the name of its sequence, in lower case
    songs: dict[str, RemoteFalconSong] = field(default_factory=dict)

    def find(self, name: str | None) -> RemoteFalconSong | None:
        """Return a song by the name of its sequence or media file."""
        return self.songs.get(PurePosixPath(name).stem.casefold()) if name else None


def _song(item: dict[str, Any], **more: Any) -> RemoteFalconSong | None:
    sequence = _dict(item.get("sequence"))
    if not (name := _text(sequence.get("name"))):
        return None
    return RemoteFalconSong(
        name.removesuffix(".fseq"),
        _text(sequence.get("displayName")) or name,
        _text(sequence.get("artist")),
        _image(sequence.get("imageUrl")),
        **more,
    )


def _image(value: Any) -> str | None:
    url = _text(value)
    return url if url and url.lower().startswith(("https://", "http://")) else None


def _is_automatic(request: dict[str, Any], psas: Container[str]) -> bool:
    """Return whether Remote Falcon itself added it, such as an announcement.

    Where a visitor's address would be, some have a word in capitals. A PSA has
    nothing there, but so do the visitors as soon as another song plays.
    """
    if request.get("ownerRequested"):
        return False
    visitor = request.get("viewerRequested")
    return _name(request) in psas or (
        isinstance(visitor, str)
        and visitor.replace("_", "").isalpha()
        and visitor.isupper()
    )


def _name(item: dict[str, Any]) -> str:
    """Return the name of a sequence, to compare it."""
    name = _text(_dict(item.get("sequence")).get("name")) or ""
    return name.removesuffix(".fseq").casefold()


def _is_psa_vote(vote: dict[str, Any]) -> bool:
    return vote.get("votes") == PSA_VOTES and not vote.get("ownerVoted")


def _find_psas(data: dict[str, Any]) -> list[str]:
    """Return the names of the PSAs, as far as the answer has them.

    There is no list of them. But each one that Remote Falcon lets play is also in
    the votes, with a number that nothing else has. And people call them that.
    """
    found = [
        _name(vote)
        for vote in map(_dict, data.get("votes") or [])
        if _is_psa_vote(vote)
    ] + [
        _name(request)
        for request in map(_dict, data.get("requests") or [])
        if request.get("viewerRequested") == "PSA"
    ]
    for sequence in map(_dict, data.get("sequences") or []):
        words = (
            sequence.get(key) for key in ("name", "displayName", "group", "category")
        )
        if any(PSA_WORD.search(word) for word in words if isinstance(word, str)):
            found.append(_name({"sequence": sequence}))
    return list(dict.fromkeys(filter(None, found)))


def _is_offered(sequence: dict[str, Any]) -> bool:
    """Return whether the viewer page lists a song."""
    index = sequence.get("index")
    return (
        bool(sequence.get("visible"))
        and sequence.get("active") is not False
        and isinstance(index, int)
        and index >= 0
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
    resting_groups = {
        _text(group.get("name"))
        for group in map(_dict, data.get("sequenceGroups") or [])
        if _time(group.get("visibilityCount")) > 0
    }
    songs, resting, offered = {}, [], 0
    for sequence in map(_dict, data.get("sequences") or []):
        if not (song := _song({"sequence": sequence})):
            continue
        songs[song.sequence.casefold()] = song
        if _is_offered(sequence):
            offered += 1
            # The songs of a group take a break together.
            group = _text(sequence.get("group"))
            if (
                group in resting_groups
                if group
                else _time(sequence.get("visibilityCount")) > 0
            ):
                resting.append(song.title)
    psas = _find_psas(data)
    limit = _time(preferences.get("jukeboxDepth")) or None
    waiting = sum(not _is_automatic(item, psas) for item in requests)
    return RemoteFalconShow(
        viewer_control=bool(preferences.get("viewerControlEnabled")),
        voting=preferences.get("viewerControlMode") == "VOTING",
        requests=tuple(
            song
            for item in requests
            if (
                song := _song(
                    item,
                    by_owner=bool(item.get("ownerRequested"))
                    or _is_automatic(item, psas),
                )
            )
        ),
        votes=tuple(
            song
            for item in votes
            if item.get("votes") != PSA_VOTES
            and (song := _song(item, votes=_time(item.get("votes"))))
        ),
        limit=limit,
        full=limit is not None and waiting >= limit,
        offered=offered,
        resting=tuple(resting),
        # Old answers do not have it. An empty one means that nothing plays.
        playing=str(data["playingNow"] or "").strip() if "playingNow" in data else None,
        psas=tuple(songs[name] for name in psas if name in songs),
        lines_up_psa=any(map(_is_psa_vote, map(_dict, data.get("votes") or [])))
        or any(item.get("viewerRequested") == "PSA" for item in requests),
        songs=songs,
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
        self._wrong_since: datetime | None = None
        # Why Home Assistant gets no answer, in words
        self._lost: str | None = None

    @property
    def lost(self) -> str | None:
        """Return why nobody hears about new requests, or None."""
        return None if self.last_update_success else self._lost

    @property
    def problems(self) -> tuple[str, ...]:
        """Return what visitors see that is not right."""
        return self.data.problems if self.data and self.last_update_success else ()

    def _compare(self, show: RemoteFalconShow) -> RemoteFalconShow:
        """Compare the viewer page with what FPP really plays."""
        status = self._status.data
        # The plugin tells the same: the sequence, or else the media file.
        name = PurePosixPath(status.sequence or status.song or "").stem
        if (
            not self._status.answers
            or status.state != STATE_PLAYING
            or not name
            or show.playing is None
            or show.playing.casefold() == name.casefold()
        ):
            self._wrong_since = None
            return show
        now = datetime.now(UTC)
        self._wrong_since = self._wrong_since or now
        if now - self._wrong_since < WRONG_SONG_AFTER:
            return show
        # Without the names, because they change with every song.
        return replace(
            show,
            problems=(
                "The viewer page shows the wrong song"
                if show.playing
                else "The viewer page says that nothing is playing",
            ),
        )

    async def _async_update_data(self) -> RemoteFalconShow:
        active = self._status.data.state in ACTIVE_STATES
        self.update_interval = SHOW_INTERVALS[0 if active else 1]
        try:
            show = await async_get_show(self._session, self._token, self._secret)
        except RemoteFalconError as err:
            self._wrong_since = None
            self._lost = {
                RemoteFalconAuthError: "The API token is not accepted any more",
                RemoteFalconBlockedError: "It blocks requests from Home Assistant",
            }.get(type(err), "Home Assistant cannot reach it")
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="remote_falcon_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        return self._compare(show)


@callback
@dataclass(frozen=True, slots=True)
class SongName:
    """What to call a song."""

    title: str
    artist: str | None = None
    image: str | None = None


def names_from(entry: FppConfigEntry) -> str:
    """Return where someone wants the names of songs from."""
    return entry.options.get(CONF_SONG_NAMES, NAMES_REMOTE_FALCON)


def _in_remote_falcon(
    entry: FppConfigEntry, *files: str | None
) -> RemoteFalconSong | None:
    show = entry.runtime_data.show
    if show is None or show.data is None:
        return None
    return next((song for name in files if (song := show.data.find(name))), None)


def wants_tags(entry: FppConfigEntry, item: FppItem) -> bool:
    """Return whether the tags of a song would be used."""
    if names_from(entry) == NAMES_FILE:
        return False
    return names_from(entry) == NAMES_TAGS or not _in_remote_falcon(
        entry, item.sequence, item.song
    )


def name_song(
    entry: FppConfigEntry,
    sequence: str | None,
    song: str | None = None,
    known: Sequence[str | None] = (),
    request: RemoteFalconSong | None = None,
) -> SongName:
    """Return what to call a sequence with its song.

    The sources take turns, beginning with the one that someone chose. Title and
    artist always come from the same one. Artwork is only in Remote Falcon.
    """
    if sequence and (psa := psas_of(entry).get(sequence)):
        return SongName(psa)
    file = PurePosixPath(song or sequence or "").stem
    data = entry.runtime_data
    found = _in_remote_falcon(entry, sequence, song) or request
    image = found.image if found else None
    if names_from(entry) == NAMES_FILE:
        return SongName(file, None, image)

    media = song or f"{file}.mp3"
    tags = data.songs.get(media)
    names = {
        NAMES_REMOTE_FALCON: (found.title, found.artist) if found else (None, None),
        # MQTT has those of the current song before anyone can look them up.
        NAMES_TAGS: (
            data.push.media_tag("title", media) or tags.title,
            data.push.media_tag("artist", media) or tags.artist,
        ),
    }
    if names_from(entry) == NAMES_TAGS:
        names = dict(reversed(names.items()))
    for title, artist in (*names.values(), tuple(known) or (None, None)):
        if title:
            return SongName(title, artist, image)
    return SongName(file, names[NAMES_TAGS][1], image)


def name_request(entry: FppConfigEntry, request: RemoteFalconSong) -> SongName:
    """Return what to call a song that waits in Remote Falcon."""
    return name_song(entry, request.sequence, request=request)


def name_item(entry: FppConfigEntry, item: FppItem | None) -> SongName | None:
    """Return what to call an item of a playlist."""
    if item is None:
        return None
    if not item.song and not item.sequence:
        return SongName(item.label)
    return name_song(entry, item.sequence, item.song)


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


def has_remote_falcon(entry: FppConfigEntry) -> bool:
    """Return whether the options for Remote Falcon make sense here."""
    return CONF_REMOTE_FALCON_TOKEN in entry.options or (
        entry.state is ConfigEntryState.LOADED
        and PLUGIN_REMOTE_FALCON in entry.runtime_data.plugins.data.installed
    )


async def async_check_account(
    hass: HomeAssistant, options: Mapping[str, Any], token: str, secret: str
) -> str | None:
    """Try a token and a secret, and return what is wrong with them."""
    if not (token and secret):
        return "remote_falcon_both"
    if (token, secret) == (
        options.get(CONF_REMOTE_FALCON_TOKEN),
        options.get(CONF_REMOTE_FALCON_SECRET),
    ):
        return None
    try:
        await async_get_show(async_get_clientsession(hass), token, secret)
    except RemoteFalconAuthError:
        return "remote_falcon_auth"
    except RemoteFalconBlockedError:
        return "remote_falcon_blocked"
    except RemoteFalconError:
        return "remote_falcon_connect"
    return None
