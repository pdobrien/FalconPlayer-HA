"""A small HTTP server that answers like FPP does.

Response shapes follow FPP's own source (httpAPI.cpp, Playlist.cpp,
Scheduler.cpp, Sensors.cpp, Commands.cpp and www/api), including its habits:
numbers as strings, null for empty lists, 503 from Apache while fppd is down,
and an OK for starting a playlist that does not exist.
"""

from __future__ import annotations

import base64
import time
from typing import Any

from aiohttp import web

from .fake_boards import Board, ask_board


def song(name: str, **more: Any) -> dict[str, Any]:
    """An item of a playlist with a sequence and its music."""
    return {
        "type": "both",
        "enabled": 1,
        "sequenceName": f"{name}.fseq",
        "mediaName": f"{name}.mp3",
        "duration": 180.2,
        **more,
    }


def _arg(name: str, kind: str = "string", **more: Any) -> dict[str, Any]:
    return {"name": name, "description": name, "type": kind, "optional": False, **more}


COMMANDS: dict[str, list[dict[str, Any]]] = {
    "Start Playlist": [
        _arg("name"),
        _arg("repeat", "bool", optional=True, default="false"),
        _arg("ifNotRunning", "bool", optional=True, default="false"),
        _arg("scheduleProtected", "bool", optional=True, default="false"),
    ],
    "Start Playlist At Item": [_arg("name"), _arg("item", "int", min=1, max=100)],
    "Insert Playlist After Current": [_arg("name")],
    "Insert Playlist Immediate": [_arg("name")],
    "Stop Now": [],
    "Stop Gracefully": [_arg("loop", "bool", optional=True, default="false")],
    "Pause Playlist": [],
    "Resume Playlist": [],
    "Next Playlist Item": [],
    "Prev Playlist Item": [],
    "Volume Set": [_arg("volume", "int", default="70", min=0, max=100)],
    "Trigger Command Preset": [_arg("name", "datalist")],
    "Start Next Scheduled Item": [],
    "Extend Schedule": [
        _arg("Seconds", "int", default="300"),
        _arg("Limit", "int", default="0"),
    ],
    "Remote Falcon - Turn Viewer Control On": [],
    "Remote Falcon - Turn Viewer Control Off": [],
    "All Lights Off": [],
    "AES67 Apply": [],
    "Restart Playlist Item": [],
    "Switch To Remote Mode": [],
    "Remote Falcon - Stop Listener": [],
    "Brightness": [_arg("brightness", "int", default="100", min=0, max=200)],
    "Brightness Fade": [
        _arg("brightness", "int", default="100"),
        _arg("duration", "int", default="60"),
    ],
    "GPIO": [_arg("pin"), _arg("on", contents=["On", "Off", "Opposite"])],
    "Set Port Status": [
        _arg("Port", contentListUrl="api/fppd/ports/list"),
        _arg("on", "bool"),
    ],
    "Test Start": [
        _arg("UpdateInterval", "int", default="1000", min=100, max=10000),
        _arg("TestPattern", "subcommand", contentListUrl="api/fppd/testing/tests/"),
    ],
    "Test Stop": [],
    "Check Pixel Count": [_arg("Ports"), _arg("Sensitivity", "int"), _arg("Action")],
    "Overlay Model Fill": [_arg("Model", "multistring"), _arg("State"), _arg("Color")],
    "Overlay Model Clear": [_arg("Model", "multistring")],
    "Overlay Model State": [_arg("Model", "multistring"), _arg("State")],
    "Overlay Model Effect": [
        _arg("Models", "multistring", contentListUrl="api/models?simple=true"),
        _arg(
            "AutoEnable",
            description="Auto Enable/Disable",
            contents=["False", "Enabled"],
            default="Enabled",
        ),
        _arg("Effect", "subcommand", contentListUrl="api/overlays/effects/"),
    ],
    "Set Variable": [
        _arg("name"),
        _arg(
            "type",
            contents=["Value", "Random"],
            default="Value",
            children={"Value": ["value"], "Random": ["min", "max"]},
        ),
        _arg("value"),
        _arg("min", default="0"),
        _arg("max", default="100"),
    ],
    "Volume Adjust": [
        _arg("volume", "int", default="0", min=-100, max=100),
        _arg(
            "target",
            optional=True,
            allowBlanks=True,
            contentListUrl="api/pipewire/audio/targets",
        ),
    ],
    "Remote Falcon - Set Active Viewer Page": [
        _arg("pageName", contentListUrl="plugin.php?plugin=remote-falcon&nopage=1")
    ],
    "Run Script": [_arg("script", contentListUrl="api/scripts"), _arg("args")],
    "If": [_arg("conditions", "conditionlist"), _arg("thenCommands", "commandlist")],
    "Elsewhere": [_arg("page", contentListUrl="http://example.com/list")],
}


