"""Pixel controllers of other makers, as far as FPP can tell.

FPP finds these boards on the network, sends them channel data, and passes on
what they say about themselves (api/system/status?type=...).  Nobody working on
this had one at hand, so what they say here comes from three places:

* answers recorded from real boards by others: Falcon V4 (in xLights) and
  Falcon V5 (in ha-falcon-controller),
* the fields that FPP and xLights read: Falcon V3 and Genius,
* FPP's own code for how it finds and asks them.

Anything that none of those show is left out rather than made up.  See
UNCONFIRMED for what still needs a look at a real board.

It only needs Python, and can stand in for a board on a network too:

    python fake_boards.py f16v5 --name "Garage" --port 8080
    then open http://<this computer>:8080/simulate to heat it up or switch it off
"""

from __future__ import annotations

import argparse
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import struct
import threading
import time
from typing import Any, ClassVar
from urllib.parse import parse_qsl, urlsplit
from xml.etree import ElementTree
from xml.sax.saxutils import escape

UNCONFIRMED = {
    "falcon_v3": "How v1 and v2 are written (a plain number, or with a unit).",
    "falcon_v4": "Since which firmware one page holds the temperatures too.",
    "falcon_v5": (
        "Whether it answers at /api/ too, and the BR of an F32v5.  The current is"
        ' "a", in mA.  A receiver that does not answer has X 0.'
    ),
    "genius": (
        "Whether a real one answers like this.  What firmware 1.x tells about"
        " currents and the test mode.  Temperatures and voltages, if it has any."
    ),
}

FUSE_GOOD, FUSE_OFF, FUSE_BLOWN, FUSE_UNKNOWN = 0, 1, 2, -1

type Answer = tuple[int, str, str]


class Board:
    """What the boards have in common."""

    type_id = 0
    model = ""  # as in FPP's list
    ask = ""  # the type FPP asks for its status with
    page = "<html></html>"
    knobs: tuple[str, ...] = ()

    def __init__(self, name: str, address: str = "127.0.0.1") -> None:
        self.name = name
        self.address = address
        numbers = socket.inet_aton(address)
        self.mac = "02:00:" + ":".join(f"{number:02x}" for number in numbers)
        self.version = "1.0"
        self.on = True
        self.password = False  # its web page has one
        self.uptime = 3600
        self.requests: list[tuple[str, str]] = []

    def answer(self, method: str, path: str, body: str = "") -> Answer | None:
        """Answer like the board, or None if it does not answer at all."""
        self.requests.append((method, path))
        if not self.on:
            return None
        if self.password:
            return 401, "text/html", "Unauthorized"
        if method == "GET" and path == "/":
            return 200, "text/html", self.page
        return self.api(method, path, body) or (404, "text/html", "Not found")

    def api(self, method: str, path: str, body: str) -> Answer | None:
        """Answer what this kind of board knows."""
        raise NotImplementedError

    def peer(self, **more: Any) -> dict[str, Any]:
        """Give its line in FPP 10's api/fppd/multiSyncSystems.

        FPP 8 and 9 know no "uuid" of such boards, and leave it empty.
        """
        major, minor = _numbers(self.version)
        now = int(time.time())
        return {
            "type": self.model,
            "typeId": self.type_id,
            "lastSeen": now,
            "lastSeenStr": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
            "majorVersion": major,
            "minorVersion": minor,
            "uuid": f"MAC:{self.mac.replace(':', '')}",
            "fppMode": 1,
            "multisync": False,
            "fppModeString": "bridge",
            "address": self.address,
            "hostname": self.name,
            "version": self.version,
            "model": self.model,
            "channelRanges": "",
            "local": 0,
            "multiSyncCapable": 1,
            **more,
        }

    def ping(self, address: str) -> bytes:
        """Give the message that it sends to be found (version 2, no UUID)."""
        major, minor = _numbers(self.version)
        data = struct.pack(
            ">BBBHHB4s65s41s41s",
            *(2, 0, self.type_id, major, minor, 1),
            socket.inet_aton(address),
            *(text.encode()[:40] for text in (self.name, self.version, self.model)),
        )
        data = data.ljust(214, b"\0")
        return b"FPPD" + struct.pack("<BH", 4, len(data)) + data


