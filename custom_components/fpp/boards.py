"""Controllers of other makers that FPP sends the show to.

Falcon, Genius, Baldrick and others run their own firmware, so they are not in
Home Assistant like the controllers with FPP.  But FPP finds them, and passes on
what they say about themselves.  So they are read through the player, which also
works on a network that only the controllers are on.

Nothing here changes anything on such a board, except when someone resets the
fuses of a Falcon.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from inspect import signature
import json
import re
from typing import TYPE_CHECKING, Any, NamedTuple

import aiohttp
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
from yarl import URL

from .api import FppClient, FppError, FppOther, FppTargets
from .const import (
    CONF_BOARD_RECEIVERS,
    CONF_BOARDS,
    DOMAIN,
    LOGGER,
    MODE_REMOTE,
    STATE_PLAYING,
    STILL_STARTING,
)
from .coordinator import find_device, tell_errors
from .setups import DATA_SETUPS

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry, FppSystemCoordinator

FALCON_V3 = "FV3"
FALCON_V4 = "FV4"  # and V5
GENIUS = "Genius"
BALDRICK = "Baldrick"
# Anything else is asked for what FPP itself would answer. It has nothing to say
# to that, but then it is there.
OTHER = "FPP"
# These tell the current of their ports and receivers.
FALCON_V5 = range(0x8A, 0x90)

INTERVAL = timedelta(seconds=30)
# Without a board in the show, only look now and then which ones there are.
SELDOM = timedelta(minutes=5)
SOON = timedelta(seconds=10)
# A board is gone after this many times without an answer.
MISSES = 3
# It has only so much to tell. More pages than this are a mistake.
MAX_PAGES = 12
# The strings of a Falcon V4 or V5 as xLights uploads them, three on a page
STRINGS = "SP"
MAX_STRING_PAGES = 150
# So many pages take a while. They only change when someone uploads a setup, and
# during a show the board has better things to do.
KEEP_STRINGS = timedelta(minutes=15)
TIMEOUT = aiohttp.ClientTimeout(total=8)
# When there is no way to a board's own questions, try again after this long.
RETRY = timedelta(minutes=10)
# FPP's web server takes some seconds until it passes on to a new address.
PASS_ON_PAUSES = (3, 4, 6)
# Name this many blown fuses
NAMED = 3

GOOD, OFF, BLOWN = "good", "off", "blown"
# None of the ports that share an input has power, so it is not the fuse.
UNPOWERED = "unpowered"
FUSES = {0: GOOD, 1: OFF, 2: BLOWN}


# What a Genius is asked for. On these boards, a plain GET of some other address
# changes things, such as the power of a port. So only ever use these.
GENIUS_SETUP = "api/config"
GENIUS_ABOUT = "api/device"
GENIUS_TEST = "api/test_mode"
GENIUS_CURRENTS = "api/last_current_readings"
GENIUS_READS = (GENIUS_SETUP, GENIUS_ABOUT, GENIUS_TEST, GENIUS_CURRENTS)
# Ask for what hardly changes only this often. If an answer is lost, the last one
# is good for a while.
KEEP = {GENIUS_SETUP: timedelta(minutes=5), GENIUS_ABOUT: timedelta(hours=1)}
STALE = timedelta(minutes=2)


class Maker(NamedTuple):
    """How FPP asks the boards of a maker."""

    name: str
    ask: str


def maker_of(type_id: int) -> Maker | None:
    """Return how to ask a kind of board, from FPP's MultiSync.h."""
    match type_id:
        case _ if 0x80 <= type_id <= 0x87:
            return Maker("Falcon", FALCON_V3)
        case _ if 0x88 <= type_id <= 0x8F:
            return Maker("Falcon", FALCON_V4)
        case _ if 0xA0 <= type_id <= 0xAF:
            return Maker("Experience Lights", GENIUS)
        case 0xC4:
            return Maker("Baldrick", BALDRICK)
        case 0xC2 | 0xC3:
            return Maker("ESPixelStick", OTHER)
        case 0xFA:
            return Maker("Twinkly", OTHER)
        case 0xFC:
            return Maker("DIYLEDExpress", OTHER)
        case 0xFD:
            return Maker("HolidayCoro", OTHER)
        case 0xFE:
            return Maker("HolidayCoro", OTHER)
        case 0xFF:
            return Maker("SanDevices", OTHER)
    # The rest is software, or WLED, which has its own integration.
    return None


@dataclass(frozen=True, slots=True)
class Board:
    """A board that someone added to the show."""

    key: str
    address: str
    type_id: int
    name: str
    model: str | None = None
    outlet: str | None = None


@dataclass(frozen=True, slots=True)
class Port:
    """An output with a fuse, on the board or on a receiver."""

    # From 1, as printed on the board
    number: int
    # Which receiver on the cable: A to F, or nothing for the board itself
    receiver: str = ""
    milliamps: int | None = None
    fuse: str | None = None
    # Whether the receiver answers. None if this kind never does.
    there: bool | None = True
    # What the setup of the board says about it
    props: tuple[str, ...] = ()
    # The pixels of each prop, and of all of the port
    sizes: tuple[int, ...] = ()
    pixels: int | None = None
    # What it can draw, in pixels at full white
    light: float | None = None

    @property
    def name(self) -> str:
        """Return what Falcon calls it, such as 17A."""
        return f"{self.number}{self.receiver}"

    @property
    def group(self) -> str:
        """Return the receiver that it is on, such as "17-20 A"."""
        if not self.receiver:
            return ""
        first = (self.number - 1) // 4 * 4 + 1
        return f"{first}-{first + 3} {self.receiver}"


