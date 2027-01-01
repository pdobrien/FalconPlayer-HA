"""Picks what matters for a show out of FPP's logs, in plain words.

The logs also hold what is nobody's business, such as links to sign in to
Tailscale, email addresses, and tokens. So only known lines and errors are used,
and everything goes through clean(). This module has no Home Assistant imports.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
import re

FPP = "fpp"
REMOTE_FALCON = "remote_falcon"
PULSEMESH = "pulsemesh"
TAILSCALE = "tailscale"

MAX_LENGTH = 220

# What to say: the source, whether it is a problem, and the text
type Found = tuple[str, bool, str] | None


@dataclass(frozen=True, slots=True)
class LogEvent:
    """Something that happened, according to a log."""

    at: float
    source: str
    problem: bool
    text: str


def _pattern(text: str) -> re.Pattern[str]:
    return re.compile(text, re.IGNORECASE)


# Names of fields whose values identify something or someone
_FIELDS = _pattern(
    r"\s*\b(session|token|secret|password|passwd|key|auth\w*|hash|\w+_id|c|n)"
    r"[=:]\s?(\"[^\"]*\"|<[^>]*>|[^\s,;)&]+)"
)
_ADDRESSES = (
    re.compile(r"(\w+://[^\s/?#\"')]+)[^\s\"')]*"),  # only the host of a URL
    re.compile(r"\S+@[\w-]+(\.[\w-]+)+"),
    re.compile(r"\S+\.ts\.net\b\S*"),
    re.compile(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b", re.IGNORECASE),
    re.compile(
        r"\[?(?<![\w.])(?:[0-9a-f]{0,4}:){3,}[0-9a-f.]*\]?(:\d+)?", re.IGNORECASE
    ),
    re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b(:\d+)?"),
    # Long words with digits are keys, not language.
    re.compile(r"(?<![\w/])(?=[\w.+/=-]*\d)[\w.+/=-]{24,}"),
)


def clean(text: str) -> str:
    """Take out what identifies a person, a device or an account."""
    text = _FIELDS.sub("", text)
    for index, pattern in enumerate(_ADDRESSES):
        text = pattern.sub(r"\1" if index == 0 else "…", text)
    text = re.sub(r"\s+", " ", text).strip(" :,;-")
    return f"{text[: MAX_LENGTH - 1]}…" if len(text) > MAX_LENGTH else text


# fppd, which does not say how bad something is

_FPPD = re.compile(
    r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)(?:\.\d+)? (\w+)\(\d+\) \[(\w+)\] (.*)"
)
_PLACE = re.compile(r"^\S+\.(?:cpp|c|h|cc):\d+: ")
_COMMAND = re.compile(r"unning command \"(.*)\((.*)\)\"$")
_WRONG = _pattern(
    r"fail|error|unable to|could ?n.t|could not|cannot|crash|timed out|unreachable"
    r"|frames behind|not found|under-?voltage|too (hot|slow|many)"
)
# Part of every start or stop, details of a crash, or not about the show
_NOISE = _pattern(
    r"FPPMon|gdb|^\s*(tid|#)\b|statistics|No preset found|index cache|Shutdown complete"
    r"|watchdog: warn"
)


def _fppd(line: str) -> tuple[str, Found] | None:
    if not (match := _FPPD.match(line)):
        return None
    at, program, _, text = match.groups()
    if program not in ("fppd", "fppd_stop"):
        return at, None
    text = _PLACE.sub("", text)
    if match := re.match(r"FPP (\d\S*)$", text):
        return at, (FPP, False, f"FPP {match[1]} started")
    if text.startswith("Main Loop complete"):
        return at, (FPP, False, "FPP stopped")
    if text.startswith("Crash handler called"):
        return at, (FPP, True, "FPP crashed")
    if text.startswith("Mosquitto Connected"):
        return at, (FPP, False, "Connected to MQTT")
    if text.startswith("Mosquitto Disconnected"):
        return at, (FPP, True, "Lost the connection to MQTT")
    if match := _COMMAND.search(text):
        name, arguments = match.groups()
        # Remote Falcon's own log tells about its requests.
        if name.startswith("Insert Playlist"):
            return at, None
        # Questions, and what Announcement Assistant does around each announcement
        if name in ("Media Slot Status", "Set Slot Volume"):
            return at, None
        # On or off says nothing without the name of the field.
        values = [v for v in arguments.split(",") if v not in ("", "true", "false")]
        details = "" if name.startswith("Test ") else clean(", ".join(values))
        return at, (FPP, False, f"Command: {name}{f' ({details})' if details else ''}")
    if "frames behind the media" in text:
        return at, (FPP, True, "The lights were behind the music and skipped ahead")
    if _WRONG.search(text) and not _NOISE.search(text):
        return at, (FPP, True, clean(text))
    return at, None


# The Remote Falcon plugin

_FALCON = re.compile(r"\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?: [AP]M)?): (.*)")
_FALCON_LINES: tuple[tuple[re.Pattern[str], bool, str], ...] = tuple(
    (re.compile(pattern), problem, text)
    for pattern, problem, text in (
        (r"Starting Remote Falcon Plugin v?(\S+)", False, r"Listener \1 started"),
        (r"Restarting Remote Falcon", False, "Listener started again"),
        (r"Queuing requested sequence (.*) at index", False, r"Request plays next: \1"),
        (r"Playing requested sequence (.*) at index", False, r"Request plays now: \1"),
        (r"Queuing winning sequence (.*) at index", False, r"Vote plays next: \1"),
        (r"Playing winning sequence (.*) at index", False, r"Vote plays now: \1"),
        (r"Viewer control mode changed: \S+ -> (\S+)", False, r"Now in \1 mode"),
        (r"Remote Falcon is responding again (.*)", False, r"Answers again \1"),
        (r"FPPD is responding again.*", False, "FPP answers the plugin again"),
        (r"FPPD is not running.*", True, "FPP does not answer the plugin"),
        (r"Auto Sync: synced (.*)", False, r"Synced \1"),
        (r"No Show Token set.*", True, "The plugin has no show token"),
        (
            r"(?:WARNING|ERROR) - (?:Remote Falcon call|Failed to (?:update|fetch)|Unable to (?:fetch|re-)).*",
            True,
            "Remote Falcon does not answer",
        ),
    )
)


def _remote_falcon(line: str) -> tuple[str, Found] | None:
    if not (match := _FALCON.match(line)):
        return None
    at, text = match.groups()
    for pattern, problem, says in _FALCON_LINES:
        if match := pattern.match(text):
            # Names of songs and the like, so nothing to clean
            return at, (REMOTE_FALCON, problem, match.expand(says)[:MAX_LENGTH])
    if text.startswith(("WARNING - ", "ERROR - ")):
        return at, (REMOTE_FALCON, True, clean(text.partition(" - ")[2]))
    return at, None


# The PulseMesh Connector

_MESH = re.compile(
    r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)\s+(\w+) ([\w:]+): (.*)"
)
_MESH_OLD = re.compile(r"(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) (\w+) (.*)")
_MESH_LINES: tuple[tuple[re.Pattern[str], bool, str], ...] = tuple(
    (re.compile(pattern), problem, text)
    for pattern, problem, text in (
        (r"pulsemesh-connector starting", False, "Connector started"),
        (r"authority session connected", False, "Connected to PulseMesh"),
        (r"authority session ended", True, "Lost the connection to PulseMesh"),
        (r"authority rejected", True, "PulseMesh does not accept this connector"),
        (r"connect failed; backing off", True, "Cannot connect to PulseMesh"),
        (r"All endpoints failed|Failed to dial WebSocket time", True, "Cannot reach the time servers of PulseMesh"),
        (r"WebSocket (read error|ping failed)|Still unable to connect", True, "Lost the connection to PulseMesh"),
        (r"clock gate shut", True, "The clock is not in sync, so phones wait"),
        (r"clock gate open", False, "The clock is in sync"),
        (r"timeline start held", True, "A song started without phones, until the clock is in sync"),
        (r"Connected to WebSocket time sync", False, "Connected to the time server"),
    )
)  # fmt: skip
# It tries several ways at once, and one that fails is normal.
_MESH_NOISE = _pattern(r"WebTransport failed|Re-race trigger|sendmsg|Failed to query")


def _pulsemesh(line: str) -> tuple[str, Found] | None:
    if match := _MESH.match(line):
        at, level, _, text = match.groups()
    elif match := _MESH_OLD.match(line):
        at, level, text = match.groups()
    else:
        return None
    for pattern, problem, says in _MESH_LINES:
        if pattern.match(text):
            return at, (PULSEMESH, problem, says)
    if level in ("WARN", "ERROR") and not _MESH_NOISE.search(text):
        return at, (PULSEMESH, True, clean(text))
    return at, None


# Tailscale's plugin, and the system's log for Tailscale itself and the network

_TAILSCALE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) - (.*)")


def _tailscale(line: str) -> tuple[str, Found] | None:
    if not (match := _TAILSCALE.match(line)):
        return None
    at, text = match.groups()
    if match := re.match(r"Tailscale installed: (\S+)", text):
        return at, (TAILSCALE, False, f"Tailscale {match[1]} installed")
    if text.startswith("Stopping tailscaled"):
        return at, (TAILSCALE, False, "Tailscale stopped")
    if re.match(r"error|failed|could not|cannot", text, re.IGNORECASE):
        return at, (TAILSCALE, True, clean(text))
    return at, None


_SYSTEM = re.compile(
    r"(\d{4}-\d\d-\d\dT\S+|[A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d) \S+ ([\w-]+)\[\d+\]: (.*)"
)
_TAILSCALE_STATES = {
    "Running": (False, "Connected to Tailscale"),
    "NeedsLogin": (True, "Someone has to sign in to Tailscale"),
    "NeedsMachineAuth": (True, "The controller waits for approval in Tailscale"),
    "Stopped": (False, "Disconnected from Tailscale"),
}


def _system(line: str) -> tuple[str, Found] | None:
    if not (match := _SYSTEM.match(line)):
        return None
    at, program, text = match.groups()
    if program == "wpa_supplicant":
        if "CTRL-EVENT-DISCONNECTED" in text:
            return at, (FPP, True, "Lost the Wi-Fi")
        if "CTRL-EVENT-CONNECTED" in text:
            return at, (FPP, False, "Connected to the Wi-Fi")
    if program == "tailscaled":
        if match := re.search(r"Switching ipn state \w+ -> (\w+)", text):
            if known := _TAILSCALE_STATES.get(match[1]):
                return at, (TAILSCALE, *known)
        elif (
            match := re.match(r"health\(warnable=([\w-]+)\): error: (.*)", text)
        ) and match[1] not in _USUAL_HEALTH:
            return at, (TAILSCALE, True, _HEALTH.get(match[1]) or clean(match[2]))
        elif (match := re.match(r"health\(warnable=([\w-]+)\): ok", text)) and match[
            1
        ] in _HEALTH:
            return at, (TAILSCALE, False, f"No longer: {_HEALTH[match[1]]}")
    return at, None


# Part of every start
_USUAL_HEALTH = frozenset({"warming-up", "wantrunning-false", "login-state"})
_HEALTH = {
    "no-derp-connection": "Cannot connect to Tailscale's relay servers",
    "mapresponse-timeout": "Tailscale's coordination server does not answer",
    "network-status": "Tailscale has no network",
}

# File name -> its reader, and how much to read the first time
FILES: dict[str, tuple[Callable[[str], tuple[str, Found] | None], int]] = {
    "fppd.log": (_fppd, 500),
    "plugin-remote-falcon.log": (_remote_falcon, 500),
    "pulsemesh-connector.log": (_pulsemesh, 1500),
    "plugin-fpp-tailscale.log": (_tailscale, 100),
    "/var/log/syslog": (_system, 1500),
}

_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %I:%M:%S %p",
    "%Y/%m/%d %H:%M:%S",
)


def _when(text: str, zone: tzinfo, now: datetime) -> float | None:
    """Read a time. Most logs leave out the time zone, and some the year."""
    if "T" in text:
        try:
            found = datetime.fromisoformat(text)
        except ValueError:
            return None
        return (found if found.tzinfo else found.replace(tzinfo=zone)).timestamp()
    for form in _FORMATS:
        try:
            return datetime.strptime(text, form).replace(tzinfo=zone).timestamp()
        except ValueError:
            continue
    try:
        found = datetime.strptime(f"{now.year} {text}", "%Y %b %d %H:%M:%S")
    except ValueError:
        return None
    at = found.replace(tzinfo=zone).timestamp()
    if at > now.timestamp() + 86400:  # from before New Year
        at = found.replace(year=now.year - 1, tzinfo=zone).timestamp()
    return at


def parse_log(
    name: str, lines: Iterable[str], zone: tzinfo, now: datetime | None = None
) -> list[LogEvent]:
    """Return what the lines of a log tell."""
    read = FILES[name][0]
    now = now or datetime.now(UTC)
    events = []
    for line in lines:
        if not (found := read(line)) or not found[1] or not found[1][2]:
            continue
        if (at := _when(found[0], zone, now)) is not None:
            events.append(LogEvent(at, *found[1]))
    return events