class FalconV3(Board):
    """A Falcon F16V3: a few values as XML."""

    type_id = 0x85
    model = "Falcon F16v3"
    ask = "FV3"
    page = '<html><link rel="stylesheet" href="css/falcon.css"></html>'
    knobs = ("v1", "v2")

    def __init__(self, name: str = "Falcon V3", address: str = "127.0.0.1") -> None:
        super().__init__(name, address)
        self.version = "2.61"
        self.v1, self.v2 = 12.1, 5.0

    def api(self, method: str, path: str, body: str) -> Answer | None:
        if (method, path) != ("GET", "/status.xml"):
            return None
        values = {
            "fv": self.version,
            "n": self.name,
            "p": self.type_id - 0x80,
            "a": 0,
            "m": 0,
            "u": _clock(self.uptime),
            "v1": self.v1,
            "v2": self.v2,
        }
        text = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in values.items())
        return 200, "text/xml", f"<response>{text}</response>"


class Falcon(Board):
    """A Falcon V4 or V5: questions as JSON, with the answers in pages.

    FPP only asks for the first page.  Firmware 1.00 of a V4 keeps its
    temperatures and voltages on the second (`paged`), so FPP lacks them there.
    """

    ask = "FV4"
    page = FalconV3.page
    knobs = (
        *("t1", "t2", "v1", "v2", "too_hot_at", "testing", "paged"),
        *("receivers_answer", "blown_port"),
    )
    MODELS = {  # type, product in status.xml, ports, BR
        "F16v4": (0x88, 128, 16, 16),
        "F48v4": (0x89, 129, 48, 48),
        "F16v5": (0x8A, 130, 16, 165),
        "F48v5": (0x8B, 131, 48, 485),
        "F32v5": (0x8C, 132, 32, 325),
    }

    def __init__(
        self,
        name: str = "Falcon",
        address: str = "127.0.0.1",
        *,
        kind: str = "F16v5",
        paged: bool = False,
    ) -> None:
        super().__init__(name, address)
        self.kind = kind
        self.type_id, self.product, count, self.board = self.MODELS[kind]
        self.model = f"Falcon {kind}"
        self.version = "38" if kind.endswith("v5") else f"{kind.upper()} v1.00"
        self.paged = paged
        self.t1, self.t2 = 31.2, 29.8
        self.v1, self.v2 = 12.1, 12.0
        self.too_hot_at = 50
        self.testing = False
        self.page_size = 16
        self.commands: list[tuple[str, dict[str, Any]]] = []
        self.ports = [
            {"p": p, "r": 0, "i": -1, "pc": -1, "a": 150, "f": FUSE_GOOD, "X": 1}
            for p in range(count)
        ]
        # What xLights uploads. A port without anything on it is there too.
        self.strings = [self._string(p, 0, "", 0) for p in range(count)]
        # From a real F16V4: three on each page
        self.string_page_size = 3
        self.tells_strings = True
        self.asked: list[tuple[str, int]] = []
        # It gets its questions at /api. FPP forwards them to /api/.
        self.any_path = True

    def api(self, method: str, path: str, body: str) -> Answer | None:
        if (method, path) == ("GET", "/status.xml"):
            text = (
                f"<p>{self.product}</p><np>{len(self.ports)}</np>"
                f"<n>{escape(self.name)}</n><fv>{escape(self.version)}</fv>"
            )
            return 200, "text/xml", f"<response>{text}</response>"
        if method != "POST" or path not in (
            ("/api", "/api/") if self.any_path else ("/api",)
        ):
            return None
        question = json.loads(body)
        kind, name, page = question["T"], question["M"], question["B"]
        values = question.get("P") or {}
        last, result = True, {}
        self.asked.append((name, page))
        if (kind, name) == ("Q", "SP") and self.tells_strings:
            start = page * self.string_page_size
            last = start + self.string_page_size >= len(self.strings)
            result = {"A": self.strings[start : start + self.string_page_size]}
        elif (kind, name) == ("Q", "ST"):
            pages = self._status()
            page = min(page, len(pages) - 1)
            last, result = page == len(pages) - 1, pages[page]
        elif (kind, name) == ("Q", "CQ"):
            start = page * self.page_size
            last = start + self.page_size >= len(self.ports)
            result = {"A": self.ports[start : start + self.page_size]}
        elif kind == "S" and name in ("TF", "FR", "FT"):
            self.commands.append((name, values))
            self._fuses(name, values)
        text = {
            "R": 200,
            "T": kind,
            "RB": 0,
            "F": int(last),
            "B": page,
            "M": name,
            "P": result,
            "W": " ",
            "L": "",
        }
        return 200, "application/json", json.dumps(text)

    @staticmethod
    def _string(p: int, r: int, name: str, pixels: int) -> dict[str, Any]:
        about = {"p": p, "s": 0, "r": r, "v": 0, "u": 1, "sc": 0, "n": pixels}
        look = {"z": 0, "ns": 0, "ne": 0, "g": 10, "o": 0, "b": 40, "gp": 1}
        return about | look | {"nm": name or f"Port {p + 1}", "bl": 0, "l": 13}

    def wire(self, port: int, name: str, pixels: int, receiver: str = "") -> None:
        """Set up a string as xLights does, after those that are there already."""
        p, r = port - 1, ord(receiver) - 64 if receiver else 0
        same = [i for i in self.strings if (i["p"], i["r"]) == (p, r) and i["n"]]
        self.strings = [i for i in self.strings if i["n"] or (i["p"], i["r"]) != (p, r)]
        self.strings.append(self._string(p, r, name, pixels) | {"s": len(same)})
        self.strings.sort(key=lambda item: (item["p"], item["r"], item["s"]))

    @property
    def receivers_answer(self) -> bool:
        """Whether all of its receivers answer. Can be changed."""
        return all(port["X"] for port in self.ports if port["r"])

    @receivers_answer.setter
    def receivers_answer(self, there: bool) -> None:
        if there is self.receivers_answer:
            return
        found = {(i["p"] // 4 * 4 + 1, chr(64 + i["r"])) for i in self.ports if i["r"]}
        for first, receiver in found:
            self.plug_in(first, receiver, there)

    @property
    def blown_port(self) -> int:
        """The first port with a blown fuse, or 0. Can be changed."""
        blown = (i["p"] + 1 for i in self.ports if i["f"] == FUSE_BLOWN)
        return next(blown, 0)

    @blown_port.setter
    def blown_port(self, number: float) -> None:
        for port in self.ports:
            if port["f"] == FUSE_BLOWN:
                port["f"] = FUSE_GOOD
            if port["p"] + 1 == number:
                port["f"] = FUSE_BLOWN

    def plug_in(self, port: int, receiver: str, there: bool = True) -> None:
        """Set up a receiver on the four ports from this one on."""
        letter = ord(receiver) - 64
        strings = self.strings
        self.unplug(port, receiver)
        self.strings = strings
        self.ports = [
            item
            for item in self.ports
            if item["r"] or not port <= item["p"] + 1 < port + 4
        ] + [
            {"p": p, "r": letter, "i": 0, "pc": -1, "a": 80, "f": FUSE_GOOD, "X": 1}
            if there
            else {"p": p, "r": letter, "i": -1, "pc": -1, "a": 0, "f": -1, "X": 0}
            for p in range(port - 1, port + 3)
        ]
        self.ports.sort(key=lambda item: (item["p"], item["r"]))
        if not any(self._on(item, port, letter) for item in self.strings):
            self.wire(port, "", 50, receiver)

    @staticmethod
    def _on(item: dict[str, Any], port: int, letter: int) -> bool:
        """Return whether something is set up on the receiver at these ports."""
        return item["r"] == letter and port - 1 <= item["p"] < port + 3

    def unplug(self, port: int, receiver: str) -> None:
        """Do without a receiver, also in the setup."""
        gone = range(port - 1, port + 3)
        letter = ord(receiver) - 64
        self.ports = [
            i for i in self.ports if not (i["r"] == letter and i["p"] in gone)
        ]
        self.strings = [i for i in self.strings if not self._on(i, port, letter)]

    def _status(self) -> list[dict[str, Any]]:
        """Give the pages of its status."""
        about = {
            "SD": "D",
            "I": self.address,
            "U": self.uptime,
            "N": self.name,
            "O": 0,
            "BR": self.board,
            "V": self.version,
            # The real ones have this too: what is in it must not leave here.
            "WS": "wifi-name-nobody-should-see",
            "WP": "wifi-password-nobody-should-see",
        }
        one_sensor = len(self.ports) == 48
        now = {
            "T1": round(self.t1 * 10),
            "T2": 0 if one_sensor else round(self.t2 * 10),
            "V1": round(self.v1 * 10),
            "V2": 0 if one_sensor else round(self.v2 * 10),
            "PT": 455,
            "FN": 2550,
            "C": self.mac.replace(":", "-"),
            "BS": self.too_hot_at,
            "TS": int(self.testing),
        }
        return [about, now] if self.paged else [about | now]

    def _fuses(self, name: str, values: dict[str, Any]) -> None:
        for port in self.ports:
            fuse = port["f"]
            if name == "TF" and (port["p"], port["r"]) == (values["P"], values["R"]):
                port["f"] = FUSE_OFF if fuse == FUSE_GOOD else FUSE_GOOD
            elif name == "FR" and fuse == FUSE_BLOWN:
                port["f"] = FUSE_GOOD
            elif name == "FT" and fuse != FUSE_UNKNOWN:
                port["f"] = FUSE_GOOD if values["T"] else FUSE_OFF


class Baldrick(Board):
    """A Baldrick, with the fields that FPP reads."""

    type_id = 0xC4
    model = "Baldrick"
    ask = "Baldrick"
    page = "<html>Baldrick Board</html>"
    knobs = ("testing", "frame_rate")

    def __init__(
        self, name: str = "Baldrick", address: str = "127.0.0.1", *, old: bool = False
    ) -> None:
        super().__init__(name, address)
        self.old = old  # FPP knows two ways to tell the version.
        self.version = self.newest = "2.4.3" if old else "3.8.17"
        self.testing = False
        self.frame_rate = 40

    def api(self, method: str, path: str, body: str) -> Answer | None:
        if (method, path) != ("GET", "/system_state"):
            return None
        ota = {
            "current_firmware_version": self.version,
            "available_firmware_version": self.newest,
        }
        state = {
            "board_model": "Baldrick 8",
            "board_id": self.mac.replace(":", ""),
            "hostname": self.name,
            "uptime": self.uptime,
            "test_mode_active": self.testing,
            "frame_rate": self.frame_rate,
            "ota": ota if self.old else {"updatable": [{"name": "Board"}, ota]},
        }
        return 200, "application/json", json.dumps(state)


class Genius(Board):
    """An Experience Lights Genius, also under other names.

    What it answers comes from what xLights and FPP read, and from the names in the
    web page of its firmware 2.3.12.  No real one was asked yet.
    """

    ask = "Genius"
    page = "<html><title>Genius</title></html>"
    knobs = ("without_system", "testing", "milliamps", "tripped", "dark_bank")
    # Type, ports, ports for receivers, code, eFuses, power banks
    MODELS: ClassVar[dict[str, tuple[int, int, int, str, bool, int]]] = {
        "Pixel 16": (0xA0, 16, 2, "GPX16", False, 0),
        "Pixel 8": (0xA1, 8, 2, "GPX8", False, 0),
        "Long Range": (0xA2, 0, 10, "GLR", False, 0),
        "PRO 16": (0xA3, 16, 2, "GPX16PRO_EFUSES", True, 0),
        "PRO 32": (0xA4, 32, 2, "GPX32PRO_EFUSES", True, 0),
        "PRO 16 banks": (0xA3, 16, 2, "GPX16PRO_BANKS", False, 2),
    }

    def __init__(
        self,
        name: str = "Genius",
        address: str = "127.0.0.1",
        *,
        kind: str = "PRO 16",
        old: bool = False,
    ) -> None:
        super().__init__(name, address)
        (
            self.type_id,
            self.outputs,
            self.long_range,
            self.code,
            self.efuses,
            self.banks,
        ) = self.MODELS[kind]
        self.model = f"Genius {kind.removesuffix(' banks')}"
        self.old = old  # firmware 1.x, which is not known to tell the rest
        self.version = "Genius_Controller v1.3.1-2" if old else "2.3.12-0"
        self.without_system = False  # FPP has seen answers without it
        self.testing = False
        self.milliamps = 500  # of each port with something on it
        self.tripped = 0  # the number of a port
        self.dark_bank = 0  # which eight ports have no power
        self.off: set[int] = set()  # ports that someone turned off
        self.calibration = [0] * self.outputs
        # By the output from 1: the strings with their short names
        self.strings: dict[int, list[dict[str, Any]]] = {}
        # Whatever would change something. Nobody should.
        self.commands: list[str] = []

    def plug_in(self, output: int, name: str, pixels: int, receiver: int = 0) -> None:
        """Set up a string as xLights does."""
        string = {"n": name, "sc": 1, "ec": pixels, "b": 30}
        if receiver:
            string["ri"] = receiver
        self.strings.setdefault(output, []).append(string)

    @property
    def _gain(self) -> int:
        return 125 if "PRO" in self.code else 50

    def currents(self) -> dict[str, Any]:
        """Tell what each port draws, as the converter measures it."""
        ports = range(1, self.outputs + 1)
        dark = range(self.dark_bank * 8 - 7, self.dark_bank * 8 + 1)
        dead = {self.tripped, *dark, *self.off}
        raw = [
            self.calibration[port - 1]
            + round(self.milliamps * 0.004 * self._gain * 32768 / 4096)
            * (port in self.strings and port not in dead)
            for port in ports
        ]
        return {
            "ms_since_last_update": 40,
            "output_current_readings": raw,
            "output_power_enabled": [port not in self.off for port in ports],
            "output_power_good_states": [port not in dead for port in ports],
            "power_banks_enabled": [True] * self.banks,
        }

    def config(self) -> dict[str, Any]:
        """Tell the setup. It has the password of the Wi-Fi in it."""
        total = self.outputs + self.long_range * 4 + 2
        return {
            "system": {
                "friendly_name": self.name,
                "operating_mode": "ddp",
                "calibration_values": self.calibration,
            },
            "network": {"wifi": {"ssid": "Home", "passphrase": "nobody-should-see"}},
            "inputs": [],
            "long_range_ports": [
                *(
                    {"disabled": False, "type": "pixel", "number_of_receivers": 1}
                    for _ in range(self.long_range)
                ),
                *(
                    {"disabled": False, "type": "dmx", "number_of_receivers": 1}
                    for _ in range(2)
                ),
            ],
            "outputs": [
                {
                    "disabled": False,
                    "long_range_port_index": self._cable(output),
                    "virtual_strings": self.strings.get(output, [{}]),
                }
                for output in range(1, total + 1)
            ],
        }

    def _cable(self, output: int) -> int | None:
        if output <= self.outputs:
            return None
        over = output - self.outputs - 1
        if over < self.long_range * 4:
            return over // 4
        return self.long_range + over - self.long_range * 4

    def device(self) -> dict[str, Any]:
        """Tell what kind it is."""
        return {
            "system": {
                "vendor": "GENIUS",
                "model_code": self.code,
                "model_name": self.model,
                "number_of_local_outputs": self.outputs,
                "outputs_per_bank": 8,
                "has_current_monitoring": self.outputs > 0,
                "has_efuses": self.efuses,
                "has_power_banks": bool(self.banks),
                "has_per_port_power_good_reading": self.efuses,
                "default_access_point_ssid_passphrase": "nobody-should-see",
            }
        }

    def api(self, method: str, path: str, body: str) -> Answer | None:
        def tell(what: Any) -> Answer:
            return 200, "application/json", json.dumps(what)

        path = path.rstrip("/")
        network = {"wired": {"mac_address": self.mac, "ip_address": self.address}}
        system = {
            "controller_model_name": self.model,
            "controller_model": self.model.upper().replace(" ", "_") + "_2024",
            "firmware_version": self.version,
            "number_of_local_outputs": self.outputs,
            "number_of_long_range_pixel_ports": self.long_range,
            "uptime_seconds": self.uptime,
            "friendly_name": self.name,
        }
        if method == "GET" and path == "/api/state":
            return tell({} if self.without_system else {"system": system})
        if method == "GET" and path == "/api/config":
            return tell(self.config())
        known = path.removeprefix("/api/") in (
            *("current_state", "device", "test_mode", "last_current_readings"),
        )
        if method != "GET" or not known:
            self.commands.append(f"{method} {path}")
            return None
        if self.old:
            return None
        match path:
            case "/api/current_state":
                return tell({"network": network})
            case "/api/device":
                return tell(self.device())
            case "/api/test_mode":
                return tell({"test_mode_enabled": self.testing, "remember": True})
            case "/api/last_current_readings" if self.outputs:
                return tell(self.currents())
            case "/api/last_current_readings":
                return 400, "text/plain", "Device does not have current monitoring."
        return None


def _numbers(version: str) -> tuple[int, int]:
    """Read "F16V4 v1.00", "2.61" or "38"."""
    first, _, rest = version.rpartition(" ")[2].removeprefix("v").partition(".")
    minor = rest.partition(".")[0].partition("-")[0]
    return int(first or 0), int(minor or 0)


def _clock(seconds: int) -> str:
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"


def make(kind: str, name: str = "", address: str = "127.0.0.1") -> Board:
    """Make a board from a name such as "f16v4", "f16v3" or "genius pro 16"."""
    wanted = kind.lower().replace(" ", "").removeprefix("falcon").removeprefix("genius")
    if wanted.startswith("baldrick"):
        return Baldrick(name or "Baldrick", address)
    if wanted == "f16v3":
        return FalconV3(name or "Falcon F16V3", address)
    for model in Falcon.MODELS:
        if wanted.startswith(model.lower()):
            old = wanted.endswith("old")
            name = name or f"Falcon {model.upper()}"
            return Falcon(name, address, kind=model, paged=old)
    for model in Genius.MODELS:
        if wanted == model.lower().replace(" ", ""):
            return Genius(name or f"Genius {model}", address, kind=model)
    raise ValueError(f"No board is called {kind}")


# How FPP's www/api/controllers/system.php asks each kind, and what it makes of it
QUESTIONS = {
    "Genius": ("GET", "/api/state", ""),
    "WLED": ("GET", "/json/info", ""),
    "Baldrick": ("GET", "/system_state", ""),
    "FV3": ("GET", "/status.xml", ""),
    "FV4": ("POST", "/api", '{"T":"Q","M":"ST","B":0,"E":0,"I":0,"P":{}}'),
}


def ask_board(board: Board, kind: str) -> dict[str, Any]:
    """Pass on what a board says, like FPP does."""
    unknown = {
        "fppd": "unknown",
        "status": "stopped",
        "wifi": [],
        "interfaces": [],
        "status_name": "unknown",
        "uuid": "M1-the-one-that-asked",
    }
    answer = board.answer(*QUESTIONS.get(kind, ("GET", "/api/system/status", "")))
    if answer is None:
        return unknown | {"status_name": "unreachable"}
    status, _, text = answer
    if status == 401:
        reason = "Cannot Access - Web GUI Password Set"
        return unknown | {"status_name": "password", "reason": reason}
    if status != 200:
        return unknown
    if kind == "FV3":  # PHP adds it to the XML, where it ends up like this
        return {"@attributes": {"status_name": "Running"}} | _xml(text)
    data = json.loads(text)
    data.setdefault("status_name", "Running")
    return data


def _xml(text: str) -> dict[str, Any]:
    """Read it as PHP does: only text, and an empty field as an empty object."""
    # It is this module's own XML.
    return {item.tag: item.text or {} for item in ElementTree.fromstring(text)}


# From here on it is only for standing in for a board on a network.


def _form(board: Board) -> str:
    lines = []
    for knob in ("on", "password", *board.knobs):
        value = getattr(board, knob)
        if isinstance(value, bool):
            field = "".join(
                f"<option{' selected' if (text == 'yes') == value else ''}>{text}"
                for text in ("yes", "no")
            )
            field = f'<select name="{knob}">{field}</select>'
        else:
            field = f'<input name="{knob}" type="number" step="any" value="{value}">'
        lines.append(f"<p><label>{knob.replace('_', ' ')} {field}</label>")
    title = html.escape(f"{board.name} ({board.model}, simulated)")
    return (
        f"<!doctype html><title>{title}</title><h1>{title}</h1>"
        f'<form method="post">{"".join(lines)}<p><button>Set</button></form>'
    )


def _set(board: Board, values: dict[str, str]) -> None:
    for knob in ("on", "password", *board.knobs):
        if knob not in values:
            continue
        if isinstance(getattr(board, knob), bool):
            setattr(board, knob, values[knob] == "yes")
        else:
            setattr(board, knob, float(values[knob]))


def serve(board: Board, host: str = "", port: int = 80) -> ThreadingHTTPServer:
    """Answer on the network.  Its /simulate page also works while it is off."""
    started = time.monotonic()

    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            path = urlsplit(self.path).path
            size = min(int(self.headers.get("Content-Length") or 0), 65536)
            body = self.rfile.read(size).decode(errors="replace")
            board.uptime = 3600 + int(time.monotonic() - started)
            if path == "/simulate":
                if self.command == "POST":
                    _set(board, dict(parse_qsl(body)))
                answer: Answer | None = (200, "text/html", _form(board))
            else:
                answer = board.answer(self.command, path, body)
            self.close_connection = True  # as the Falcons do
            if answer is None:
                return
            status, kind, text = answer
            data = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _answer

        def log_message(self, format: str, *args: Any) -> None:
            """Stay quiet."""

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def announce(board: Board) -> None:
    """Tell FPP every now and then that it is there, and when FPP asks."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", 32320))
        sock.settimeout(60)
        while True:
            if board.on:
                # All of a small network, which also works without a way out of it
                everyone = board.address.rpartition(".")[0] + ".255"
                sock.sendto(board.ping(board.address), (everyone, 32320))
            deadline = time.monotonic() + 60
            while (left := deadline - time.monotonic()) > 0:
                sock.settimeout(left)
                try:
                    data, (sender, _) = sock.recvfrom(2048)
                except TimeoutError:
                    break
                asks = len(data) > 8 and data[:5] == b"FPPD\x04" and data[8] == 1
                if board.on and asks and sender != board.address:
                    sock.sendto(board.ping(board.address), (sender, 32320))


def _own_address() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))  # sends nothing
            return sock.getsockname()[0]
    except OSError:  # a network without a way out
        return socket.gethostbyname(socket.gethostname())


def main() -> None:
    parser = argparse.ArgumentParser(description="Stand in for a pixel controller.")
    parser.add_argument(
        "board", help="f16v3, f16v4, f16v4-old, f16v5, genius-pro16 ..."
    )
    parser.add_argument("--name", default="")
    parser.add_argument("--port", type=int, default=80)
    args = parser.parse_args()
    address = _own_address()
    board = make(args.board.replace("-", " "), args.name, address)
    if isinstance(board, Genius):
        for number, prop in enumerate(("Mega tree", "Star", "Arch 1", "Arch 2"), 1):
            board.plug_in(number, prop, 200)
        board.plug_in(board.outputs + 1, "Candy canes", 150)
        board.plug_in(board.outputs + 1, "Snowflakes", 100, receiver=1)
    if isinstance(board, Falcon):
        for number, prop in enumerate(("Mega tree", "Star", "Arch 1", "Arch 2"), 1):
            board.wire(number, prop, 200)
        board.wire(4, "Arch 3", 100)
        board.wire(13, "Candy canes", 150, "A")
        board.wire(13, "Snowflakes", 100, "B")
        if board.kind.endswith("v5"):
            board.plug_in(13, "A")
            board.plug_in(13, "B")
    serve(board, port=args.port)
    print(f"{board.name} ({board.model}) on http://{address}:{args.port}", flush=True)
    announce(board)


if __name__ == "__main__":
    main()