@dataclass(frozen=True, slots=True)
class Reading:
    """What a board says about itself. Not every one says everything."""

    # None as long as nobody knows
    there: bool | None = None
    locked: bool = False  # its web page has a password
    closed: bool = False  # questions of our own do not get through to it
    firmware: str | None = None
    update: str | None = None
    started: datetime | None = None
    temperatures: tuple[float, ...] = ()
    processor: float | None = None
    hot_at: float | None = None
    voltages: tuple[float, ...] = ()
    testing: bool | None = None
    frame_rate: float | None = None
    ports: tuple[Port, ...] = ()
    # Receivers that answered before, and do not any more
    lost: tuple[str, ...] = ()

    @property
    def too_hot(self) -> bool | None:
        """Return whether it dims its lights because of that."""
        if self.hot_at is None or not self.temperatures:
            return None
        return max(self.temperatures) > self.hot_at

    @property
    def blown(self) -> list[str]:
        """Return the ports without power because of their fuse."""
        return [port.name for port in self.ports if port.fuse == BLOWN]

    @property
    def unpowered(self) -> list[str]:
        """Return the ports with lights whose part of the board has no power."""
        return [port.name for port in self.ports if port.fuse == UNPOWERED]

    @property
    def fused(self) -> bool:
        """Return whether it tells about its fuses."""
        return any(port.fuse in (GOOD, BLOWN, UNPOWERED) for port in self.ports)

    @property
    def receivers(self) -> dict[str, bool]:
        """Return the receivers that can tell, and whether they answer."""
        found: dict[str, bool] = {}
        for port in self.ports:
            if port.receiver and port.there is not None:
                found[port.group] = found.get(port.group, False) or port.there
        return found

    @property
    def milliamps(self) -> int | None:
        """Return what all ports draw."""
        known = [port.milliamps for port in self.ports if port.milliamps is not None]
        return sum(known) if known else None


def _number(value: Any) -> float | None:
    """Read a number, also one with a unit."""
    if isinstance(value, bool) or value is None:
        return None
    found = re.match(r"\s*(-?\d+(?:\.\d+)?)", str(value))
    return float(found[1]) if found else None


def _tenths(data: dict[str, Any], *names: str) -> tuple[float, ...]:
    """Read values that are ten times as large. A sensor that is missing says 0."""
    values = [_number(data.get(name)) for name in names]
    return tuple(value / 10 for value in values if value)


def _degrees(value: Any) -> float | None:
    """Read the temperature of a processor. Boards without that say nonsense."""
    degrees = _number(value)
    return degrees / 10 if degrees and -400 <= degrees <= 1500 else None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _started(uptime: Any, before: Reading | None) -> datetime | None:
    """Return since when a board is on. That should not move with each answer."""
    if (seconds := _number(uptime)) is None:
        return None
    since = dt_util.utcnow().replace(microsecond=0) - timedelta(seconds=seconds)
    if before and before.started and abs(since - before.started) < timedelta(minutes=1):
        return before.started
    return since


def parse_answer(ask: str, data: dict[str, Any], before: Reading | None) -> Reading:
    """Read what FPP passes on, without anything else that is in it.

    The answer of a Falcon also has the password of its Wi-Fi.
    """
    status = str(data.get("status_name", "")).lower()
    if status == "unreachable":
        return Reading(there=False)
    if status == "password":
        return Reading(there=True, locked=True)
    if ask == FALCON_V3:
        volts = (_number(data.get("v1")), _number(data.get("v2")))
        return Reading(
            there=True,
            firmware=_text(data.get("fv")),
            voltages=tuple(value for value in volts if value),
        )
    if ask == FALCON_V4:
        page = _dict(data.get("P"))
        testing = page.get("TS")
        return Reading(
            there=True,
            firmware=_text(page.get("V")) or _text(page.get("FW")),
            started=_started(page.get("U"), before),
            temperatures=_tenths(page, "T1", "T2"),
            processor=_degrees(page.get("PT")),
            hot_at=_number(page.get("BS")),
            voltages=_tenths(page, "V1", "V2"),
            testing=None if testing is None else bool(_number(testing)),
        )
    if ask == GENIUS:
        system = _dict(data.get("system"))
        return Reading(
            there=True,
            firmware=_text(system.get("firmware_version")),
            started=_started(system.get("uptime_seconds"), before),
        )
    if ask == BALDRICK:
        # Newer firmware has a list of what can be updated. The board comes first.
        ota = _dict(data.get("ota"))
        parts = [ota, *map(_dict, _list(ota.get("updatable")))]
        new = next((part for part in parts if part.get("current_firmware_version")), {})
        current = _text(new.get("current_firmware_version"))
        available = _text(new.get("available_firmware_version"))
        testing = data.get("test_mode_active")
        return Reading(
            there=True,
            firmware=current,
            update=available if current and available != current else None,
            started=_started(data.get("uptime"), before),
            testing=None if testing is None else bool(testing),
            frame_rate=_number(data.get("frame_rate")),
        )
    return Reading(there=True)


def _text(value: Any) -> str | None:
    return str(value).strip() or None if isinstance(value, (str, int, float)) else None