def _string(name: str, start: int, pixels: int, **more: Any) -> dict[str, Any]:
    return {
        "description": name,
        "startChannel": start,
        "pixelCount": pixels,
        "groupCount": 0,
        "colorOrder": "RGB",
        "nullNodes": 0,
        "brightness": 25,
        **more,
    }


# As on a real K32A-B, with a differential receiver on port 45
STRINGS = {
    "channelOutputs": [
        {
            "type": "BBB48String",
            "enabled": 1,
            "outputs": [
                {"portNumber": 0, "virtualStrings": [_string("", 0, 0)]},
                {
                    "portNumber": 1,
                    "virtualStrings": [
                        _string("Window", 0, 10),
                        _string("Wreath", 30, 20),
                    ],
                },
                {
                    "portNumber": 2,
                    "virtualStrings": [_string("Flood", 90, 5, colorOrder="RGBW")],
                },
                {
                    "portNumber": 3,
                    "virtualStrings": [_string("Icicles", 110, 9, groupCount=3)],
                },
                {
                    "portNumber": 44,
                    "virtualStrings": [_string("Tree 1", 119, 10)],
                    "virtualStringsB": [_string("Tree 5", 149, 10)],
                },
            ],
        },
        {
            "type": "BBBSerial",
            "enabled": 0,
            "outputs": [{"portNumber": 9, "virtualStrings": [_string("Off", 0, 1)]}],
        },
    ],
    "status": "OK",
}
LAST_CHANNEL = 179


