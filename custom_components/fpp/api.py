"""Small async client for the Falcon Player HTTP API.

Only endpoints that exist in FPP 9.5 and later are used. This module has no Home Assistant imports.
"""

from __future__ import annotations

from base64 import b64encode
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
import json
import re
from typing import Any, Protocol
from urllib.parse import quote

import aiohttp
from yarl import URL

from .const import (
    CMD_START,
    CMD_STOP,
    FPP_TYPE_IDS,
    NEWER_BOARDS,
    OUR_PRESET,
    OUR_PRESET_ENDS,
    PULSEMESH_PORT,
    STATE_IDLE,
    STATE_NOT_RUNNING,
    STATE_PAUSED,
    STATE_PLAYING,
    STATE_PLAYING_BACKGROUND,
    STATE_PLAYING_MEDIA,
    STATE_STOPPING,
    STATE_STOPPING_LOOP,
    STATE_STOPPING_NOW,
    STATE_TESTING,
    WIFI_EXCELLENT,
    WIFI_FAIR,
    WIFI_GOOD,
    WIFI_WEAK,
)

TIMEOUT = aiohttp.ClientTimeout(total=10, connect=5)
LOG_TIMEOUT = aiohttp.ClientTimeout(total=30, connect=5)
# FPP answers a restart of fppd only once it is back up.
SYSTEM_TIMEOUT = aiohttp.ClientTimeout(total=90, connect=5)

# Pictures of plugins: how each kind of file starts, and the most to accept
ICONS = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"GIF8": "image/gif",
}
ICON_SIZE = 256 * 1024

_STATUS_NAMES = {
    "idle": STATE_IDLE,
    "playing": STATE_PLAYING,
    "paused": STATE_PAUSED,
    "stopping gracefully": STATE_STOPPING,
    "stopping gracefully after loop": STATE_STOPPING_LOOP,
    "stopping now": STATE_STOPPING_NOW,
    "testing": STATE_TESTING,
    "playing media": STATE_PLAYING_MEDIA,
    "playing background": STATE_PLAYING_BACKGROUND,
}

_STATUS_CODES = {
    1: STATE_PLAYING,
    2: STATE_STOPPING,
    3: STATE_STOPPING_LOOP,
    4: STATE_STOPPING_NOW,
    5: STATE_PAUSED,
}


class FppError(Exception):
    """Base error."""


class FppConnectionError(FppError):
    """The controller could not be reached."""


class FppCutOffError(FppConnectionError):
    """The controller was there, but closed the connection before it answered."""


class FppAuthError(FppError):
    """The controller's web UI password is missing or wrong."""


class FppNotRunningError(FppError):
    """The web server answered but the fppd daemon did not."""


class FppResponseError(FppError):
    """The controller answered with something unexpected."""


class FppCommandError(FppError):
    """FPP refused or failed a command."""


# E1.31 to everyone who listens, and ArtNet to everyone
TO_EVERYONE = (0, 2)


def _int(value: Any) -> int | None:
    """FPP reports many numbers as strings, and blanks as ''."""
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def music_file(path: str) -> str:
    """Return the name of a recording in FPP's folder for music."""
    return path.rpartition("media/music/")[2].removeprefix("music/")


def _names(value: Any) -> list[str]:
    """Return the strings in a JSON list. FPP sends null for an empty one."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def format_arg(value: Any) -> str:
    """Format a command argument. FPP takes every argument as a string."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def default_argument(description: dict[str, Any]) -> Any:
    """Return what FPP's own page would fill in for an argument."""
    if (default := description.get("default")) is not None:
        return default
    contents = description.get("contents")
    if isinstance(contents, list) and contents:
        return contents[0]
    return {"int": description.get("min") or 0, "bool": False}.get(
        str(description.get("type")), ""
    )


def parse_url(value: str) -> str:
    """Turn what a person types (IP, host, host:port or URL) into a base URL."""
    value = value.strip()
    if "://" not in value:
        value = f"http://{value}"
    url = URL(value)
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError("not a usable address")
    return str(url.origin())


@dataclass(frozen=True, slots=True)
class FppSensor:
    """One entry of the hardware sensors FPP reports."""

    label: str
    value: float
    value_type: str
    unit: str


@dataclass(frozen=True, slots=True)
class FppLights:
    """A port or model: a name and where its channels are."""

    name: str
    # First and last channel, counting from 1 like FPP's own pages.
    ranges: tuple[tuple[int, int], ...]
    channels_per_node: int = 3
    props: tuple[str, ...] = ()
    pixels: int | None = None

    @property
    def channel_set(self) -> str:
        """Return the ranges the way the tester wants them."""
        return ";".join(f"{first}-{last}" for first, last in self.ranges)


@dataclass(frozen=True, slots=True)
class FppWiring:
    """What is plugged in where. See parse_wiring for the groups."""

    board: str | None = None
    groups: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class FppGroup:
    """A group of models from xLights."""

    name: str
    # How it is called in xLights
    label: str
    members: int = 0


@dataclass(frozen=True, slots=True)
class FppPort:
    """What the controller can measure or switch on one output port."""

    name: str
    enabled: bool | None = None
    fuse_ok: bool | None = None
    milliamps: int | None = None
    # What the last count found
    pixels: int | None = None


@dataclass(frozen=True, slots=True)
class FppModelState:
    """The overlay state of one model."""

    active: bool = False
    effect: str | None = None


def is_our_preset(name: str) -> bool:
    """Return whether a command preset is one of those that end a run."""
    return name.startswith(OUR_PRESET) and name.endswith(OUR_PRESET_ENDS)


@dataclass(frozen=True, slots=True)
class FppModel:
    """How FPP draws on one model."""

    name: str
    channels: int
    channels_per_node: int
    # FPP counts its columns from the first channel, or from the last one.
    from_the_left: bool
    # Whether it is a single row, as DMX devices are
    plain: bool
    active: bool = False

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> FppModel:
        """Read what FPP tells."""
        corner = _str(data.get("StartCorner")) or "TL"
        direction = _str(data.get("Orientation")) or "horizontal"
        rows = (_int(data.get("StringCount")) or 1) * (
            _int(data.get("StrandsPerString")) or 1
        )
        return cls(
            name=_str(data.get("Name")) or "",
            channels=_int(data.get("ChannelCount")) or 0,
            channels_per_node=_int(data.get("ChannelCountPerNode")) or 3,
            from_the_left=not corner.upper().endswith("R"),
            plain=rows == 1 and direction.lower() in ("horizontal", "h"),
            active=bool(_int(data.get("isActive"))),
        )

    def place(self, channel: int) -> tuple[int, int] | None:
        """Return the column of a channel, and which of its colors that is."""
        nodes = self.channels // self.channels_per_node
        node, part = divmod(channel - 1, self.channels_per_node)
        if not self.plain or part > 2 or not 0 <= node < nodes:
            return None
        return (node if self.from_the_left else nodes - 1 - node), part


@dataclass(frozen=True, slots=True)
class FppWifi:
    """How well a controller receives its Wi-Fi."""

    signal: int  # dBm
    quality: str
    readings: tuple[int, ...] = ()