def parse_falcon_ports(entries: list[Any]) -> tuple[Port, ...]:
    """Read the ports of a Falcon V5: those on the board, and on receivers."""
    ports = []
    for entry in map(_dict, entries):
        number, receiver = _number(entry.get("p")), _number(entry.get("r"))
        if number is None or receiver is None or not 0 <= receiver <= 6:
            continue
        # 2 is a receiver that is there, but that nobody set up. It sends nothing.
        if entry.get("X") == 2:
            continue
        there = entry.get("X") == 1
        if not receiver and not there:
            continue  # an output for receivers, or none at all
        amps = _number(entry.get("a"))
        ports.append(
            Port(
                int(number) + 1,
                chr(64 + int(receiver)) if receiver else "",
                int(amps) if there and amps is not None and amps >= 0 else None,
                FUSES.get(entry.get("f", -1)) if there else None,
                there,
            )
        )
    return tuple(ports)


class Strings(dict[str, int]):
    """The name and pixels of what is on a port.

    Those without a name are under "".
    """

    light = 0.0

    def put(self, name: str, pixels: int, brightness: float | None) -> None:
        """Add a string, with its brightness in percent."""
        self[name] = self.get(name, 0) + pixels
        share = 100 if brightness is None else min(max(brightness, 0), 100)
        self.light += pixels * share / 100


def with_strings(port: Port, strings: Strings) -> Port:
    """Return a port with what the setup says is on it."""
    named = {name: pixels for name, pixels in strings.items() if name}
    return replace(
        port,
        props=tuple(named),
        sizes=tuple(named.values()),
        pixels=sum(strings.values()),
        light=round(strings.light, 1),
    )


def parse_falcon_strings(entries: list[Any]) -> dict[tuple[int, int], Strings]:
    """Read the setup of a Falcon V4 or V5, by port and receiver.

    Receiver 0 is the board itself, 1 is A.
    """
    found: dict[tuple[int, int], Strings] = {}
    for entry in map(_dict, entries):
        port, receiver = _number(entry.get("p")), _number(entry.get("r", 0))
        pixels = _number(entry.get("n"))
        if port is None or port < 0 or receiver is None or not 0 <= receiver <= 6:
            continue
        if not pixels or pixels < 0:
            continue
        name = _text(entry.get("nm")) or ""
        # What the board calls a port until someone gives it a name
        if re.fullmatch(r"(port|string)\s*\d+", name, re.IGNORECASE):
            name = ""
        found.setdefault((int(port) + 1, int(receiver)), Strings()).put(
            name, int(pixels), _number(entry.get("b"))
        )
    return found