class FakeFpp:
    """State and routes of one controller."""

    def __init__(self, name: str = "FPP", uuid: str = "M1-1000") -> None:
        self.name = name
        self.uuid = uuid
        self.version = "9.5.3"
        self.mode = "player"
        self.running = True
        self.password: str | None = None
        self.legacy_get_only = True
        self.playlists = ["Christmas Show", "Halloween"]
        self.sequences = ["Carol of the Bells", "Wizards"]
        self.frames = {"Carol of the Bells": 6644}
        self.strings: dict[str, Any] = STRINGS
        self.capes: dict[str, dict[str, Any]] = {}
        self.presets: list[str] | None = ["Garage On", "Lights: 50%"]
        self.extra_commands: list[str] = []
        self.peers: list[dict[str, Any]] = []
        self.settings: dict[str, str] = {}
        self.state = "idle"
        self.status_code = 0
        self.playlist = ""
        self.sequence = ""
        self.song = ""
        self.elapsed = 0
        self.length = 180
        self.volume = 70
        self.repeat = 0
        self.scheduled = 1798329600
        self.warnings: list[str] = []
        self.calls: list[tuple[str, list[str]]] = []
        self.requests: list[tuple[str, str]] = []
        self.ports: list[dict[str, Any]] = []
        self.brightness: int | None = None
        self.restart_flag = 1
        self.models = [("Window", 1, 30), ("Tree, Big", 120, 30), ("Matrix", 150, 30)]
        self.overlays: dict[str, dict[str, Any]] = {}
        # Channels that are kept at a value
        self.ranges: dict[str, int] = {}
        self.test: list[str] | None = None
        self.remote_git = "abc"
        self.multisync = True
        self.index = 2
        # Song -> tags; the order of the running playlist, and more about it
        self.tags: dict[str, dict[str, str]] = {}
        self.items: list[dict[str, Any]] = []
        self.lead_out: list[dict[str, Any]] = []
        self.playlist_config: dict[str, Any] = {}
        self.show_end: int | None = None
        self.show_planned: int | None = None
        # Commands of the schedule with their times, and how FPP has them now
        self.entries: list[tuple[str, int]] = []
        self.loaded: list[tuple[str, int]] | None = None
        self.saves = 0
        # The saved schedule, and what fppd makes of its entries
        self.file: list[dict[str, Any]] = []
        self.file_entries: list[dict[str, Any]] = []
        self.entry_args: dict[str, list[Any]] = {}
        self.entry_hosts: dict[str, str] = {}
        self.entry_ids: dict[str, int] = {}
        self.delta = self.threshold = 0
        self.stuck = False  # does not move entries
        self.stop_type = 0
        self.parents: list[str] = []
        self.shows: list[tuple[str, int, int]] = []
        self.plugins: list[str] = []
        # Playlist -> its sequences
        self.contents: dict[str, list[str]] = {}
        # Playlist -> its recordings
        self.media: dict[str, list[str]] = {}
        self.scheduler_enabled = 1
        self.off = False  # no power
        self.unreachable = False  # only for Home Assistant
        # The other controllers on the network of the show, by address
        self.wired: dict[str, FakeFpp] = {}
        # Controllers of other makers there, by address
        self.boards: dict[str, Board] = {}
        # Where it sends colors, see send_to
        self.universes: list[dict[str, Any]] = []
        self.forwards = True  # since FPP 9.5
        self.proxied = True  # the boards are among its proxied hosts
        # Those hosts, as its page Proxy Settings lists them
        self.proxies: list[dict[str, Any]] = []
        self.proxies_work = True
        # Groups of models from xLights: name and channels. None before FPP 10.6
        self.groups: dict[str, list[list[int]]] | None = None
        self.health: dict[str, Any] = {"ok": True, "status": "UP", "latencyMs": 120}
        # Files with music, with their content, and how many bytes went out
        self.music: dict[str, bytes] = {}
        self.ranged = True  # since FPP 10
        self.read: list[tuple[str, int]] = []
        self.obeys = False  # goes off when it is told to shut down
        self.cuts_off = 0  # closes the connection instead of answering that
        self.plugins_away = False
        # What the plugins and Remote Falcon answer; None for nothing useful
        self.listener: dict[str, Any] | None = None
        self.pulsemesh: dict[str, Any] | None = None
        self.tailscale: dict[str, Any] | None = None
        self.tailscale_asked = 0
        self.logs: dict[str, list[str]] = {}
        self.wifi: list[dict[str, Any]] = []
        self.icons: dict[str, bytes] = {}
        # What FPP 10 tells about newer versions; None for FPP 9
        self.newer: dict[str, Any] | None = None
        self.newer_plugins: dict[str, Any] | None = None
        self.plugin_notes: dict[str, dict[str, Any]] = {}
        # What FPP 9 finds on GitHub: releases, and plugins with something newer.
        # None while it has no internet
        self.releases: list[str] | None = []
        self.pullable: list[str] | None = []
        self.fetched: set[str] = set()
        # The settings of Announcement Assistant, recordings with their lengths, and
        # what plays in the other places of FPP 10. None for an older FPP.
        self.announcements: dict[str, Any] | None = None
        self.recordings: dict[str, float] = {}
        self.overlaid: list[str] | None = []
        self.show_details: dict[str, Any] | None = None
        self.show_status = 200
        self.authorization = ""
        self.url = ""
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", self._handle)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.port = self._runner.addresses[0][1]
        self.url = f"http://127.0.0.1:{self.port}"

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    def _ask(self, host: str) -> dict[str, Any]:
        """Answer for another controller, like www/api/controllers/system.php."""
        other = self.wired.get(host)
        if other is None or other.off:
            return {"status_name": "unreachable"}
        if other.password is not None:
            return {"status_name": "password"}
        if not other.running:
            return {"status_name": "not running"}
        return other.status()

    async def _handle(self, request: web.Request) -> web.StreamResponse:
        path = request.path.removeprefix("/api/")
        if self.off or self.unreachable:
            assert request.transport
            request.transport.close()
            return web.Response()
        self.requests.append((request.method, path))
        if self.plugins_away and path in ("plugin", "/plugin.php"):
            assert request.transport
            request.transport.close()
            return web.Response()
        if path.startswith("/proxy/") and self.forwards:
            _, _, address, rest = path.split("/", 3)
            board, body = self.boards.get(address), await request.text()
            # Otherwise, it asks at /api/ for /api, which a Falcon does not know.
            at = f"/{rest}" if self.proxied or rest != "api" else "/api/"
            answer = board and board.answer(request.method, at, body)
            if not answer:
                return web.Response(status=503, text="<h1>Service Unavailable</h1>")
            assert "Authorization" not in request.headers
            return web.Response(status=answer[0], text=answer[2])
        if self.password is not None:
            token = base64.b64encode(f"admin:{self.password}".encode()).decode()
            if request.headers.get("Authorization") != f"Basic {token}":
                return web.Response(status=401, text="<h1>Unauthorized</h1>")
        fppd = path.startswith(("fppd/", "command"))
        if fppd and not self.running:
            return web.Response(status=503, text="<h1>Service Unavailable</h1>")

        get = request.method == "GET"
        if path == "fppd/status" and get:
            return web.json_response(self.status())
        if path == "fppd/multiSyncSystems" and get:
            boards = [board.peer(address=ip) for ip, board in self.boards.items()]
            return web.json_response({"systems": self.peers + boards, "Status": "OK"})
        if path == "system/info" and get:
            return web.json_response(self.info())
        if (
            path == "system/status"
            and get
            and (hosts := request.query.getall("ip[]", []))
        ):
            kind = request.query.get("type", "FPP")
            return web.json_response(
                {
                    host: ask_board(self.boards[host], kind)
                    if host in self.boards
                    else self._ask(host)
                    for host in hosts
                }
            )
        if path == "system/status" and get:
            data = self.status() if self.running else {"fppd": "Not Running"}
            data |= {
                "rebootFlag": 0,
                "restartFlag": self.restart_flag,
                "advancedView": self.info(),
            }
            return web.json_response(data)
        if path == "playlists" and get:
            return web.json_response(self.playlists)
        if path.removeprefix("playlist/") in self.media and get:
            names = self.media[path.removeprefix("playlist/")]
            return web.json_response(
                {"mainPlaylist": [{"type": "media", "mediaName": n} for n in names]}
            )
        if path.removeprefix("playlist/") in self.contents and get:
            names = self.contents[path.removeprefix("playlist/")]
            return web.json_response(
                {
                    "mainPlaylist": [
                        {"type": "sequence", "sequenceName": n} for n in names
                    ]
                }
            )
        if path == "playlists/validate" and get:
            return web.json_response(
                [
                    {"name": name, "total_items": count}
                    for count, name in enumerate(self.playlists, 1)
                ]
            )
        if path.startswith("sequence/") and path.endswith("/meta") and get:
            name = path.removeprefix("sequence/").removesuffix("/meta")
            frames = self.frames.get(name.removesuffix(".fseq"), -1)
            return web.json_response(
                {"NumFrames": frames, "StepTime": 25 if frames > 0 else -1}
            )
        if path == "sequence" and get:
            return web.json_response(self.sequences)
        if path == "configfile/announcementassistant.json" and get:
            if self.announcements is None:
                return web.Response(status=404, text="unknown filename")
            return web.json_response(self.announcements)
        if path == "media" and get:
            return web.json_response(sorted(self.recordings))
        if path.startswith("media/") and path.endswith("/duration") and get:
            name = path.removeprefix("media/").removesuffix("/duration")
            if name not in self.recordings:
                return web.Response(status=404, text=f"Not found: {name}")
            return web.json_response({name: {"duration": self.recordings[name]}})
        if path == "command/Media Slot Status" and get:
            if self.overlaid is None:
                return web.Response(status=404, text="Not Found")
            playing = ["Show.mp3", *self.overlaid, *[""] * 4][:5]
            return web.json_response(
                [
                    {
                        "slot": slot,
                        "status": "playing" if name else "idle",
                        "mediaFilename": name,
                    }
                    for slot, name in enumerate(playing, 1)
                ]
            )
        if path == "commandPresets" and get:
            if self.presets is None:
                return web.json_response(None)
            return web.json_response(
                {"commands": [{"name": n, "command": "x"} for n in self.presets]}
            )
        if path == "commands" and get:
            commands = COMMANDS | {name: [] for name in self.extra_commands}
            return web.json_response(
                [{"name": name, "args": args} for name, args in commands.items()]
            )
        if path == "channel/output/co-bbbStrings" and get:
            return web.json_response(self.strings)
        if path == "cape/strings" and get and self.capes:
            return web.json_response(list(self.capes))
        if path.startswith("cape/strings/") and get:
            return web.json_response(self.capes[path.rsplit("/", 1)[1]])
        if path == "channel/output/universeOutputs" and get and self.universes:
            return web.json_response(
                {
                    "channelOutputs": [
                        {"type": "universes", "enabled": 1, "universes": self.universes}
                    ],
                    "status": "OK",
                }
            )
        if path == "channel/output/co-pixelStrings" and get:
            return web.json_response({"status": "ERROR: File not found"}, status=404)
        if path == "overlays/models" and get:
            return web.json_response(
                [
                    {
                        "Name": name,
                        "StartChannel": start,
                        "ChannelCount": count,
                        "ChannelCountPerNode": 3,
                        **self.overlays.get(name, {"isActive": 0}),
                    }
                    for name, start, count in self.models
                ]
            )
        if path.startswith("overlays/range/") and request.method == "PUT":
            if not self.running:
                return web.Response(status=503)
            ranges, value = path.removeprefix("overlays/range/").split("/")
            for item in ranges.split(","):
                if value != "delete":
                    self.ranges[item] = int(value)
                elif self.ranges.pop(item, None) is None:
                    self.ranges[item] = 255  # As before FPP 10.4
            return web.json_response({"Status": "OK", "Message": ""})
        if path == "overlays/effects" and get:
            return web.json_response(["Stop Effects", "Bars", "Color Fade"])
        if path == "overlays/effects/Color Fade" and get:
            args = [
                _arg("Color", "color", default="#FF0000"),
                _arg("fadeIn", "int", min=0, max=10000),
                _arg("Direction", contents=["Up", "Down"]),
            ]
            return web.json_response({"name": "Color Fade", "args": args})
        if path == "fppd/playlist/config" and get:
            if self.state == "idle":
                return web.json_response({"Status": "OK"})
            return web.json_response(
                {"mainPlaylist": self.items, "leadOut": self.lead_out, "random": 0}
                | self.playlist_config
            )
        if path == "fppd/schedule" and get:
            items = [
                {
                    "command": "Start Playlist",
                    "args": [name, "true", "false"],
                    "startTime": start,
                    "endTime": end,
                    "id": self.entry_ids.get(name),
                }
                for name, start, end in self.shows
            ]
            now = time.time()
            items += [
                {
                    "command": name,
                    "args": self.entry_args.get(name, []),
                    "startTime": at,
                    "endTime": at,
                    "id": self.entry_ids.get(name),
                    "multisyncCommand": name in self.entry_hosts,
                    "multisyncHosts": self.entry_hosts.get(name, ""),
                }
                for name, at in (self.entries if self.loaded is None else self.loaded)
                if at > now
            ]
            if (listed := self.listed()) is not None:
                items = listed
            other = {"command": "All Lights Off", "args": [], "startTime": 1}
            return web.json_response(
                {
                    "schedule": {
                        "enabled": self.scheduler_enabled,
                        "items": [other, *items],
                        "entries": self.file_entries,
                    }
                }
            )
        if path.startswith("media/") and path.endswith("/meta") and get:
            song = path.removeprefix("media/").removesuffix("/meta")
            if song not in self.tags:
                return web.json_response({"format": {"duration": "30.0"}})
            return web.json_response({"format": {"tags": self.tags[song]}})
        if path == "fppd/ports/list" and get:
            return web.json_response(["--ALL--", "Port 1", "Port 2"])
        if path == "fppd/testing/tests/" and get:
            return web.json_response(["RGB Chase", "RGB Cycle"])
        if path == "proxies" and get:
            return web.json_response(self.proxies)
        if path == "proxies":
            self.proxies = await request.json()
            self.proxied = self.proxies_work
            return web.json_response(self.proxies)
        if path == "models" and "groups" in request.query and self.groups is not None:
            return web.json_response(
                [
                    {
                        "Name": name,
                        "DisplayName": name.replace("_", " "),
                        "MemberCount": 2,
                    }
                    for name in self.groups
                ]
            )
        if path.startswith("models/") and path.endswith("/channels") and get:
            ranges = (self.groups or {})[path.split("/")[1]]
            return web.json_response(
                {"Name": "x", "PixelCount": 5, "Ranges": ranges, "RGBW": False}
            )
        if path == "files/Music" and get:
            files = [
                {"name": name, "mtime": "01/02/27  02:00 AM", "sizeBytes": len(data)}
                for name, data in self.music.items()
            ]
            return web.json_response({"status": "ok", "files": files})
        if path.startswith("file/Music/") and get:
            return self._send_song(request, path.removeprefix("file/Music/"))
        if path in ("models", "overlays/effects/", "scripts") and get:
            return web.json_response(
                {
                    "models": [name for name, _, _ in self.models],
                    "overlays/effects/": ["Stop Effects", "Bars", "Color Fade"],
                    "scripts": [],
                }[path]
            )
        if path == "network/wifi/strength" and get:
            return web.json_response(self.wifi)
        if path == "files/Logs" and get:
            files = [
                {"name": name, "sizeBytes": sum(len(line) + 1 for line in lines)}
                for name, lines in self.logs.items()
            ]
            return web.json_response({"status": "ok", "files": files})
        if path.startswith("file/Logs/") and get:
            name = path.removeprefix("file/Logs/")
            lines = self.logs.get(name) or self.logs.get(f"/{name}")
            if lines is None:
                return web.Response(status=404, text="File does not exist.")
            lines = lines[-int(request.query["tail"]) :]
            return web.Response(body="".join(f"{line}\n" for line in lines).encode())
        if path == "pipewire/audio/targets" and get:
            return web.json_response({"slot:1": "Media Stream Slot 1"})
        if path == "plugin" and get:
            return web.json_response(self.plugins)
        if path == "status" and get:  # on the port of the PulseMesh Connector
            if self.pulsemesh is None:
                return web.Response(text="<html>")
            return web.json_response(self.pulsemesh)
        if path == "/rf/showDetails" and get:
            self.authorization = request.headers["Authorization"]
            if self.show_status != 200:
                return web.Response(status=self.show_status, text="")
            return web.json_response(self.show_details)
        if path == "system/updateStatus" and get and self.newer is not None:
            return web.json_response({"status": "OK", "checked": True} | self.newer)
        if path == "plugin/updateStatus" and get and self.newer_plugins is not None:
            return web.json_response({"status": "OK"} | self.newer_plugins)
        if path == "git/releases/os" and get:
            if self.releases is None:
                return web.json_response({"status": "Error", "message": "No host"})
            files = [{"tag": tag, "release_name": tag} for tag in self.releases]
            return web.json_response({"status": "OK", "files": files})
        if get and path.startswith(("git/releases/notes/", "system/releaseNotes/")):
            if path.startswith("git") is (self.newer is None):
                return web.Response(status=404, text="<h1>Not found</h1>")
            tag = path.rpartition("/")[2]
            return web.json_response({"status": "OK", "body": f"What is in {tag}"})
        if path.startswith("plugin/") and path.endswith("/updates") and not get:
            name = path.split("/")[1]
            if self.pullable is None:
                return web.json_response({"Status": "Error", "Message": "git fetch"})
            self.fetched = set(self.pullable)
            return web.json_response(
                {"Status": "OK", "updatesAvailable": int(name in self.fetched)}
            )
        if path.startswith("plugin/") and path.endswith("/releaseNotes") and get:
            if (notes := self.plugin_notes.get(path.split("/")[1])) is None:
                return web.json_response({"Status": "Error"}, status=404)
            if not notes:  # GitHub does not answer
                return web.json_response({"Status": "Error"}, status=502)
            return web.json_response({"Status": "OK"} | notes)
        if path.startswith("plugin/") and path.count("/") == 1 and get:
            name = path.split("/")[1]
            if name not in self.plugins:
                return web.json_response({"Status": "Error", "Message": "Not there"})
            return web.json_response(
                {
                    "Status": "OK",
                    "name": name.replace("-", " ").title(),
                    "homeURL": f"https://github.com/someone/{name}",
                    "updatesAvailable": int(name in self.fetched),
                }
            )
        if path.startswith("plugin/") and path.endswith("/icon") and get:
            if (icon := self.icons.get(path.split("/")[1])) is None:
                return web.Response(status=404, text="{}")
            return web.Response(body=icon, content_type="image/png")
        if path == "/plugin.php" and request.query.get("plugin") == "fpp-tailscale":
            assert get
            assert request.query["action"] == "status"
            self.tailscale_asked += 1
            if self.tailscale is None:
                return web.json_response({"success": False}, status=400)
            return web.json_response({"success": True, "status": self.tailscale})
        if path == "/plugin.php" and request.query.get("page") == "status.php":
            if self.listener is None:
                return web.Response(text="<html>")
            return web.json_response(self.listener)
        if path == "/plugin.php" and request.query.get("page") == "health_check.php":
            return web.json_response(self.health)
        if path == "/plugin.php" and get:
            return web.json_response(["Halloween", "Christmas"])
        if path == "fppd/ports" and get:
            return web.json_response(self.ports)
        if path == "plugin-apis/Brightness" and get:
            if self.brightness is None:
                return web.Response(status=404, text="Not Found")
            return web.Response(text=str(self.brightness))
        if path.startswith("settings/") and get:
            name = path.removeprefix("settings/")
            result = {"name": name}
            if name in self.settings:
                result["value"] = self.settings[name]
            return web.json_response(result)
        if path == "schedule":
            if not get:
                if self.stuck:
                    return web.Response(status=500, text="Unable to open")
                self.file = await request.json()
                self.saves += 1
            return web.json_response(self.file)
        if path == "schedule/reload" and request.method == "POST":
            self.load_schedule()
            return web.json_response({"Status": "OK", "Message": ""})
        if path == "command" and request.method == "POST":
            return self._command(await request.json())
        if path in ("system/reboot", "system/shutdown", "system/fppd/restart"):
            if self.legacy_get_only != get:
                return web.Response(status=404, text="Page not found")
            self.calls.append((path, []))
            if path == "system/shutdown" and self.obeys:
                self.off = True
            if self.cuts_off:
                self.cuts_off -= 1
                request.transport.close()
            return web.json_response({"status": "OK"})
        return web.Response(status=404, text="Page not found")

    def _send_song(self, request: web.Request, name: str) -> web.Response:
        """As in files.php of FPP 10, or of older versions, which send it all."""
        assert request.query["play"] == "1"
        if (data := self.music.get(name)) is None:
            return web.Response(status=404, text="File does not exist.")
        status = 200
        if self.ranged:
            first, _, last = (
                request.headers["Range"].removeprefix("bytes=").partition("-")
            )
            if int(first) >= len(data):
                return web.Response(status=416)
            data, status = data[int(first) : int(last) + 1], 206
        self.read.append((name, len(data)))
        return web.Response(status=status, body=data, content_type="audio/mpeg")

    def _command(self, body: dict[str, Any]) -> web.Response:
        name, args = body["command"], body["args"]
        assert all(isinstance(arg, str) for arg in args), args
        if name not in [*COMMANDS, *self.extra_commands]:
            return web.Response(status=500, text=f"No Command: {name}")
        self.calls.append((name, args))
        if name in ("Start Playlist", "Start Playlist At Item"):
            self.play(args[0])
        elif name in ("Stop Now", "Stop Gracefully"):
            self.idle()
        elif name == "Pause Playlist":
            self.state, self.status_code = "paused", 5
        elif name == "Resume Playlist":
            self.state, self.status_code = "playing", 1
        elif name == "Test Start":
            assert len(args) >= 4
            self.test = args
        elif name == "Check Pixel Count":
            assert len(args) == 3
            self.test = ["50", "Output Specific", args[0], "999"]
        elif name == "Test Stop":
            self.test = None
        elif name == "Brightness":
            self.brightness = int(args[0])
        elif name == "Set Port Status":
            for port in self.ports:
                if port["name"] == args[0]:
                    port.update(enabled=args[1] == "true", status=True)
        elif name == "Overlay Model Fill":
            self.overlays[args[0]] = {"isActive": 1}
        elif name == "Overlay Model Effect":
            running = args[2] != "Stop Effects"
            self.overlays[args[0]] = {"isActive": 1} | (
                {"effectName": args[2]} if running else {}
            )
        elif name == "Overlay Model State":
            self.overlays[args[0]] = {"isActive": int(args[1] != "Disabled")}
        elif name == "Extend Schedule":
            return web.Response(text=self.extend(int(args[0]), int(args[1])))
        elif name == "Volume Set":
            self.volume = int(args[0])
        elif name == "Set Playlist Repeat":
            self.repeat = int(args[0] == "true")
        return web.Response(text="Playlist Starting" if "Start" in name else "OK")

    def extend(self, seconds: int, limit: int) -> str:
        """As in Scheduler.cpp and Player.cpp."""
        if self.state not in ("playing", "stopping gracefully") or not self.show_end:
            return "Error extending Schedule"
        self.show_planned = self.show_planned or self.show_end
        self.show_end += seconds
        if limit:
            self.delta += seconds
            self.threshold = int(time.time()) + limit
            if not self.stuck:
                self.load_schedule()
        return "Schedule Updated"

    def listed(self) -> list[dict[str, Any]] | None:
        """Return the schedule, for one that has more to tell."""
        return None

    def load_schedule(self) -> None:
        """Forget what is over by its usual time, and move the rest."""
        now = time.time()
        self.loaded = []
        for name, at in self.entries:
            if at < now:
                continue
            if self.delta and self.threshold <= now:
                self.delta = 0
            moves = self.delta and self.threshold > at > now
            self.loaded.append((name, at + self.delta if moves else at))

    def lit(self) -> set[int]:
        """Return the tested channels, read as TestPatternBase.cpp does."""
        assert self.test
        text = self.test[2]
        if text == "*":
            text = f"1-{LAST_CHANNEL}"
        channels: set[int] = set()
        for part in text.split(";"):
            first, last = part.split("-")
            channels.update(range(int(first), min(int(last), LAST_CHANNEL) + 1))
        return channels

    def play(self, playlist: str, song: str = "Carol.mp3") -> None:
        self.state, self.status_code = "playing", 1
        self.playlist, self.song = playlist, song
        self.sequence, self.elapsed = "Carol of the Bells.fseq", 0

    def play_item(self, index: int) -> None:
        """Go to an item of the running playlist, counting from 1."""
        item = self.items[index - 1]
        self.play(self.playlist or "Christmas Show", item.get("mediaName", ""))
        self.index, self.sequence = index, item.get("sequenceName", "")

    def idle(self) -> None:
        self.state, self.status_code = "idle", 0
        self.playlist = self.song = self.sequence = ""
        self.elapsed = 0

    def send_to(self, address: str, name: str = "", kind: int = 4, **more: Any) -> None:
        """Send colors to an address, as DDP if not told otherwise."""
        self.universes.append(
            {
                "active": 1,
                "description": name,
                "type": kind,
                "address": address,
                "startChannel": 1,
                "channelCount": 1500,
                "universe": 1,
                "universeCount": 1,
                "monitor": 1,
                "deDuplicate": 0,
                **more,
            }
        )

    def status(self) -> dict[str, Any]:
        busy = self.state != "idle"
        remaining = self.length - self.elapsed if busy else 0
        data: dict[str, Any] = {
            "MQTT": {
                "configured": "MQTTHost" in self.settings,
                "connected": "MQTTHost" in self.settings,
            },
            "current_playlist": {
                "count": str(len(self.items) or 8) if busy else "0",
                "index": str(self.index) if busy else "0",
                "playlist": self.playlist,
                "type": "both" if busy else "",
            },
            "current_sequence": self.sequence,
            "current_song": self.song,
            "fppd": "running",
            "mode_name": self.mode,
            "multisync": self.multisync and self.mode == "player",
            "powerBad": False,
            "repeat_mode": self.repeat if busy else "0",
            "scheduler": {
                "enabled": self.scheduler_enabled,
                "nextPlaylist": {
                    "playlistName": "Christmas Show"
                    if self.scheduled
                    else "No playlist scheduled.",
                    "scheduledStartTime": self.scheduled,
                },
            },
            "seconds_played": str(self.elapsed),
            "seconds_remaining": str(remaining),
            "sensors": [
                {
                    "formatted": "51.1",
                    "label": "CPU: ",
                    "postfix": "",
                    "prefix": "",
                    "value": 51.121,
                    "valueType": "Temperature",
                },
                {
                    "formatted": "12.1V",
                    "label": "Input",
                    "postfix": "V",
                    "prefix": "",
                    "value": 12.08,
                    "valueType": "",
                },
            ],
            "status": self.status_code,
            "status_name": "testing" if self.test else self.state,
            "uuid": self.uuid,
            "volume": self.volume,
        }
        if busy and self.show_end:
            data["scheduler"]["currentPlaylist"] = {
                "playlistName": self.playlist,
                "actualEndTime": self.show_end,
                "scheduledEndTime": self.show_planned or self.show_end,
                "stopType": self.stop_type,
            }
        if busy and self.parents:
            data["breadcrumbs"] = self.parents
        if self.mode == "remote":  # as seen on real FPP 10.5.1 remotes
            for key in ("current_playlist", "repeat_mode", "scheduler"):
                del data[key]
        if self.warnings:  # FPP leaves the key out when there are none
            data["warnings"] = self.warnings
        return data

    def info(self) -> dict[str, Any]:
        return {
            "HostName": self.name,
            "Platform": "BeagleBone 64",
            "Variant": "PocketBeagle2",
            "Mode": self.mode,
            "Version": self.version,
            "uuid": self.uuid,
            "LocalGitVersion": "abc",
            "RemoteGitVersion": self.remote_git,
            "Utilization": {
                "CPU": 12.5,
                "Memory": 33.3,
                "Disk": {"Media": {"Free": 25, "Total": 100}},
            },
        }