def parse_wifi(data: Any, before: FppWifi | None = None) -> FppWifi | None:
    """Parse the signal of the Wi-Fi in use, or of the best if there are more."""
    signals = []
    for item in map(_dict, data if isinstance(data, list) else []):
        level = _int(item.get("level"))
        # Without a connection it is 0. Old drivers only know a percentage.
        if level and item.get("unit") == "pct":
            level = round(level / 2) - 100
        if level and level < 0:
            signals.append(level)
    if not signals:
        return None
    # Some adapters now and then report 30 dB less for a moment. So out of the
    # last five readings, a minute apart, take the second best.
    readings = (*(before.readings if before else ()), max(signals))[-5:]
    signal = sorted(readings, reverse=True)[(len(readings) - 1) // 3]
    # It always varies a bit. That is no reason to go back and forth.
    weak = -67 if before and before.quality == WIFI_WEAK else -70
    if signal > -50:
        quality = WIFI_EXCELLENT
    elif signal > -60:
        quality = WIFI_GOOD
    else:
        # A single reading is not enough to call it weak.
        quality = WIFI_WEAK if signal <= weak and len(readings) >= 3 else WIFI_FAIR
    return FppWifi(signal, quality, readings)


def warning_key(warning: str) -> str:
    """Return a warning without measured values, which differ each time."""
    return re.sub(r"\s*\(~?\d[\d.]* ?[a-z%]+\)", "", warning)


def _node_size(string: dict[str, Any]) -> int:
    """Return the channels of one pixel: 3, or 4 with a white LED."""
    return len(str(string.get("colorOrder") or "RGB"))


def _channels(string: dict[str, Any], start: int, pixels: int) -> tuple[int, int]:
    """Return the first and last channel of a string, counting from 1."""
    group = max(_int(string.get("groupCount")) or 1, 1)
    return start + 1, start + (pixels + group - 1) // group * _node_size(string)


def _light(string: dict[str, Any], pixels: int) -> float:
    """Return how many pixels at full white draw as much as this string can."""
    brightness = _int(string.get("brightness"))
    share = 1.0 if brightness is None else min(max(brightness, 0), 100) / 100
    # A light with a single channel has one LED in place of three.
    return pixels * share * min(_node_size(string), 3) / 3


def parse_strings(data: dict[str, Any]) -> list[FppLights]:
    """Parse a pixel string output file into the ports that have pixels."""
    ports: list[FppLights] = []
    for output in data.get("channelOutputs") or []:
        output = _dict(output)
        if not output.get("enabled"):
            continue
        for port in output.get("outputs") or []:
            port = _dict(port)
            number = _int(port.get("portNumber"))
            if number is None:
                continue
            # Smart receivers chain more strings: virtualStringsB to F.
            has_receivers = any(port.get(f"virtualStrings{x}") for x in "BCDEF")
            for letter in ("", "B", "C", "D", "E", "F"):
                ranges: list[tuple[int, int]] = []
                props: list[str] = []
                sizes: set[int] = set()
                total = 0
                for string in port.get(f"virtualStrings{letter}") or []:
                    string = _dict(string)
                    pixels = _int(string.get("pixelCount")) or 0
                    start = _int(string.get("startChannel"))
                    if pixels <= 0 or start is None:
                        continue
                    size = _node_size(string)
                    ranges.append(_channels(string, start, pixels))
                    total += pixels
                    sizes.add(size)
                    if name := _str(string.get("description")):
                        props.append(name)
                if ranges:
                    suffix = letter or ("A" if has_receivers else "")
                    ports.append(
                        FppLights(
                            name=f"{number + 1}{suffix}",
                            ranges=tuple(ranges),
                            channels_per_node=sizes.pop() if len(sizes) == 1 else 3,
                            props=tuple(props),
                            pixels=total,
                        )
                    )
    return ports


# Songs of visitors and PSAs can wait on top of each other.
MOST_INSERTED = 10

# What a DMX cable can carry
DMX_CHANNELS = 512


def parse_sent_channels(data: dict[str, Any]) -> list[tuple[int, int]]:
    """Return the channels of an output file that go anywhere but to pixel ports."""
    found: list[tuple[int, int]] = []

    def add(item: dict[str, Any], least: int = 1) -> None:
        start = _int(item.get("startChannel"))
        if start:
            count = max(_int(item.get("channelCount")) or 0, least)
            found.append((start, start + count - 1))

    for output in map(_dict, data.get("channelOutputs") or []):
        if not _int(output.get("enabled")):
            continue
        if universes := output.get("universes"):
            for universe in map(_dict, universes):
                if _int(universe.get("active", 1)):
                    add(universe)
        elif output.get("type") == "BBBSerial":
            for port in map(_dict, output.get("outputs") or []):
                if (_str(port.get("outputType")) or "off").lower() != "off":
                    add(port, DMX_CHANNELS)
        elif not output.get("outputs"):
            add(output)
    return found


# The only receivers that answer
FALCON_V5_RECEIVER = "Falcon v5"


def receiver_kind(kind: int) -> str | None:
    """Return the protocol of the smart receivers, from FPP's differentialType."""
    if kind <= 0:
        return None
    if kind <= 3:
        return "Smart v1"
    if kind <= 9:
        return "Smart v2"
    return FALCON_V5_RECEIVER if kind <= 15 else "Falcon v4"


def _cables(ports: dict[int, dict[str, Any]], cape: dict[str, Any]) -> dict[int, int]:
    """Return the ports that go to a receiver, with the first port of their cable.

    A cable carries four ports. The description of the board has them. Without
    it, only smart receivers can be told apart from the board's own ports.
    """
    found: dict[int, int] = {}
    for group in cape.get("groups") or []:
        group = _dict(group)
        start = _int(group.get("start"))
        if start is None:
            continue
        kind = group.get("type")
        if kind == "differential" or (
            # A board that is plugged in, which can be for receivers or not
            kind == "expansion" and _int(ports.get(start, {}).get("expansionType")) == 1
        ):
            count = _int(group.get("count")) or (16 if kind == "expansion" else 4)
            for number in range(start, start + count):
                found[number] = number - (number - start) % 4
    for number, port in ports.items():
        if number not in found and (
            _int(port.get("differentialType"))
            or any(port.get(f"virtualStrings{letter}") for letter in "BCDEF")
        ):
            first = number - (number - 1) % 4
            found.update(dict.fromkeys(range(first, first + 4), first))
    return found


def _port_label(cape: dict[str, Any], number: int) -> str | None:
    """Return what the board calls a port, when that is not its number."""
    outputs = cape.get("outputs") or []
    label = None
    if number <= len(outputs):
        label = _str(_dict(outputs[number - 1]).get("label"))
    if label is None:
        for group in cape.get("groups") or []:
            group = _dict(group)
            start = _int(group.get("start"))
            if start is None or not (
                start <= number < start + (_int(group.get("count")) or 0)
            ):
                continue
            first = _int(group.get("portStart")) or start
            label = f"{group.get('portPrefix') or ''}{first + number - start}"
    return label if label != str(number) else None


def parse_wiring(output: dict[str, Any], cape: dict[str, Any]) -> list[dict[str, Any]]:
    """Return what is plugged in where: the board's own ports, then each receiver.

    This goes to the dashboard card and to disk, so it is made of plain types.
    """
    ports = {
        number + 1: port
        for port in map(_dict, output.get("outputs") or [])
        if (number := _int(port.get("portNumber"))) is not None
    }
    cables = _cables(ports, cape)
    titles = {
        start: _str(group.get("label"))
        for group in map(_dict, cape.get("groups") or [])
        if (start := _int(group.get("start"))) is not None
    }
    groups: dict[tuple[int, str], dict[str, Any]] = {}
    title = None
    for number in sorted(ports):
        first = cables.get(number, 0)
        title = titles.get(number, title)
        cable = [ports.get(first + i, {}) for i in range(4)] if first else []
        kind = receiver_kind(
            max((_int(port.get("differentialType")) or 0 for port in cable), default=0)
        )
        smart = kind is not None or any(
            port.get(f"virtualStrings{letter}") for port in cable for letter in "BCDEF"
        )
        for letter in "ABCDEF":
            suffix = "" if letter == "A" else letter
            props: list[dict[str, Any]] = []
            light = 0.0
            for string in ports[number].get(f"virtualStrings{suffix}") or []:
                string = _dict(string)
                pixels = _int(string.get("pixelCount")) or 0
                if pixels <= 0:
                    continue
                light += _light(string, pixels)
                name = _str(string.get("description"))
                start = _int(string.get("startChannel"))
                ranges = [] if start is None else [[*_channels(string, start, pixels)]]
                size = _node_size(string)
                if name and props and props[-1]["name"] == name:
                    # One prop, for example with a part that is less bright
                    props[-1]["pixels"] += pixels
                    props[-1]["ranges"] += ranges
                    if props[-1]["channels"] != size:
                        props[-1]["channels"] = 3
                else:
                    props.append(
                        {
                            "name": name,
                            "pixels": pixels,
                            "ranges": ranges,
                            "channels": size,
                        }
                    )
            if not props:
                continue
            key = (first, letter if first else title or "")
            group = groups.setdefault(
                key,
                {
                    "title": title,
                    "receiver": letter if smart else "" if first else None,
                    "kind": kind,
                    "first": first or None,
                    "last": first + 3 if first else None,
                    "ports": [],
                },
            )
            group["ports"].append(
                {
                    "name": f"{number}{letter if smart else ''}",
                    "label": _port_label(cape, number),
                    "props": props,
                    # What it can draw, in pixels at full white
                    "light": round(light, 1),
                }
            )
    return sorted(
        groups.values(),
        key=lambda group: (group["first"] or 0, group["receiver"] or ""),
    )


def parse_ports(data: Any) -> list[FppPort]:
    """Parse the port monitor, with smart receivers as Port 1A, 1B and so on."""
    ports: list[FppPort] = []

    def add(name: str, item: dict[str, Any]) -> None:
        enabled, fuse = item.get("enabled"), item.get("status")
        port = FppPort(
            name=name,
            enabled=enabled if isinstance(enabled, bool) else None,
            fuse_ok=fuse if isinstance(fuse, bool) else None,
            milliamps=_int(item.get("ma")),
            pixels=_int(item.get("pixelCount")),
        )
        if (port.enabled, port.fuse_ok, port.milliamps) != (None, None, None):
            ports.append(port)

    for item in data if isinstance(data, list) else []:
        item = _dict(item)
        if not (name := _str(item.get("name"))):
            continue
        if item.get("smartReceivers"):
            for letter in "ABCDEF":
                if receiver := _dict(item.get(letter)):
                    add(f"{name}{letter}", receiver)
        else:
            add(name, item)
    return ports


@dataclass(frozen=True, slots=True)
class FppTags:
    """What a media file says about itself."""

    title: str | None = None
    artist: str | None = None
    album: str | None = None


@dataclass(frozen=True, slots=True)
class FppScheduled:
    """Something that the schedule does at a time."""

    command: str
    args: tuple[str, ...]
    start: float
    multisync: bool
    # Which controllers it is sent to, with MultiSync. Empty for all of them.
    hosts: str = ""
    # Which entry of the schedule this is from
    entry: int | None = None

    @property
    def is_show(self) -> bool:
        """Return whether this is a playlist."""
        return self.command == CMD_START


@dataclass(frozen=True, slots=True)
class FppShow:
    """A playlist that the schedule plays."""

    name: str
    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class FppItem:
    """An item of a playlist."""

    label: str
    sequence: str | None = None
    song: str | None = None
    duration: int | None = None
    # Switched off, or meant to play once and done with that
    skipped: bool = False

    @property
    def is_show(self) -> bool:
        """Return whether there is something to see or hear."""
        return bool(self.sequence or self.song)


@dataclass(frozen=True, slots=True)
class FppQueue:
    """The running playlist, in the order it really plays: after shuffling."""

    items: tuple[FppItem, ...]
    position: int
    # Where the part ends that repeats: before the lead-out
    main: range
    shuffles: bool = False
    last_loop: bool = False

    @classmethod
    def from_json(cls, data: dict[str, Any], position: int) -> FppQueue:
        """Parse /api/fppd/playlist/config."""
        parts = [
            [_dict(item) for item in data.get(part) or []]
            for part in ("leadIn", "mainPlaylist", "leadOut")
        ]
        items = tuple(
            FppItem(
                label=_str(item.get("note"))
                or _str(item.get("command"))
                or str(item.get("type") or "").capitalize(),
                sequence=_str(item.get("sequenceName")),
                song=_str(item.get("mediaName")),
                duration=_int(item.get("duration")) or None,
                skipped=not _int(item.get("enabled", 1))
                or bool(_int(item.get("playOnce")) and _int(item.get("playCount"))),
            )
            for part in parts
            for item in part
        )
        start = len(parts[0])
        count = _int(data.get("loopCount")) or 0
        return cls(
            items=items,
            position=position,
            main=range(start, start + len(parts[1])),
            shuffles=_int(data.get("random")) == 2,
            last_loop=bool(count) and (_int(data.get("loop")) or 0) + 1 >= count,
        )

    def upcoming(self, repeat: bool) -> tuple[int, ...]:
        """Return the items that are still to come in this loop."""
        repeats = repeat and not self.last_loop and self.position < self.main.stop
        stop = self.main.stop if repeats else len(self.items)
        return tuple(
            index
            for index in range(self.position + 1, stop)
            if not self.items[index].skipped
        )


@dataclass(frozen=True, slots=True)
class FppStatus:
    """What the player is doing right now."""

    running: bool = False
    state: str | None = STATE_NOT_RUNNING
    testing: bool = False
    mode: str | None = None
    volume: int | None = None
    playlist: str | None = None
    playlist_index: int | None = None
    playlist_count: int | None = None
    repeat: bool = False
    sequence: str | None = None
    song: str | None = None
    elapsed: int | None = None
    remaining: int | None = None
    scheduler_enabled: bool | None = None
    next_playlist: str | None = None
    next_start: datetime | None = None
    warnings: tuple[str, ...] = ()
    # Those that someone chose not to see
    ignored_warnings: tuple[str, ...] = ()
    power_bad: bool | None = None
    mqtt_configured: bool = False
    mqtt_connected: bool = False
    sensors: dict[str, FppSensor] = field(default_factory=dict)
    # Whether a player tells its remotes what to play
    multisync: bool | None = None
    # When the schedule ends what it started
    show_end: datetime | None = None
    # The same before someone extended it
    show_end_planned: datetime | None = None
    # What time it is for FPP, and since when it runs. These always change.
    clock: int | None = field(default=None, compare=False)
    up_since: float | None = field(default=None, compare=False)
    # Whether that is before the next item would start
    ending: bool = False
    # How the schedule ends it: 0 after the item, 1 at once, 2 after the loop
    stop_type: int | None = None
    # The playlist that goes on after this one, which was put in between
    resumes: str | None = None
    queue: FppQueue | None = None

    @property
    def next_item(self) -> FppItem | None:
        """Return what plays next, as far as that is certain."""
        if (
            not (queue := self.queue)
            or self.ending
            or self.state not in (STATE_PLAYING, STATE_PAUSED, STATE_STOPPING_LOOP)
        ):
            return None
        for index in queue.upcoming(self.repeat):
            if queue.items[index].is_show:
                return queue.items[index]
        if (
            self.repeat
            and not queue.last_loop
            and not queue.shuffles
            and self.state != STATE_STOPPING_LOOP
            and queue.position in queue.main
        ):
            for index in queue.main:
                if queue.items[index].is_show and not queue.items[index].skipped:
                    return queue.items[index]
        return None

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> FppStatus:
        """Parse /api/fppd/status."""
        current = _dict(data.get("current_playlist"))
        scheduler = _dict(data.get("scheduler"))
        upcoming = _dict(scheduler.get("nextPlaylist"))
        mqtt = _dict(data.get("MQTT"))
        state = _STATUS_NAMES.get(str(data.get("status_name", "")).lower())
        # "testing" hides what the player does; the number still tells.
        testing = state == STATE_TESTING
        if testing:
            state = _STATUS_CODES.get(_int(data.get("status")) or 0, STATE_IDLE)
        busy = state not in (None, STATE_IDLE)

        # FPP fills nextPlaylist with a sentence when nothing is scheduled, so
        # the timestamp is what tells whether there is a next item.
        enabled = scheduler.get("enabled")
        next_start = None
        if (enabled is None or enabled) and (
            timestamp := _int(upcoming.get("scheduledStartTime"))
        ):
            next_start = datetime.fromtimestamp(timestamp, UTC)

        running_show = _dict(scheduler.get("currentPlaylist"))
        remaining = _int(data.get("seconds_remaining")) if busy else None
        show_end = None
        stop_type = _int(running_show.get("stopType"))
        if busy and (timestamp := _int(running_show.get("actualEndTime"))):
            show_end = datetime.fromtimestamp(timestamp, UTC)
        planned = _int(running_show.get("scheduledEndTime"))
        parents = _names(data.get("breadcrumbs"))

        sensors: dict[str, FppSensor] = {}
        for item in data.get("sensors") or []:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label", "")).strip().rstrip(":").strip()
            value = item.get("value")
            if (
                not label
                or isinstance(value, bool)
                or not isinstance(value, (int, float))
            ):
                continue
            key, number = label, 2
            while key in sensors:
                key, number = f"{label} {number}", number + 1
            sensors[key] = FppSensor(
                label=key,
                value=float(value),
                value_type=str(item.get("valueType", "")),
                unit=str(item.get("postfix", "")).strip(),
            )

        # A remote reports what it follows under "playlist"/"sequence_filename";
        # current_sequence/current_song are filled in both modes.
        return cls(
            running=True,
            state=state,
            testing=testing,
            mode=_str(data.get("mode_name")),
            volume=_int(data.get("volume")),
            playlist=_str(current.get("playlist")),
            playlist_index=_int(current.get("index")) if busy else None,
            playlist_count=_int(current.get("count")) if busy else None,
            repeat=bool(_int(data.get("repeat_mode"))),
            sequence=_str(data.get("current_sequence")),
            song=_str(data.get("current_song")),
            elapsed=_int(data.get("seconds_played")) if busy else None,
            remaining=remaining,
            scheduler_enabled=None if enabled is None else bool(enabled),
            next_playlist=_str(upcoming.get("playlistName")) if next_start else None,
            next_start=next_start,
            warnings=tuple(_names(data.get("warnings"))),
            power_bad=data["powerBad"]
            if isinstance(data.get("powerBad"), bool)
            else None,
            mqtt_configured=bool(mqtt.get("configured")),
            mqtt_connected=bool(mqtt.get("connected")),
            sensors=sensors,
            multisync=data["multisync"]
            if isinstance(data.get("multisync"), bool)
            else None,
            show_end=show_end,
            show_end_planned=datetime.fromtimestamp(planned, UTC)
            if show_end and planned
            else None,
            ending=show_end is not None
            and remaining is not None
            # 2 lets the whole loop finish
            and stop_type != 2
            and datetime.now(UTC) + timedelta(seconds=remaining) >= show_end,
            stop_type=stop_type,
            resumes=parents[-1] if parents else None,
            clock=_int(running_show.get("currentTime")),
            up_since=datetime.now(UTC).timestamp() - uptime
            if (uptime := _int(data.get("uptimeTotalSeconds"))) is not None
            else None,
        )


@dataclass(frozen=True, slots=True)
class FppInfo:
    """Identity and slow-moving facts about the controller."""

    host_name: str
    uuid: str | None = None
    version: str | None = None
    model: str | None = None
    mode: str | None = None
    cpu: float | None = None
    memory: float | None = None
    disk_used: float | None = None
    restart_needed: bool | None = None
    reboot_needed: bool | None = None
    update_available: bool | None = None

    @classmethod
    def from_json(
        cls, info: dict[str, Any], status: dict[str, Any] | None = None
    ) -> FppInfo:
        """Parse /api/system/info, or that block inside /api/system/status."""
        host_name = _str(info.get("HostName"))
        if host_name is None or not ("Version" in info or "uuid" in info):
            raise FppResponseError("The device does not look like a Falcon Player")

        # "Unknown" is FPP's placeholder for a board without a usable serial.
        uuid = _str(info.get("uuid"))
        if uuid is not None and uuid.lower() == "unknown":
            uuid = None

        usage = _dict(info.get("Utilization"))
        disk = _dict(_dict(usage.get("Disk")).get("Media"))
        disk_used = None
        try:
            if (total := float(disk["Total"])) > 0:
                disk_used = 100 * (1 - float(disk["Free"]) / total)
        except (KeyError, TypeError, ValueError):
            pass

        local = _str(info.get("LocalGitVersion"))
        remote = _str(info.get("RemoteGitVersion"))
        update = None
        if local and remote and "unknown" not in (local.lower(), remote.lower()):
            update = local != remote

        def number(value: Any) -> float | None:
            return float(value) if isinstance(value, (int, float)) else None

        def flag(name: str) -> bool | None:
            if status is None or name not in status:
                return None
            return bool(_int(status[name]))

        return cls(
            host_name=host_name,
            uuid=uuid,
            version=_str(info.get("Version")),
            model=_str(info.get("Variant")) or _str(info.get("Platform")),
            mode=_str(info.get("Mode")),
            cpu=number(usage.get("CPU")),
            memory=number(usage.get("Memory")),
            disk_used=disk_used,
            restart_needed=flag("restartFlag"),
            reboot_needed=flag("rebootFlag"),
            update_available=update,
        )


@dataclass(frozen=True, slots=True)
class FppPeer:
    """Another system this controller sees through MultiSync."""

    uuid: str
    host_name: str
    urls: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FppOther:
    """A controller without FPP that this one knows."""

    address: str
    type_id: int
    name: str
    model: str | None = None
    # FPP 10 makes one from the hardware address. Before, there is none.
    uuid: str | None = None
    last_seen: int | None = None
    # Plays its own copy of the show, in step with the player
    follows: bool = False


@dataclass(frozen=True, slots=True)
class FppTarget:
    """Where FPP sends the colors of lights over the network."""

    address: str
    # What the setup calls it. xLights writes the name of the controller there.
    name: str | None = None
    # Whether FPP looks if it is there
    watched: bool = True


@dataclass(frozen=True, slots=True)
class FppTargets:
    """All that FPP sends colors to."""

    targets: tuple[FppTarget, ...] = ()
    # Some of it goes to everyone on the network, so nobody knows who uses it.
    everyone: bool = False

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> FppTargets:
        """Read the setup of the outputs to the network."""
        found: dict[str, FppTarget] = {}
        everyone = False
        for output in map(_dict, data.get("channelOutputs") or []):
            if not _int(output.get("enabled")):
                continue
            for item in map(_dict, output.get("universes") or []):
                if not _int(item.get("active", 1)):
                    continue
                if _int(item.get("type")) in TO_EVERYONE:
                    everyone = True
                    continue
                address = _str(item.get("address"))
                if not address or address.startswith("127."):
                    continue
                old = found.get(address)
                found[address] = FppTarget(
                    address,
                    (old and old.name) or _str(item.get("description")),
                    bool(old and old.watched) or bool(_int(item.get("monitor", 1))),
                )
        return cls(tuple(found.values()), everyone)

    def describe(self) -> dict[str, Any]:
        """Return what is good to know for diagnostics."""
        return {"addresses": len(self.targets), "everyone": self.everyone}


class KnownAddress(Protocol):
    """Where a controller is while its name cannot be looked up."""

    async def async_get_url(self) -> str | None:
        """Return the URL to use instead, or None for the usual one."""

    def async_failed(self) -> None:
        """Learn that a request failed."""


def parse_schedule(answer: Any) -> tuple[list[FppShow], list[FppScheduled]]:
    """Parse /api/fppd/schedule: the playlists, and everything."""
    data = _dict(_dict(answer).get("schedule"))
    shows, scheduled = [], []
    for item in map(_dict, data.get("items") or []):
        start, end = _int(item.get("startTime")), _int(item.get("endTime"))
        if not item.get("command") or not start:
            continue
        args = item.get("args")
        found = FppScheduled(
            command=str(item["command"]),
            args=tuple(map(format_arg, args)) if isinstance(args, list) else (),
            start=start,
            multisync=bool(item.get("multisyncCommand")),
            hosts=_str(item.get("multisyncHosts")) or "",
            entry=_int(item.get("id")),
        )
        scheduled.append(found)
        if found.is_show and found.args and found.args[0] and end:
            shows.append(
                FppShow(
                    found.args[0],
                    datetime.fromtimestamp(start, UTC),
                    datetime.fromtimestamp(end, UTC),
                )
            )
    return shows if data.get("enabled") != 0 else [], scheduled


class FppClient:
    """Talks to one controller."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str,
        username: str | None = None,
        password: str | None = None,
        address: KnownAddress | None = None,
    ) -> None:
        """Initialize."""
        self.url = url.rstrip("/")
        self._session = session
        self._address = address
        self._headers: dict[str, str] = {}
        self._capes: dict[tuple[str, str | None], dict[str, Any]] = {}
        if password:
            login = f"{username or 'admin'}:{password}".encode()
            self._headers["Authorization"] = f"Basic {b64encode(login).decode()}"

    async def _get_url(self) -> str:
        url = await self._address.async_get_url() if self._address else None
        return url or self.url

    def _connection_error(self, err: Exception) -> FppConnectionError:
        if self._address:
            self._address.async_failed()
        cut_off = isinstance(
            err, aiohttp.ServerDisconnectedError | aiohttp.ClientOSError
        ) and not isinstance(err, aiohttp.ClientConnectorError)
        kind = FppCutOffError if cut_off else FppConnectionError
        return kind(str(err) or type(err).__name__)

    async def _request(
        self,
        method: str,
        path: str,
        body: Any = None,
        limits: aiohttp.ClientTimeout = TIMEOUT,
        root: str = "api/",
        login: bool = True,
    ) -> tuple[int, str]:
        base = await self._get_url()
        try:
            async with self._session.request(
                method,
                f"{base}/{root}{path}",
                json=body,
                headers=self._headers if login else None,
                timeout=limits,
            ) as response:
                text = await response.text(errors="replace")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise self._connection_error(err) from err
        if response.status == HTTPStatus.UNAUTHORIZED:
            raise FppAuthError("The web UI password is missing or wrong")
        return response.status, text

    async def _get(self, path: str, root: str = "api/") -> Any:
        status, text = await self._request("GET", path, root=root)
        # Apache answers 502/503 itself when fppd is not behind it.
        if status in (HTTPStatus.BAD_GATEWAY, HTTPStatus.SERVICE_UNAVAILABLE):
            raise FppNotRunningError("fppd is not running")
        if status != HTTPStatus.OK:
            raise FppResponseError(f"HTTP {status} from /{root}{path}")
        try:
            return json.loads(text)
        except ValueError as err:
            raise FppResponseError(f"/{root}{path} did not return JSON") from err

    async def get_info(self) -> FppInfo:
        """Identify the controller. Works while fppd is stopped."""
        return FppInfo.from_json(_dict(await self._get("system/info")))

    async def get_system(self) -> FppInfo:
        """Get identity, utilization and the restart/reboot flags."""
        # Unknown query options are ignored by releases that lack them.
        data = _dict(await self._get("system/status?nonetwork=1&noplugins=1"))
        return FppInfo.from_json(_dict(data.get("advancedView")), data)

    async def get_wifi(self, before: FppWifi | None) -> FppWifi | None:
        """Get the signal, if the controller uses Wi-Fi."""
        try:
            return parse_wifi(await self._get("network/wifi/strength"), before)
        except FppResponseError:
            return None

    async def get_status(self) -> FppStatus:
        """Get the player status."""
        try:
            data = await self._get("fppd/status")
        except FppNotRunningError:
            return FppStatus()
        if not isinstance(data, dict) or "status_name" not in data:
            raise FppResponseError("Unexpected status from FPP")
        return FppStatus.from_json(data)

    async def get_status_of(self, uuid: str | None) -> FppStatus | None:
        """Ask this controller what another one does, or None if it cannot tell.

        They may share a network that Home Assistant cannot reach.
        """
        hosts = [
            host
            for peer in await self.get_peers()
            if peer.uuid == uuid
            for url in peer.urls
            if (host := URL(url).host)
        ]
        if not hosts:
            return None
        query = "&".join(f"ip[]={host}" for host in hosts)
        answers = _dict(await self._get(f"system/status?{query}"))
        for host in hosts:
            data = _dict(answers.get(host))
            match str(data.get("status_name", "")).lower():
                case "" | "unknown" | "unreachable":
                    continue
                case "not running" | "stopped" | "updating":
                    return FppStatus()
                case "password":  # It is there, but does not tell more.
                    return FppStatus(running=True, state=None)
            return FppStatus.from_json(data)
        return None

    async def get_queue(self, status: FppStatus) -> FppQueue | None:
        """Get the running playlist, if it still is what the status says."""
        data = _dict(await self._get("fppd/playlist/config"))
        queue = FppQueue.from_json(data, (status.playlist_index or 0) - 1)
        if not 0 <= queue.position < len(queue.items):
            return None
        item = queue.items[queue.position]
        # Between items, FPP calls its pause a sequence.
        playing = (status.sequence or "").removesuffix(".fseq")
        if (
            item.sequence
            and playing != "Global Pause"
            and item.sequence.removesuffix(".fseq") != playing
        ):
            return None
        return queue

    async def get_shows(self) -> tuple[list[FppShow], list[FppScheduled]]:
        """List what the schedule plays in the next weeks, and all it does."""
        return parse_schedule(await self._get("fppd/schedule"))

    async def get_schedule(self) -> list[FppScheduled]:
        """List what the schedule still does, with the times as they are now."""
        return parse_schedule(await self._get("fppd/schedule"))[1]

    async def get_loaded_schedule(self) -> dict[str, Any]:
        """Return the schedule as FPP has it now, with its entries."""
        return _dict(_dict(await self._get("fppd/schedule")).get("schedule"))

    async def get_schedule_entries(self) -> list[dict[str, Any]]:
        """Return the saved schedule."""
        entries = await self._get("schedule")
        if not isinstance(entries, list) or not all(
            isinstance(entry, dict) for entry in entries
        ):
            raise FppResponseError("The schedule is not a list")
        return entries

    async def save_schedule_entries(self, entries: list[dict[str, Any]]) -> None:
        """Save a schedule. FPP answers with what it saved."""
        status, text = await self._request("POST", "schedule", entries)
        if status != HTTPStatus.OK:
            raise FppResponseError(f"HTTP {status} when saving the schedule")
        try:
            saved = json.loads(text)
        except ValueError:
            saved = None
        if saved != entries:
            raise FppResponseError("The schedule was not saved")

    async def reload_schedule(self) -> None:
        """Make FPP read its schedule again."""
        status, _ = await self._request("POST", "schedule/reload")
        if status != HTTPStatus.OK:
            raise FppResponseError(f"HTTP {status} when loading the schedule")

    async def get_tags(self, song: str) -> FppTags:
        """Read the tags of a media file."""
        data = _dict(await self._get(f"media/{quote(song, safe='')}/meta"))
        tags = {
            str(name).lower(): _str(value)
            for name, value in _dict(_dict(data.get("format")).get("tags")).items()
        }
        return FppTags(tags.get("title"), tags.get("artist"), tags.get("album"))

    async def get_playlists(self) -> list[str]:
        """List playlists."""
        return _names(await self._get("playlists"))

    async def get_log_sizes(self) -> dict[str, int]:
        """List the logs with their sizes, which tell whether there is news."""
        files = _dict(await self._get("files/Logs")).get("files")
        return {
            str(file["name"]): _int(file.get("sizeBytes")) or 0
            for file in map(_dict, files if isinstance(files, list) else [])
            if file.get("name")
        }

    async def get_log(self, name: str, lines: int) -> str:
        """Read the last lines of a log."""
        path = f"file/Logs/{quote(name.lstrip('/'))}?tail={lines}"
        status, text = await self._request("GET", path, limits=LOG_TIMEOUT)
        if status != HTTPStatus.OK:
            raise FppResponseError(f"HTTP {status} from /api/{path}")
        return text

    async def get_plugins(self) -> list[str]:
        """List the installed plugins."""
        return _names(await self._get("plugin"))

    async def get_plugin_about(self, name: str) -> dict[str, Any]:
        """Read what a plugin tells about itself, and what FPP knows of updates."""
        return _dict(await self._get(f"plugin/{quote(name, safe='')}"))

    async def fetch_plugin(self, name: str) -> bool | None:
        """Have FPP look for a newer version of a plugin. It installs nothing.

        Before FPP 10, nothing else does that.
        """
        status, text = await self._request(
            "POST", f"plugin/{quote(name, safe='')}/updates", limits=LOG_TIMEOUT
        )
        try:
            data = _dict(json.loads(text)) if status == HTTPStatus.OK else {}
        except ValueError:
            data = {}
        if data.get("Status") != "OK" or data.get("unchecked"):
            return None
        return bool(_int(data.get("updatesAvailable")))

    async def get_plugin_updates(self) -> dict[str, Any] | None:
        """Read which plugins have a newer version, or None before FPP 10.

        FPP looks for them itself when its answer is a few hours old.
        """
        try:
            data = _dict(await self._get("plugin/updateStatus"))
        except FppResponseError:
            return None
        # FPP 9 takes it for the name of a plugin.
        return data if isinstance(data.get("plugins"), list) else None

    async def get_fpp_updates(self) -> dict[str, Any] | None:
        """Read whether there is a newer FPP, or None before FPP 10."""
        try:
            return _dict(await self._get("system/updateStatus"))
        except FppResponseError:
            return None

    async def get_releases(self) -> list[str] | None:
        """List the releases of FPP that this kind of controller can install."""
        data = _dict(await self._get("git/releases/os"))
        if data.get("status") != "OK":
            return None
        files = data.get("files")
        return [
            tag
            for file in (files if isinstance(files, list) else [])
            if (tag := _str(_dict(file).get("tag")))
        ]

    async def get_release_notes(self, tag: str) -> str | None:
        """Read what is new in a release of FPP."""
        for path in ("git/releases/notes", "system/releaseNotes"):
            try:
                data = _dict(await self._get(f"{path}/{quote(tag, safe='')}"))
            except (FppNotRunningError, FppResponseError):
                continue
            if notes := _str(data.get("body")):
                return notes
        return None

    async def get_plugin_notes(self, name: str) -> dict[str, Any] | None:
        """Read what is new in a plugin, if it tells that.

        None means to try again later: FPP could not reach GitHub.
        """
        try:
            return _dict(await self._get(f"plugin/{quote(name, safe='')}/releaseNotes"))
        except FppNotRunningError:
            return None  # That is only how this error looks: it is a 502.
        except FppResponseError:
            return {}

    async def get_remote_falcon(self) -> dict[str, Any]:
        """Read what the listener of the Remote Falcon plugin reports."""
        return _dict(
            await self._get(
                "plugin.php?plugin=remote-falcon&page=status.php&nopage=1", root=""
            )
        )

    async def test_remote_falcon(self) -> dict[str, Any]:
        """Have the plugin ask Remote Falcon, as with the button on its own page."""
        data = _dict(
            await self._get(
                "plugin.php?plugin=remote-falcon&page=health_check.php&nopage=1",
                root="",
            )
        )
        return {key: data.get(key) for key in ("ok", "error", "latencyMs")}

    async def get_tailscale(self) -> dict[str, Any]:
        """Read whether Tailscale is connected.

        The answer can hold a link with which anyone could connect the controller
        to a network of their own, and the name of the account. Neither is kept.
        """
        data = await self._get(
            "plugin.php?plugin=fpp-tailscale&nopage=1&page=api-handler.php&action=status",
            root="",
        )
        status = _dict(_dict(data).get("status"))
        return {
            key: status.get(key)
            for key in (
                "state",
                "ip",
                "dns_name",
                "start_error",
                "route_conflicts",
                "routes_accepted",
                "userspace",
            )
        }

    async def get_plugin_icon(self, name: str) -> tuple[bytes, str] | None:
        """Get the picture that a plugin brings along, if it has a usable one."""
        base = await self._get_url()
        try:
            async with self._session.get(
                f"{base}/api/plugin/{quote(name, safe='')}/icon",
                headers=self._headers,
                timeout=TIMEOUT,
            ) as response:
                if response.status != HTTPStatus.OK:
                    return None
                data = b""
                async for chunk in response.content.iter_chunked(16384):
                    data += chunk
                    if len(data) > ICON_SIZE:
                        return None
        except (aiohttp.ClientError, TimeoutError) as err:
            raise self._connection_error(err) from err
        for start, kind in ICONS.items():
            if data.startswith(start):
                return data, kind
        return None

    async def get_pulsemesh(self) -> dict[str, Any]:
        """Read the status of the PulseMesh Connector, without its secrets."""
        url = URL(await self._get_url()).with_scheme("http").with_port(PULSEMESH_PORT)
        try:
            async with self._session.get(
                url / "api/status", timeout=TIMEOUT
            ) as response:
                status, text = response.status, await response.text(errors="replace")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise FppConnectionError(str(err) or type(err).__name__) from err
        try:
            data = _dict(json.loads(text)) if status == HTTPStatus.OK else {}
        except ValueError:
            data = {}
        # The error must not hold the answer. Version 1 of the connector puts its
        # token in it, and version 2 the email address of the account.
        if not data:
            raise FppResponseError(f"HTTP {status} without a usable status")

        def pick(value: Any, *keys: str) -> dict[str, Any]:
            return {key: item for key, item in _dict(value).items() if key in keys}

        def pick_all(value: Any, *keys: str) -> list[dict[str, Any]]:
            items = value if isinstance(value, list) else []
            return [pick(item, *keys) for item in items]

        return {
            **pick(data, "connected", "message", "fileStatus", "connectorVersion"),
            # Version 2 has another name for this.
            "checks": pick_all(
                _dict(data.get("player_status") or data.get("playerStatus")).get(
                    "checks"
                ),
                "key",
                "state",
            ),
            "session": pick(
                data.get("session"), "state", "disconnect_reason", "unlinked"
            ),
            "clock": pick(data.get("clock"), "lock_state"),
            "readiness": pick_all(data.get("readiness"), "media_name", "state"),
            "media_problems": pick_all(data.get("media_problems"), "file_name", "path"),
        }

    async def get_playlist_sizes(self) -> dict[str, int]:
        """Count the items of each playlist. FPP 9 may not tell."""
        data = await self._get("playlists/validate")
        return {
            name: count
            for item in (data if isinstance(data, list) else [])
            if (name := _str(_dict(item).get("name")))
            and (count := _int(_dict(item).get("total_items"))) is not None
        }

    async def get_playlist_sequences(self, name: str) -> set[str]:
        """List the sequences of a playlist and of those inside it."""
        items = await self._get_playlist_items(name)
        names = {_str(item.get("sequenceName")) for item in items}
        return {name.removesuffix(".fseq") for name in names if name}

    async def get_playlist_songs(self, name: str) -> set[str]:
        """List the recordings of a playlist and of those inside it."""
        items = await self._get_playlist_items(name)
        names = {_str(item.get("mediaName")) for item in items}
        return {music_file(name) for name in names if name}

    async def _get_playlist_items(self, name: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        seen: set[str] = set()
        wanted = [name]
        while wanted:
            name = wanted.pop()
            if name in seen:
                continue
            seen.add(name)
            data = _dict(await self._get(f"playlist/{quote(name, safe='')}"))
            for part in ("leadIn", "mainPlaylist", "leadOut"):
                for item in map(_dict, data.get(part) or []):
                    if item.get("enabled") == 0:
                        continue
                    found.append(item)
                    if item.get("type") == "playlist" and _str(item.get("name")):
                        wanted.append(item["name"])
        return found

    async def get_sequence_length(self, name: str) -> float | None:
        """Read how many seconds a sequence takes."""
        data = _dict(await self._get(f"sequence/{quote(name, safe='')}/meta"))
        frames, step = _int(data.get("NumFrames")), _int(data.get("StepTime"))
        if not frames or not step or frames < 0 or step < 0:
            return None
        return frames * step / 1000

    async def get_sequences(self) -> list[str]:
        """List sequences, with the extension that Start Playlist needs."""
        return [
            name if name.endswith(".fseq") else f"{name}.fseq"
            for name in _names(await self._get("sequence"))
        ]

    async def get_presets(self) -> list[str]:
        """List command preset names, without those that we made for FPP itself."""
        data = _dict(await self._get("commandPresets"))
        presets = data.get("commands") or []
        names = _names([_dict(item).get("name") for item in presets])
        return list(dict.fromkeys(n for n in names if not is_our_preset(n)))

    async def get_preset_file(self) -> dict[str, Any]:
        """Read all command presets, to write them back with a change."""
        data = await self._get("commandPresets")
        if not isinstance(data, dict) or not isinstance(data.get("commands"), list):
            # Never replace what cannot be read.
            raise FppResponseError("The command presets cannot be read")
        return data

    async def save_preset_file(self, data: dict[str, Any]) -> None:
        """Write all command presets. FPP reads them again by itself."""
        status, text = await self._request(
            "POST", "configfile/commandPresets.json", data
        )
        if status != HTTPStatus.OK:
            raise FppCommandError(text.strip()[:200] or f"HTTP {status}")

    async def get_commands(self) -> list[dict[str, Any]]:
        """List the commands this controller supports."""
        data = await self._get("commands")
        return [
            item
            for item in (data if isinstance(data, list) else [])
            if isinstance(item, dict) and _str(item.get("name"))
        ]

    async def get_choices(self, url: str) -> list[tuple[str, str]]:
        """Read the choices for an argument, as pairs of value and label.

        FPP and its plugins give the address as a path on the controller.
        """
        if "://" in url or url.startswith("//"):
            raise FppResponseError(f"{url} is not on this controller")
        data = await self._get(url.removeprefix("/"), root="")
        if isinstance(data, dict):
            return [(str(value), str(label).strip()) for value, label in data.items()]
        return [(name, name) for name in _names(data)]

    async def get_choice_arguments(self, url: str, choice: str) -> list[dict[str, Any]]:
        """Describe the arguments that come with a choice, such as an effect."""
        if choice not in {value for value, _ in await self.get_choices(url)}:
            raise FppResponseError(f"There is no {choice}")
        path = f"{url.removeprefix('/')}{quote(choice, safe='')}"
        data = _dict(await self._get(path, root=""))
        return [item for item in data.get("args") or [] if isinstance(item, dict)]

    async def get_setting(self, name: str) -> str | None:
        """Read one FPP setting."""
        return _str(_dict(await self._get(f"settings/{name}")).get("value"))

    async def get_peers(self) -> list[FppPeer]:
        """List the other FPP systems seen through MultiSync.

        Each is listed once per address, and that includes addresses on a
        private show network that only the controllers can reach.
        """
        data = _dict(await self._get("fppd/multiSyncSystems"))
        names: dict[str, str] = {}
        urls: dict[str, list[str]] = {}
        local: set[str] = set()
        for item in data.get("systems") or []:
            item = _dict(item)
            uuid, address = _str(item.get("uuid")), _str(item.get("address"))
            if not uuid or not address or _int(item.get("typeId")) not in FPP_TYPE_IDS:
                continue
            if item.get("local"):
                local.add(uuid)
                continue
            names.setdefault(uuid, _str(item.get("hostname")) or address)
            if "%" in address:  # link-local, only means something over there
                continue
            port = _int(item.get("port")) or 80
            url = URL.build(scheme="http", host=address, port=port)
            urls.setdefault(uuid, []).append(str(url.origin()))
        return [
            FppPeer(uuid=uuid, host_name=names[uuid], urls=tuple(found))
            for uuid, found in urls.items()
            if uuid not in local  # it can hear itself on another interface
        ]

    async def get_others(self) -> tuple[list[FppOther], set[str]]:
        """List the controllers of other makers that FPP found.

        And the addresses and names of those with FPP.
        """
        data = _dict(await self._get("fppd/multiSyncSystems"))
        found: dict[str, FppOther] = {}
        with_fpp: set[str] = set()
        for item in map(_dict, data.get("systems") or []):
            address, type_id = _str(item.get("address")), _int(item.get("typeId"))
            if type_id in FPP_TYPE_IDS:
                with_fpp |= {address or "", _str(item.get("hostname")) or ""}
            if not address or not type_id or type_id in FPP_TYPE_IDS:
                continue
            if item.get("local") or "%" in address:
                continue
            model = _str(item.get("type")) or _str(item.get("model"))
            if model and model.lower().startswith("unknown"):
                # Older versions of FPP pass on kinds that they do not know.
                model = NEWER_BOARDS.get(type_id)
            uuid = _str(item.get("uuid"))
            if address in found and not _str(item.get("hostname")):
                # Seen by its web page too, which tells less than its messages.
                continue
            found[address] = FppOther(
                address=address,
                type_id=type_id,
                name=_str(item.get("hostname")) or model or address,
                model=model,
                uuid=None if uuid and uuid.lower() == "unknown" else uuid,
                last_seen=_int(item.get("lastSeen")),
                follows=_str(item.get("fppModeString")) == "remote",
            )
        return list(found.values()), with_fpp - {""}

    async def get_targets(self) -> FppTargets:
        """Return where FPP sends colors over the network."""
        try:
            data = await self._get("channel/output/universeOutputs")
        except FppResponseError:
            return FppTargets()  # Nobody has set up any.
        return FppTargets.from_json(_dict(data))

    async def get_sent_channels(self, ports: bool = True) -> list[tuple[int, int]]:
        """Return the channels that leave this controller, by wire or network."""
        found: list[tuple[int, int]] = []
        for name in ("universeOutputs", "co-other", "co-bbbStrings", "co-pixelStrings"):
            try:
                data = _dict(await self._get(f"channel/output/{name}"))
            except FppResponseError:
                continue  # This one has no such outputs.
            if ports:
                found += [item for port in parse_strings(data) for item in port.ranges]
            found += parse_sent_channels(data)
        return found

    async def get_answers(self, kind: str, addresses: list[str]) -> dict[str, Any]:
        """Have FPP ask controllers of other makers for their status."""
        query = "&".join(f"ip[]={quote(address)}" for address in addresses)
        return _dict(await self._get(f"system/status?type={kind}&{query}"))

    async def ask_through(self, address: str, question: dict[str, Any]) -> str | None:
        """Send a question to a board through FPP, which forwards it.

        FPP does not ask for its password there, and the board has no use for it.
        """
        try:
            status, text = await self._request(
                "POST", f"{address}/api", question, root="proxy/", login=False
            )
        except FppError:
            return None
        return text if status == HTTPStatus.OK else None

    async def pass_on(self, address: str, name: str) -> bool:
        """Have FPP pass on everything to a board, or return that it does already.

        This is what someone does on its page Proxy Settings. Its web server takes
        it over without an interruption, and the show does not notice.
        """
        if not re.fullmatch(r"[A-Za-z0-9.-]+", address):
            raise FppCommandError("This is not an address")
        known = [
            item
            for item in map(_dict, await self._get("proxies") or [])
            if _str(item.get("host"))
        ]
        there = next((item for item in known if item["host"] == address), None)
        if there and not there.get("pending"):
            return False
        # An address that FPP itself gave to the board is in the list, but only
        # counts once the list is saved.
        hosts = [
            {"host": item["host"], "description": _str(item.get("description")) or ""}
            for item in known
            if item is not there
        ]
        status, text = await self._request(
            "POST", "proxies", [*hosts, {"host": address, "description": name[:60]}]
        )
        if status != HTTPStatus.OK:
            raise FppCommandError(text.strip()[:200] or f"HTTP {status}")
        return True

    async def read_through(self, address: str, path: str) -> str | None:
        """Read an address of a board through FPP, like ask_through."""
        try:
            status, text = await self._request(
                "GET", f"{address}/{path}", root="proxy/", login=False
            )
        except FppError:
            return None
        return text if status == HTTPStatus.OK else None

    async def get_test_ports(self) -> tuple[list[FppLights], FppWiring]:
        """List the pixel ports that have strings, and what is plugged in where."""
        ports: list[FppLights] = []
        boards: list[str] = []
        groups: list[dict[str, Any]] = []
        for name in ("co-bbbStrings", "co-pixelStrings"):
            try:
                data = _dict(await self._get(f"channel/output/{name}"))
            except FppResponseError:
                continue  # This board does not have that kind of output.
            ports.extend(parse_strings(data))
            for output in map(_dict, data.get("channelOutputs") or []):
                if not output.get("enabled") or not output.get("outputs"):
                    continue
                board = _str(output.get("subType")) or ""
                cape = await self._get_cape(board, _str(output.get("pinoutVersion")))
                if found := parse_wiring(output, cape):
                    groups.extend(found)
                    if board:
                        boards.append(board)
        return ports, FppWiring(", ".join(dict.fromkeys(boards)) or None, groups)

    async def _get_cape(self, board: str, version: str | None) -> dict[str, Any]:
        """Return FPP's description of a board. It never changes, so ask once."""
        key = (board, version)
        if key not in self._capes:
            cape: dict[str, Any] = {}
            try:
                known = [str(name) for name in await self._get("cape/strings") or []]
                # The same choice as on FPP's own page
                suffixes = ("-v3", "-v2", "")[
                    {"3.x": 0, "2.x": 1}.get(version or "", 2) :
                ]
                names = [f"{board}{suffix}" for suffix in suffixes]
                if not board:
                    names = known[:1]
                for name in names:
                    if name in known:
                        path = f"cape/strings/{quote(name, safe='')}"
                        cape = _dict(await self._get(path))
                        break
            except (FppResponseError, TypeError):
                pass  # Then only smart receivers can be recognized.
            self._capes[key] = cape
        return self._capes[key]

    async def get_models(self) -> tuple[list[FppLights], dict[str, FppModelState]]:
        """List the models with their channels, and what overlays do on them."""
        models: list[FppLights] = []
        states: dict[str, FppModelState] = {}
        data = await self._get("overlays/models")
        for item in data if isinstance(data, list) else []:
            item = _dict(item)
            name = _str(item.get("Name"))
            start = _int(item.get("StartChannel"))
            count = _int(item.get("ChannelCount"))
            if not name:
                continue
            states[name] = FppModelState(
                active=bool(_int(item.get("isActive"))),
                effect=_str(item.get("effectName")),
            )
            if start and count:
                models.append(
                    FppLights(
                        name=name,
                        ranges=((start, start + count - 1),),
                        channels_per_node=_int(item.get("ChannelCountPerNode")) or 3,
                    )
                )
        return models, states

    async def get_model_groups(self) -> list[FppGroup]:
        """List the groups of models that xLights uploaded, since FPP 10.6.

        Older versions do not know the question and list the models instead.
        """
        data = await self._get("models?groups=true")
        return [
            FppGroup(name, _str(item.get("DisplayName")) or name, count)
            for item in map(_dict, data if isinstance(data, list) else [])
            if (name := _str(item.get("Name")))
            and (count := _int(item.get("MemberCount"))) is not None
        ]

    async def get_group_lights(self, group: FppGroup) -> FppLights:
        """Return the channels of a group of models."""
        data = _dict(await self._get(f"models/{quote(group.name, safe='')}/channels"))
        ranges = tuple(
            (first, last)
            for item in data.get("Ranges") or []
            if isinstance(item, list) and len(item) == 2
            if (first := _int(item[0])) and (last := _int(item[1])) and last >= first
        )
        return FppLights(
            name=group.label,
            ranges=ranges,
            channels_per_node=4 if data.get("RGBW") is True else 3,
            pixels=_int(data.get("PixelCount")) or 0,
        )

    async def get_model(self, name: str) -> FppModel | None:
        """Read one model, and whether something is drawn on it."""
        data = _dict(await self._get(f"overlays/model/{quote(name, safe='')}"))
        return FppModel.from_json(data) if data.get("Name") else None

    async def get_drawn(self, name: str, column: int) -> list[int]:
        """Read the three colors in one column of a model with a single row."""
        path = f"overlays/model/{quote(name, safe='')}/data"
        data = _dict(await self._get(path)).get("data")
        data = data if isinstance(data, list) else []
        return data[column * 3 : column * 3 + 3]

    async def change_model(self, name: str, what: str, body: dict[str, Any]) -> None:
        """Draw on a model, or show and hide that."""
        path = f"overlays/model/{quote(name, safe='')}/{what}"
        status, text = await self._request("PUT", path, body)
        if status in (HTTPStatus.BAD_GATEWAY, HTTPStatus.SERVICE_UNAVAILABLE):
            raise FppNotRunningError("fppd is not running")
        if status != HTTPStatus.OK:
            raise FppCommandError(text.strip()[:200] or f"HTTP {status}")

    async def set_dark(self, ranges: list[tuple[int, int]], dark: bool) -> None:
        """Keep channels at 0, whatever the show does, or let them go again.

        Before FPP 10.4, letting go of channels that FPP does not hold turns them
        full on. FPP forgets what it holds when it restarts, so first make sure.
        """
        # Long addresses are refused, and this is far below the limit.
        for index in range(0, len(ranges), 50):
            part = ",".join(f"{a}-{b}" for a, b in ranges[index : index + 50])
            for value in ("0",) if dark else ("0", "delete"):
                path = f"overlays/range/{part}/{value}"
                status, _ = await self._request("PUT", path)
                if status in (HTTPStatus.BAD_GATEWAY, HTTPStatus.SERVICE_UNAVAILABLE):
                    raise FppNotRunningError("fppd is not running")
                if status != HTTPStatus.OK:
                    raise FppCommandError(f"HTTP {status}")

    async def get_ports(self) -> tuple[list[FppPort], frozenset[str]]:
        """List what the ports measure, and which ones hear from receivers.

        Both are empty on boards that cannot.
        """
        try:
            data = await self._get("fppd/ports")
        except FppResponseError:
            return [], frozenset()
        return parse_ports(data), frozenset(
            str(item.get("name")).removeprefix("Port ")
            for item in map(_dict, data if isinstance(data, list) else [])
            if item.get("smartReceivers")
        )

    async def get_brightness(self) -> int | None:
        """Read the level of the fpp-brightness plugin."""
        try:
            return _int(await self._get("plugin-apis/Brightness"))
        except FppResponseError:
            return None

    async def get_effects(self) -> list[str]:
        """List the effects for models."""
        return _names(await self._get("overlays/effects"))

    async def get_effect_arguments(self, effect: str) -> list[dict[str, Any]]:
        """Describe the arguments of one effect."""
        data = _dict(await self._get(f"overlays/effects/{quote(effect, safe='')}"))
        return [_dict(item) for item in data.get("args") or []]

    async def get_announcement_settings(self) -> dict[str, Any]:
        """Read the settings of the plugin Announcement Assistant."""
        return _dict(await self._get("configfile/announcementassistant.json"))

    async def get_media(self) -> list[str]:
        """List the recordings and videos, without those in folders."""
        return _names(await self._get("media"))

    async def get_song_files(self) -> dict[str, tuple[int, str]]:
        """List the files with music, with their sizes and when they changed.

        Before FPP 10, that can take a while the first time: FPP measures how long
        each one is, as for its own file manager.
        """
        status, text = await self._request("GET", "files/Music", limits=LOG_TIMEOUT)
        if status != HTTPStatus.OK:
            raise FppResponseError(f"HTTP {status} from /api/files/Music")
        try:
            files = _dict(json.loads(text)).get("files")
        except ValueError as err:
            raise FppResponseError("/api/files/Music did not return JSON") from err
        return {
            name: (_int(file.get("sizeBytes")) or 0, str(file.get("mtime") or ""))
            for file in map(_dict, files if isinstance(files, list) else [])
            if (name := _str(file.get("name")))
        }

    async def read_song(self, name: str, start: int, length: int) -> bytes:
        """Read a part of a file with music, and not the rest.

        Older versions always send from the beginning. Then leave out what is
        before, and hang up when there is enough.
        """
        base = await self._get_url()
        try:
            async with self._session.get(
                f"{base}/api/file/Music/{quote(name, safe='')}?play=1",
                headers={
                    **(self._headers or {}),
                    "Range": f"bytes={start}-{start + length - 1}",
                },
                timeout=LOG_TIMEOUT,
            ) as response:
                if response.status not in (HTTPStatus.OK, HTTPStatus.PARTIAL_CONTENT):
                    raise FppResponseError(f"HTTP {response.status} for a song")
                skip = start if response.status == HTTPStatus.OK else 0
                data = bytearray()
                async for chunk in response.content.iter_chunked(16384):
                    data += chunk[skip:]
                    skip = max(skip - len(chunk), 0)
                    if len(data) >= length:
                        response.close()
                        break
        except (aiohttp.ClientError, TimeoutError) as err:
            raise self._connection_error(err) from err
        return bytes(data[:length])

    async def get_media_length(self, name: str) -> float | None:
        """Read how many seconds a recording takes, or None if it is gone."""
        path = f"media/{quote(name, safe='')}/duration"
        try:
            data = _dict(_dict(await self._get(path)).get(name))
        except FppResponseError:
            return None
        length = data.get("duration")
        return (
            float(length) if isinstance(length, (int, float)) and length > 0 else None
        )

    async def get_overlaid_media(self) -> dict[str, int]:
        """Return the recordings that play besides the show, with their places.

        FPP 10 can play several at once. The first place is for the show.
        """
        slots = await self._get("command/Media%20Slot%20Status")
        if not isinstance(slots, list):
            raise FppResponseError("Unexpected answer about what plays")
        return {
            music_file(name): number
            for slot in map(_dict, slots)
            if (number := _int(slot.get("slot")) or 0) > 1
            and slot.get("status") == "playing"
            and (name := _str(slot.get("mediaFilename")))
        }

    async def run_command(self, command: str, *args: Any) -> str:
        """Run an FPP command and return its text result."""
        return await self._run(
            {"command": command, "args": [format_arg(arg) for arg in args]}
        )

    async def stop_now(self) -> str:
        """Stop everything that plays.

        FPP 9 only ends what was put in between, such as the song of a visitor, and
        goes on with the show. So tell it again until nothing is left.
        """
        result = ""
        for attempt in range(MOST_INSERTED):
            try:
                status = await self.get_status()
            except FppError:
                status = FppStatus()
            if attempt and status.state in (STATE_IDLE, STATE_NOT_RUNNING):
                break
            result = await self.run_command(CMD_STOP)
            if not status.resumes:
                break
        return result

    async def _run(self, body: dict[str, Any]) -> str:
        status, text = await self._request("POST", "command", body)
        if status in (HTTPStatus.BAD_GATEWAY, HTTPStatus.SERVICE_UNAVAILABLE):
            raise FppNotRunningError("fppd is not running")
        if status != HTTPStatus.OK:
            raise FppCommandError(text.strip()[:200] or f"HTTP {status}")
        return text

    async def run_scheduled(self, item: FppScheduled) -> str:
        """Do what the schedule does, also on other controllers."""
        if not item.multisync:
            return await self.run_command(item.command, *item.args)
        return await self._run(
            {
                "command": item.command,
                "args": list(item.args),
                "multisyncCommand": True,
                "multisyncHosts": item.hosts,
            }
        )

    async def system_action(self, path: str) -> None:
        """Call system/fppd/restart, system/reboot or system/shutdown."""
        try:
            await self._system_action(path)
        except FppCutOffError:
            # It may go down before it answers. But an old connection that it had
            # closed looks the same, so ask again. No answer now means it is gone.
            with suppress(FppConnectionError):
                await self._system_action(path)

    async def _system_action(self, path: str) -> None:
        # Current FPP wants POST and is retiring GET; 9.x only routes GET.
        status, _ = await self._request("POST", path, limits=SYSTEM_TIMEOUT)
        if status in (HTTPStatus.NOT_FOUND, HTTPStatus.METHOD_NOT_ALLOWED):
            status, _ = await self._request("GET", path, limits=SYSTEM_TIMEOUT)
        if status != HTTPStatus.OK:
            raise FppCommandError(f"HTTP {status}")