def join_falcon_ports(
    ports: tuple[Port, ...], strings: dict[tuple[int, int], Strings], new: bool
) -> tuple[Port, ...]:
    """Bring together what a Falcon measures and how it is set up."""
    joined = {}
    set_up = {((number - 1) // 4, receiver) for number, receiver in strings if receiver}
    for port in ports:
        receiver = ord(port.receiver) - 64 if port.receiver else 0
        plug = (port.number - 1) // 4, receiver
        if receiver and not port.there and plug not in set_up:
            continue  # Nobody expects one here.
        key = port.number, receiver
        joined[key] = with_strings(port, strings.get(key, Strings()))
    for (number, receiver), some in strings.items():
        if (number, receiver) not in joined:
            letter = chr(64 + receiver) if receiver else ""
            # A V4 does not hear from its receivers, and a V5 only from its own kind.
            port = Port(number, letter, there=None if receiver or new else True)
            joined[number, receiver] = with_strings(port, some)
    return tuple(port for _, port in sorted(joined.items()))


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _at(values: list[Any], index: int) -> Any:
    return values[index] if index < len(values) else None


def parse_genius_ports(
    state: dict[str, Any],
    setup: dict[str, Any],
    about: dict[str, Any],
    currents: dict[str, Any],
) -> tuple[Port, ...]:
    """Read the ports of a Genius, and those on its receivers.

    Its setup also has the password of the Wi-Fi. Take the ports, and no more.
    """
    outputs = [_dict(output) for output in _list(setup.get("outputs"))]
    device = _dict(about.get("system"))
    count = _number(state.get("number_of_local_outputs"))
    if count is None:
        count = _number(device.get("number_of_local_outputs"))
    # At most 32 so far. More than 64 is a mistake.
    local = min(int(count or 0), 64)
    raw = _list(currents.get("output_current_readings"))
    enabled = _list(currents.get("output_power_enabled"))
    good = _list(currents.get("output_power_good_states"))
    tells = device.get("has_per_port_power_good_reading") is True
    measures = device.get("has_current_monitoring") is not False
    model = str(device.get("model_code") or "").upper()
    calibration = _list(_dict(setup.get("system")).get("calibration_values"))
    bank = int(_number(device.get("outputs_per_bank")) or 0)

    def milliamps(index: int) -> int | None:
        value = _at(raw, index)
        # Without the model, nobody knows what the number means.
        if not model or not measures or type(value) not in (int, float):
            return None
        # An amplifier in front of a converter with 16 bits for 4.096 V, and a
        # resistor of 4 milliohms. The PRO boards have another amplifier.
        volts = max(value - (_number(_at(calibration, index)) or 0), 0) * 4.096 / 32768
        return round(volts / (125 if "PRO" in model else 50) / 0.004 * 1000)

    def fuse(index: int) -> str | None:
        output = _dict(_at(outputs, index))
        power = _at(enabled, index) if enabled else output.get("power_enabled")
        if power is False or output.get("disabled") is True:
            return OFF
        if not tells or type(_at(good, index)) is not bool:
            return None
        if good[index]:
            return GOOD
        if bank > 1:
            first = index // bank * bank
            others = range(first, min(first + bank, local, len(good)))
            if not any(good[i] for i in others if _at(enabled, i) is not False):
                return UNPOWERED
        return BLOWN

    ports = []
    for index in range(local):
        strings = _strings(_dict(_at(outputs, index)))
        state_of = fuse(index)
        if state_of == UNPOWERED and not strings:
            state_of = None  # An input that nobody needs
        port = Port(index + 1, milliamps=milliamps(index), fuse=state_of)
        ports.append(with_strings(port, strings.get(0, Strings())) if outputs else port)
    kinds = [_dict(port).get("type") for port in _list(setup.get("long_range_ports"))]
    for index, output in enumerate(outputs[local:], local):
        cable = _number(output.get("long_range_port_index"))
        if cable is not None and _at(kinds, int(cable)) == "dmx":
            continue
        if output.get("disabled") is True:
            continue
        ports += [
            with_strings(Port(index + 1, chr(65 + receiver), there=None), strings)
            for receiver, strings in sorted(_strings(output).items())
        ]
    return tuple(ports)


def _strings(output: dict[str, Any]) -> dict[int, Strings]:
    """Return what is on an output of a Genius, by the receiver from 0."""
    found: dict[int, Strings] = {}
    for string in map(_dict, _list(output.get("virtual_strings"))):

        def read(short: str, long: str, string: dict[str, Any] = string) -> int:
            return int(_number(string.get(short, string.get(long))) or 0)

        # "ec" sounds like the end channel, but it is a number of pixels.
        count = read("ec", "element_count") * max(read("gc", "group_count"), 1)
        receiver = read("ri", "receiver_index")
        if count <= 0 or not 0 <= receiver <= 5 or string.get("d") is True:
            continue
        name = _text(string.get("n", string.get("name"))) or ""
        found.setdefault(receiver, Strings()).put(
            name, count, _number(string.get("b", string.get("brightness")))
        )
    return found


def shape_of(value: Any) -> Any:
    """Return the names in an answer, with the kinds of values and not the values.

    For diagnostics: this is how someone with a board can show what it tells.
    """
    if isinstance(value, dict):
        return {str(key): shape_of(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [shape_of(value[0])] if value else []
    return type(value).__name__


def _question(name: str, page: int = 0) -> dict[str, Any]:
    # "Q" only asks. Changing something needs "S".
    return {"T": "Q", "M": name, "B": page, "E": 0, "I": 0, "P": {}}


# The only thing that this ever changes on a board: power for ports whose fuse has
# blown. The page of the board has a button for the same.
RESET_FUSES = {"T": "S", "M": "FR", "B": 0, "E": 0, "I": 0, "P": {}}
# It takes a moment until the ports tell.
RESET_TIME = 1


def can_reset(board: Board, reading: Reading) -> bool:
    """Return whether the fuses of a board can be reset from here."""
    return board.type_id in FALCON_V5 and reading.fused


@dataclass(slots=True)
class _Memory:
    """What to remember of a board from one time to the next."""

    misses: int = 0
    # Which receivers answered since Home Assistant started
    answered: set[str] = field(default_factory=set)
    # How to reach the board itself
    way: str | None = None
    try_again: datetime | None = None
    shape: Any = None
    # The last answers about the setup, and what it did not answer
    kept: dict[str, tuple[datetime, dict[str, Any]]] = field(default_factory=dict)
    refused: dict[str, datetime] = field(default_factory=dict)
    shapes: dict[str, Any] = field(default_factory=dict)


# By the entry of the player and the board: they stay when the entry reloads.
DATA_MEMORY: HassKey[dict[tuple[str, str], _Memory]] = HassKey(f"{DOMAIN}_boards")


@callback
def async_boards(entry: FppConfigEntry) -> list[Board]:
    """Return the boards in the show of a player."""
    return [Board(**item) for item in entry.options.get(CONF_BOARDS, [])]


@callback
def async_pinged(hass: HomeAssistant, address: str) -> bool | None:
    """Return whether FPP reaches an address that it sends colors to.

    It looks every 15 seconds, and has a warning when there is no answer.
    """
    there = None
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        data = entry.runtime_data
        status = data.status.data
        if not status.running or not data.status.last_update_success:
            continue
        for target in data.boards.sent.targets:
            if target.address != address or not target.watched:
                continue
            there = True
            for warning in (*status.warnings, *status.ignored_warnings):
                if warning.startswith("Cannot Ping") and address in warning.split():
                    return False
    return there


class FppBoards(DataUpdateCoordinator[dict[str, Reading]]):
    """Asks the player about the boards."""

    config_entry: FppConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FppConfigEntry,
        client: FppClient,
        system: FppSystemCoordinator,
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{entry.title} boards",
            update_interval=SELDOM,
            # What it found is not in the data, and the card follows that too.
            always_update=True,
        )
        self.data = {}
        self.client = client
        # The boards that FPP knows, by address
        self.found: dict[str, FppOther] = {}
        # Names and addresses of those with FPP
        self.with_fpp: set[str] = set()
        # Where this one sends colors
        self.sent = FppTargets()
        self._sent_at: datetime | None = None
        self._entry = entry
        self._system = system
        # The boards that tell on the side what is plugged in where
        self._reading: set[str] = set()
        self._memory = hass.data.setdefault(DATA_MEMORY, defaultdict(_Memory))

    def memory(self, key: str) -> _Memory:
        """Return what is known from before."""
        return self._memory[self._entry.entry_id, key]

    def address_of(self, board: Board) -> str:
        """Return where a board is now, if FPP can tell it by something else."""
        for other in self.found.values():
            if other.uuid and other.uuid == board.key:
                return other.address
        return board.address

    async def _async_update_data(self) -> dict[str, Reading]:
        boards = async_boards(self._entry)
        self.update_interval = INTERVAL if boards else SELDOM
        if not boards and self._system.data.info.mode == MODE_REMOTE:
            # The boards of a show belong to its player. But this one may pass on
            # some of the colors.
            with suppress(FppError):
                await self._async_read_targets()
            return {}
        try:
            await self._async_read_targets()
            others, self.with_fpp = await self.client.get_others()
            found = {item.address: item for item in others}
            # What moved may be in the list twice for a while.
            self.found = dict(
                sorted(found.items(), key=lambda item: item[1].last_seen or 0)[::-1]
            )
            return await self._async_read(self._recognize(boards))
        except FppError as err:
            # The password is for the other coordinators to ask for.
            raise UpdateFailed(str(err)) from err

    async def _async_read_targets(self) -> None:
        """Look where the show goes. That only changes when someone sets it up."""
        now = dt_util.utcnow()
        if self._sent_at and now - self._sent_at < SELDOM - SOON:
            return
        self.sent = await self.client.get_targets()
        self._sent_at = now

    @callback
    def _recognize(self, boards: list[Board]) -> list[Board]:
        """Look again at boards that FPP did not know when someone added them.

        It finds out what they are when they start, which may be later than FPP.
        """
        new = []
        for board in boards:
            other = self.found.get(self.address_of(board))
            if other and not maker_of(board.type_id) and maker_of(other.type_id):
                board = replace(board, type_id=other.type_id, model=other.model)
            new.append(board)
        if new != boards:
            options = {
                **self._entry.options,
                CONF_BOARDS: [asdict(board) for board in new],
            }
            self.hass.config_entries.async_update_entry(self._entry, options=options)
        return new

    async def _async_read(self, boards: list[Board]) -> dict[str, Reading]:
        kinds: dict[str, list[Board]] = defaultdict(list)
        data: dict[str, Reading] = {}
        for board in boards:
            if maker := maker_of(board.type_id):
                kinds[maker.ask].append(board)
            else:
                data[board.key] = Reading(there=async_pinged(self.hass, board.address))
        for ask, some in kinds.items():
            where = {board.key: self.address_of(board) for board in some}
            answers = await self.client.get_answers(ask, list(where.values()))
            for board in some:
                memory, before = self.memory(board.key), self.data.get(board.key)
                answer = _dict(answers.get(where[board.key]))
                reading = parse_answer(ask, answer, before)
                if not reading.there:
                    memory.misses += 1
                    if memory.misses < MISSES:
                        # That can be a moment on a busy network.
                        self.update_interval = SOON
                        reading = before or Reading()
                    data[board.key] = reading
                    continue
                memory.misses = 0
                memory.shape = shape_of(answer)
                if ask == FALCON_V4 and not reading.locked:
                    reading = await self._async_read_falcon(
                        board, where[board.key], answer, reading
                    )
                elif ask == GENIUS and not reading.locked:
                    reading = await self._async_read_genius(
                        board, where[board.key], answer, reading
                    )
                data[board.key] = reading
                if any(port.pixels is not None for port in reading.ports):
                    self.hass.data[DATA_SETUPS].async_remember(
                        self._entry, board.key, self._name_of(board), reading.ports
                    )
        return data

    async def _async_read_genius(
        self, board: Board, address: str, answer: dict[str, Any], reading: Reading
    ) -> Reading:
        """Get what FPP does not ask for: the ports, and the test mode."""
        state = _dict(answer.get("system"))
        answers = {
            path: await self._async_get(
                board, address, state.get("friendly_name"), path
            )
            for path in GENIUS_READS
        }
        testing = _dict(answers[GENIUS_TEST]).get("test_mode_enabled")
        return replace(
            reading,
            testing=testing if isinstance(testing, bool) else None,
            ports=parse_genius_ports(
                state,
                *(
                    _dict(answers[path])
                    for path in (GENIUS_SETUP, GENIUS_ABOUT, GENIUS_CURRENTS)
                ),
            ),
        )

    async def _async_get(
        self, board: Board, address: str, name: Any, path: str
    ) -> dict[str, Any] | None:
        """Read one of the addresses of a Genius."""
        assert path in GENIUS_READS
        memory, now = self.memory(board.key), dt_util.utcnow()
        since, last = memory.kept.get(path, (None, None))
        if since and now - since < KEEP.get(path, timedelta(0)):
            return last
        if path in memory.refused and now < memory.refused[path]:
            return None
        for way in (memory.way,) if memory.way else ("fpp", "direct"):
            if way == "fpp":
                text = await self.client.read_through(address, path)
            elif not await self._async_is_genius(address, name):
                continue
            else:
                text = await self._async_direct("GET", address, path)
            try:
                answer = json.loads(text or "")
            except ValueError:
                continue
            if isinstance(answer, dict):
                memory.way = way
                memory.kept[path] = now, answer
                memory.shapes[path] = shape_of(answer)
                memory.refused.pop(path, None)
                return answer
        if since:  # This way worked before, so look for another one.
            memory.way = None
        if since and now - since < KEEP.get(path, timedelta(0)) + STALE:
            return last
        # Older firmware does not know all of them.
        memory.refused[path] = now + RETRY
        return None

    async def _async_is_genius(self, address: str, name: Any) -> bool:
        """Return whether the board at an address is the one that FPP means."""
        try:
            data = json.loads(
                await self._async_direct("GET", address, "api/state") or ""
            )
        except ValueError:
            return False
        system = _dict(_dict(data).get("system"))
        return bool(name) and system.get("friendly_name") == name

    async def _async_read_falcon(
        self, board: Board, address: str, answer: dict[str, Any], reading: Reading
    ) -> Reading:
        """Get what FPP does not ask for: the other pages, and the ports."""
        name = _dict(answer.get("P")).get("N")
        if answer.get("F") == 0 and not reading.temperatures:
            pages = await self._async_ask(board, address, name, "ST", 1)
            if pages:
                more = parse_answer(FALCON_V4, {"P": _dict(pages[0].get("P"))}, None)
                reading = replace(
                    reading,
                    temperatures=more.temperatures,
                    processor=more.processor,
                    hot_at=more.hot_at,
                    voltages=more.voltages,
                    testing=more.testing,
                )
        ports: tuple[Port, ...] = ()
        if new := board.type_id in FALCON_V5:
            pages = await self._async_ask(board, address, name, "CQ")
            if pages is None:
                return replace(reading, closed=True)
            ports = parse_falcon_ports(_entries(pages))
        strings = self._strings_of(board, address, name)
        memory = self.memory(board.key)
        if memory.way is None and STRINGS in memory.refused:
            return replace(reading, closed=True)
        if strings is not None:
            ports = join_falcon_ports(ports, strings, new)
        elif STRINGS not in memory.refused:
            # Wait for the setup, which tells whether anyone expects them.
            ports = tuple(port for port in ports if port.there is not False)
        reading = replace(reading, ports=ports)
        answered = memory.answered
        receivers = reading.receivers
        answered.intersection_update(receivers)  # Some may not be set up any more.
        answered.update(name for name, there in receivers.items() if there)
        lost = tuple(sorted(name for name in answered if not receivers[name]))
        return replace(reading, lost=lost)

    @callback
    def _strings_of(
        self, board: Board, address: str, name: Any
    ) -> dict[tuple[int, int], Strings] | None:
        """Return what is plugged in where, as far as the board told.

        That can be more than a hundred answers, so it is read on the side.
        """
        memory, now = self.memory(board.key), dt_util.utcnow()
        since, last = memory.kept.get(STRINGS, (None, {}))
        # The first look is while the entry starts.
        data = getattr(self._entry, "runtime_data", None)
        playing = data is not None and data.status.data.state == STATE_PLAYING
        refused = memory.refused.get(STRINGS)
        if (
            board.key not in self._reading
            and not (since and (playing or now - since < KEEP_STRINGS))
            and not (refused and now < refused)
        ):
            self._reading.add(board.key)
            self._entry.async_create_background_task(
                self.hass,
                self._async_read_strings(board, address, name),
                f"fpp strings {self._entry.title}",
            )
        return parse_falcon_strings(last["A"]) if since else None

    async def _async_read_strings(self, board: Board, address: str, name: Any) -> None:
        """Ask what is plugged in where. This only asks."""
        memory = self.memory(board.key)
        try:
            # This may be more than some firmware tells, and that says nothing
            # about the way to the board.
            pages = await self._async_ask(
                board, address, name, STRINGS, most=MAX_STRING_PAGES, only_this=True
            )
        except FppError as err:
            LOGGER.debug("Could not ask %s for its strings: %s", board.name, err)
            pages = None
        finally:
            self._reading.discard(board.key)
        if not pages or not isinstance(_dict(pages[0].get("P")).get("A"), list):
            memory.refused[STRINGS] = dt_util.utcnow() + RETRY
            return
        memory.refused.pop(STRINGS, None)
        entries = _entries(pages)
        old = memory.kept.get(STRINGS)
        memory.kept[STRINGS] = dt_util.utcnow(), {"A": entries}
        memory.shapes[STRINGS] = shape_of(entries)
        if old is None or old[1]["A"] != entries:
            await self.async_request_refresh()

    def _name_of(self, board: Board) -> str:
        return async_name(self.hass, self._entry, board)

    async def async_pass_on(self, key: str) -> None:
        """Have FPP pass on the questions to a board, and ask them again."""
        board = next(item for item in async_boards(self._entry) if item.key == key)
        name = self._name_of(board)
        with tell_errors("Proxy Settings"):
            added = await self.client.pass_on(self.address_of(board), name)
        LOGGER.debug("FPP passes on questions to %s: %s", name, added)
        memory = self.memory(key)
        for pause in PASS_ON_PAUSES:
            await asyncio.sleep(pause)
            memory.way, memory.try_again = None, None
            memory.refused.pop(STRINGS, None)
            await self.async_refresh()
            reading = (self.data or {}).get(key)
            if self.last_update_success and reading and not reading.closed:
                return
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="still_closed" if added else "already_passed_on",
            translation_placeholders={"name": name},
        )

    async def async_reset_fuses(self, key: str) -> None:
        """Give power to the ports of a Falcon V5 whose fuses have blown."""
        board = next(item for item in async_boards(self._entry) if item.key == key)
        address, way = self.address_of(board), self.memory(key).way
        # Its ports were read this way, so it leads to the right board.
        text = None
        if way == "fpp":
            text = await self.client.ask_through(address, RESET_FUSES)
        elif way == "direct":
            text = await self._async_post(address, RESET_FUSES)
        try:
            done = _dict(json.loads(text or "")).get("R") == 200
        except ValueError:
            done = False
        if not done:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="board_failed",
                translation_placeholders={
                    "name": async_name(self.hass, self._entry, board)
                },
            )
        await asyncio.sleep(RESET_TIME)
        await self.async_refresh()

    async def _async_ask(
        self,
        board: Board,
        address: str,
        name: Any,
        what: str,
        first: int = 0,
        *,
        most: int = MAX_PAGES,
        only_this: bool = False,
    ) -> list[dict[str, Any]] | None:
        """Ask a Falcon itself for all pages from one on.

        If there is no answer, look for another way the next time, unless that says
        something about only this question.
        """
        memory = self.memory(board.key)
        now = dt_util.utcnow()
        if memory.way is None and memory.try_again and now < memory.try_again:
            return None
        # FPP is on the same network as the board, whatever that is. From here,
        # another device may have that address.
        for way in (memory.way,) if memory.way else ("fpp", "direct"):
            if way == "direct" and not await self._async_is(address, name):
                continue
            pages = await self._async_ask_pages(way, address, what, first, most)
            if pages is not None:
                memory.way = way
                return pages
        if not only_this:
            memory.way, memory.try_again = None, now + RETRY
        return None

    async def _async_is(self, address: str, name: Any) -> bool:
        """Return whether the board at an address is the one that FPP means."""
        pages = await self._async_ask_pages("direct", address, "ST", 0, 1)
        return bool(pages) and _dict(pages[0].get("P")).get("N") == name

    async def _async_ask_pages(
        self, way: str, address: str, what: str, first: int, most: int = MAX_PAGES
    ) -> list[dict[str, Any]] | None:
        pages: list[dict[str, Any]] = []
        for page in range(first, first + most):
            question = _question(what, page)
            if way == "fpp":
                text = await self.client.ask_through(address, question)
            else:
                text = await self._async_post(address, question)
            try:
                answer = _dict(json.loads(text or ""))
            except ValueError:
                return None
            if answer.get("R") != 200 or answer.get("M", what) != what:
                return None
            pages.append(answer)
            if answer.get("F") != 0:
                break
        return pages

    async def _async_post(self, address: str, question: dict[str, Any]) -> str | None:
        """Ask without FPP in between."""
        return await self._async_direct("POST", address, "api", question)

    async def _async_direct(
        self, method: str, address: str, path: str, question: Any = None
    ) -> str | None:
        try:
            async with async_get_clientsession(self.hass).request(
                method,
                URL.build(scheme="http", host=address, path=f"/{path}"),
                json=question,
                headers={"Connection": "close"},
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as response:
                text = await response.text(errors="replace")
                return text if response.ok else None
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            LOGGER.debug("No answer from %s: %s", address, err)
            return None

    @callback
    def describe(self) -> list[dict[str, Any]]:
        """Return what is good to know for diagnostics."""
        return [
            {
                "type_id": board.type_id,
                "model": board.model,
                "way": self.memory(board.key).way,
                "misses": self.memory(board.key).misses,
                "answer": self.memory(board.key).shape,
                "more": self.memory(board.key).shapes,
            }
            for board in async_boards(self._entry)
        ]


def _entries(pages: list[dict[str, Any]]) -> list[Any]:
    """Return the list that is spread over the pages of an answer."""
    return [entry for page in pages for entry in _list(_dict(page.get("P")).get("A"))]


def _ports(names: list[str]) -> str:
    """Name some ports, or say how many."""
    if len(names) > NAMED:
        return f"{len(names)} ports"
    return f"Port{'s' if len(names) > 1 else ''} {', '.join(names)}"


def _names(board: Board) -> set[str]:
    return {board.key, board.address}


# The receivers, and what gives them power


@callback
def async_board_receivers(
    hass: HomeAssistant, entry: FppConfigEntry, board: Board
) -> dict[str, list[str]]:
    """Return the receivers of a board with their props, also while it is off."""
    found = {
        f"{group['first']}-{group['last']} {group['receiver']}": [
            prop["name"]
            for port in group["ports"]
            for prop in port["props"]
            if prop["name"]
        ]
        for group in hass.data[DATA_SETUPS].async_groups(entry, board.key) or []
        if group["receiver"]
    }
    if entry.state is ConfigEntryState.LOADED:
        # Some tell that they are there, and not what is on them.
        reading = entry.runtime_data.boards.data.get(board.key) or Reading()
        for name in reading.receivers:
            found.setdefault(name, [])
    return {name: list(dict.fromkeys(props)) for name, props in found.items()}


@callback
def board_receiver_outlets(entry: FppConfigEntry, key: str) -> dict[str, str]:
    """Return the outlets that someone chose for the receivers of a board."""
    return entry.options.get(CONF_BOARD_RECEIVERS, {}).get(key, {})


@callback
def _dark_receivers(
    hass: HomeAssistant, entry: FppConfigEntry, board: Board
) -> dict[str, str]:
    """Return the receivers of a board without power, with the name of the outlet."""
    outlets = board_receiver_outlets(entry, board.key)
    dark = {}
    for receiver in async_board_receivers(hass, entry, board) if outlets else ():
        state = hass.states.get(outlets.get(receiver, ""))
        if state and state.state == STATE_OFF:
            dark[receiver] = state.name
    return dark


# The check before the show, and the show


@callback
def async_other_problems(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    is_starting: Callable[[str | None], bool],
) -> list[str]:
    """Return which boards do not show what FPP sends them."""
    problems = []
    readings = entry.runtime_data.boards.data
    for board in async_boards(entry):
        name, reading = async_name(hass, entry, board), readings.get(board.key)
        outlet = hass.states.get(board.outlet) if board.outlet else None
        if outlet and outlet.state == STATE_OFF:
            problems.append(f"{name} has no power: {outlet.name} is off")
            continue
        dark: dict[str, list[str]] = {}
        for receiver, off in _dark_receivers(hass, entry, board).items():
            dark.setdefault(off, []).append(receiver)
        problems += [
            f"Receiver {some[0]} of {name} has no power: {off} is off"
            if len(some) == 1
            else f"Receivers {', '.join(some)} of {name} have no power: {off} is off"
            for off, some in dark.items()
        ]
        if reading is None or reading.there is None:
            continue
        if not reading.there:
            if is_starting(board.outlet):
                problems.append(f"{name}{STILL_STARTING}")
            else:
                problems.append(f"{name} cannot be reached")
            continue
        if reading.testing:
            problems.append(f"{name} is in its test mode")
        if reading.too_hot:
            problems.append(f"{name} is too hot, so it dims its lights")
        if len(blown := reading.blown) > NAMED:
            problems.append(f"{len(blown)} fuses blown on {name}")
        else:
            problems += [f"Fuse blown on {name}: Port {port}" for port in blown]
        if unpowered := reading.unpowered:
            problems.append(f"No power on {name}: {_ports(unpowered)}")
        problems += [
            f"Receiver {receiver} of {name} does not answer any more"
            for receiver in reading.lost
            if not any(receiver in some for some in dark.values())
        ]
    return problems


@callback
def async_other_notes(hass: HomeAssistant, entry: FppConfigEntry) -> list[str]:
    """Return what else is worth knowing about the boards before a show."""
    notes = []
    readings = entry.runtime_data.boards.data
    for board in async_boards(entry):
        if not (reading := readings.get(board.key)) or not reading.there:
            continue
        dark = _dark_receivers(hass, entry, board)
        notes += [
            f"Receiver {receiver} of {async_name(hass, entry, board)} does not answer"
            for receiver, there in reading.receivers.items()
            if not there and receiver not in reading.lost and receiver not in dark
        ]
    return notes


# Entities

# Home Assistant 2027.8 only takes the ID of the device that another one is behind.
# The oldest version that this works with only takes what identifies it.
_TAKES_ID = (
    "via_device_id" in signature(dr.DeviceRegistry.async_get_or_create).parameters
)


def _connected_through(
    hass: HomeAssistant, entry: FppConfigEntry, base: str
) -> dict[str, Any]:
    """Return what tells that a board belongs to the player."""
    if not _TAKES_ID:
        return {"via_device": (DOMAIN, base)}
    player = find_device(hass, entry, base)
    return {"via_device_id": player.id} if player else {}


class FppBoardEntity(CoordinatorEntity[FppBoards]):
    """Something about a board, on a device of its own."""

    _attr_has_entity_name = True

    def __init__(self, entry: FppConfigEntry, base: str, board: Board, key: str):
        """Initialize."""
        super().__init__(entry.runtime_data.boards)
        self._board = board.key
        self._attr_unique_id = f"{base}_board_{board.key}_{key}"
        reading = self.coordinator.data.get(board.key)
        maker = maker_of(board.type_id)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, board_identifier(base, board.key))},
            name=board.name,
            manufacturer=maker.name if maker else None,
            model=board.model,
            sw_version=reading.firmware if reading else None,
            configuration_url=f"http://{board.address}",
            **_connected_through(self.coordinator.hass, entry, base),
        )

    @property
    def reading(self) -> Reading:
        """Return what the board said last."""
        return self.coordinator.data.get(self._board) or Reading()

    @property
    def available(self) -> bool:
        """Return whether the board tells anything."""
        return super().available and bool(self.reading.there)


