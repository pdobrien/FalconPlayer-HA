"""Controllers of other makers that FPP sends the show to.

Falcon, Genius, Baldrick and others run their own firmware, so they are not in
Home Assistant like the controllers with FPP.  But FPP finds them, and passes on
what they say about themselves.  So they are read through the player, which also
works on a network that only the controllers are on.

Nothing here changes anything on such a board.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import json
import re
from typing import TYPE_CHECKING, Any, NamedTuple

import aiohttp
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant, callback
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

from .api import FppClient, FppError, FppOther
from .const import CONF_BOARDS, DOMAIN, LOGGER, MODE_REMOTE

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
TIMEOUT = aiohttp.ClientTimeout(total=8)
# When there is no way to a board's own questions, try again after this long.
RETRY = timedelta(minutes=10)
# Name this many blown fuses
NAMED = 3

GOOD, OFF, BLOWN = "good", "off", "blown"
FUSES = {0: GOOD, 1: OFF, 2: BLOWN}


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
    # Whether the receiver answers
    there: bool = True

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
    firmware: str | None = None
    update: str | None = None
    started: datetime | None = None
    temperatures: tuple[float, ...] = ()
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
    def receivers(self) -> dict[str, bool]:
        """Return the receivers, and whether they answer."""
        found: dict[str, bool] = {}
        for port in self.ports:
            if port.receiver:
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
        new = _dict(data.get("ota"))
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


# By the entry of the player and the board: they stay when the entry reloads.
DATA_MEMORY: HassKey[dict[tuple[str, str], _Memory]] = HassKey(f"{DOMAIN}_boards")


@callback
def async_boards(entry: FppConfigEntry) -> list[Board]:
    """Return the boards in the show of a player."""
    return [Board(**item) for item in entry.options.get(CONF_BOARDS, [])]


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
            always_update=False,
        )
        self.data = {}
        self.client = client
        # The boards that FPP knows, by address
        self.found: dict[str, FppOther] = {}
        self._entry = entry
        self._system = system
        self._memory = hass.data.setdefault(DATA_MEMORY, defaultdict(_Memory))

    def memory(self, key: str) -> _Memory:
        """Return what is known from before."""
        return self._memory[self._entry.entry_id, key]

    @callback
    def async_offers(self) -> list[FppOther]:
        """Return the boards that are not part of the show yet."""
        taken = {
            name for board in async_boards(self._entry) for name in _names(board)
        } | {self.address_of(board) for board in async_boards(self._entry)}
        return sorted(
            (
                other
                for other in self.found.values()
                if maker_of(other.type_id) and not taken & {other.address, other.uuid}
            ),
            key=lambda other: other.name.casefold(),
        )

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
            return {}  # The boards of a show belong to its player.
        try:
            found = {item.address: item for item in await self.client.get_others()}
            # What moved may be in the list twice for a while.
            self.found = dict(
                sorted(found.items(), key=lambda item: item[1].last_seen or 0)[::-1]
            )
            return await self._async_read(boards)
        except FppError as err:
            # The password is for the other coordinators to ask for.
            raise UpdateFailed(str(err)) from err

    async def _async_read(self, boards: list[Board]) -> dict[str, Reading]:
        kinds: dict[str, list[Board]] = defaultdict(list)
        for board in boards:
            if maker := maker_of(board.type_id):
                kinds[maker.ask].append(board)
        data: dict[str, Reading] = {}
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
                data[board.key] = reading
        return data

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
                    hot_at=more.hot_at,
                    voltages=more.voltages,
                    testing=more.testing,
                )
        if board.type_id not in FALCON_V5:
            return reading
        pages = await self._async_ask(board, address, name, "CQ")
        if pages is None:
            return reading
        entries = [
            entry for page in pages for entry in _dict(page.get("P")).get("A") or []
        ]
        reading = replace(reading, ports=parse_falcon_ports(entries))
        answered = self.memory(board.key).answered
        receivers = reading.receivers
        answered.intersection_update(receivers)  # Some may not be set up any more.
        answered.update(name for name, there in receivers.items() if there)
        lost = tuple(sorted(name for name in answered if not receivers[name]))
        return replace(reading, lost=lost)

    async def _async_ask(
        self, board: Board, address: str, name: Any, what: str, first: int = 0
    ) -> list[dict[str, Any]] | None:
        """Ask a Falcon itself for all pages from one on."""
        memory = self.memory(board.key)
        now = dt_util.utcnow()
        if memory.way is None and memory.try_again and now < memory.try_again:
            return None
        # FPP is on the same network as the board, whatever that is. From here,
        # another device may have that address.
        for way in (memory.way,) if memory.way else ("fpp", "direct"):
            if way == "direct" and not await self._async_is(address, name):
                continue
            pages = await self._async_ask_pages(way, address, what, first)
            if pages is not None:
                memory.way = way
                return pages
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
        try:
            async with async_get_clientsession(self.hass).post(
                URL.build(scheme="http", host=address, path="/api"),
                json=question,
                headers={"Connection": "close"},
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as response:
                return await response.text(errors="replace")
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
            }
            for board in async_boards(self._entry)
        ]


def _names(board: Board) -> set[str]:
    return {board.key, board.address}


# The check before the show, and the show


@callback
def async_other_problems(hass: HomeAssistant, entry: FppConfigEntry) -> list[str]:
    """Return which boards do not show what FPP sends them."""
    problems = []
    readings = entry.runtime_data.boards.data
    for board in async_boards(entry):
        name, reading = async_name(hass, entry, board), readings.get(board.key)
        outlet = hass.states.get(board.outlet) if board.outlet else None
        if outlet and outlet.state == STATE_OFF:
            problems.append(f"{name} has no power: {outlet.name} is off")
            continue
        if reading is None or reading.there is None:
            continue
        if not reading.there:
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
        problems += [
            f"Receiver {receiver} of {name} does not answer any more"
            for receiver in reading.lost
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
        notes += [
            f"Receiver {receiver} of {async_name(hass, entry, board)} does not answer"
            for receiver, there in reading.receivers.items()
            if not there and receiver not in reading.lost
        ]
    return notes


# Entities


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
            identifiers={board_identifier(base, board.key)},
            name=board.name,
            manufacturer=maker.name if maker else None,
            model=board.model,
            sw_version=reading.firmware if reading else None,
            configuration_url=f"http://{board.address}",
            via_device=(DOMAIN, base),
        )

    @property
    def reading(self) -> Reading:
        """Return what the board said last."""
        return self.coordinator.data.get(self._board) or Reading()

    @property
    def available(self) -> bool:
        """Return whether the board tells anything."""
        return super().available and bool(self.reading.there)


def board_identifier(base: str, key: str) -> tuple[str, str]:
    """Return what identifies the device of a board."""
    return DOMAIN, f"{base}_board_{key}"


@callback
def async_name(hass: HomeAssistant, entry: FppConfigEntry, board: Board) -> str:
    """Return what people call a board."""
    identifier = board_identifier(entry.unique_id or entry.entry_id, board.key)
    device = dr.async_get(hass).async_get_device(identifiers={identifier})
    return (device and device.name_by_user) or board.name


@callback
def async_remove_board(hass: HomeAssistant, base: str, key: str) -> None:
    """Forget the device of a board, with its entities."""
    registry = dr.async_get(hass)
    if device := registry.async_get_device(identifiers={board_identifier(base, key)}):
        registry.async_remove_device(device.id)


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