def board_identifier(base: str, key: str) -> str:
    """Return what identifies the device of a board."""
    return f"{base}_board_{key}"


@callback
def async_name(hass: HomeAssistant, entry: FppConfigEntry, board: Board) -> str:
    """Return what people call a board."""
    identifier = board_identifier(entry.unique_id or entry.entry_id, board.key)
    device = find_device(hass, entry, identifier)
    return (device and device.name_by_user) or board.name


@callback
def async_remove_board(hass: HomeAssistant, entry: FppConfigEntry, key: str) -> None:
    """Forget a board, with its device and entities."""
    hass.data[DATA_SETUPS].async_forget(entry, key)
    name = board_identifier(entry.unique_id or entry.entry_id, key)
    if device := find_device(hass, entry, name):
        dr.async_get(hass).async_remove_device(device.id)


@callback
def async_follow_boards(
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    find: Callable[[Board, Reading], dict[str, Callable[[], Entity]]],
) -> None:
    """Add entities for what each board tells, also for boards that come later."""
    coordinator = entry.runtime_data.boards
    known: set[tuple[str, str]] = set()

    @callback
    def update() -> None:
        boards = async_boards(entry)
        there = {board.key for board in boards}
        # One that someone took out can come back.
        known.intersection_update({item for item in known if item[0] in there})
        new = []
        for board in boards:
            reading = coordinator.data.get(board.key)
            if reading is None:
                continue
            for key, create in find(board, reading).items():
                if (board.key, key) not in known:
                    known.add((board.key, key))
                    new.append(create())
        if new:
            async_add_entities(new)

    update()
    entry.async_on_unload(coordinator.async_add_listener(update))


async def async_change_board(
    hass: HomeAssistant, entry: FppConfigEntry, boards: list[dict[str, Any]]
) -> None:
    """Save the boards of a show, and look at them at once."""
    options = {k: v for k, v in entry.options.items() if k != CONF_BOARDS}
    if boards:
        options[CONF_BOARDS] = boards
    hass.config_entries.async_update_entry(entry, options=options)
    async with asyncio.timeout(20):
        await entry.runtime_data.boards.async_refresh()
