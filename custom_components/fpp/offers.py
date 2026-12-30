"""Controllers that get the show, and that nobody added to it here yet.

FPP has a list of the addresses that it sends colors to, and looks what is there.
So people do not have to know about any of this: the card asks them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from yarl import URL

from .api import FppOther, FppTarget
from .boards import async_boards, async_pinged, maker_of
from .const import CONF_LEFT_OUT, DOMAIN
from .coordinator import FppConfigEntry
from .entity import is_remote
from .wled import WLED, async_boards as async_wled_boards, async_name

WLED_TYPE = 0xFB

BOARD = "board"
# Something that FPP does not know. It can only tell whether it is there.
UNKNOWN = "unknown"
WLED_BOARD = "wled"
# A WLED board that is not in Home Assistant yet
NEW_WLED = "new_wled"


@dataclass(frozen=True, slots=True)
class Offer:
    """A controller that is not part of the show here."""

    kind: str
    # What to call it when someone decides: a device, an ID or an address
    key: str
    name: str
    model: str | None = None
    address: str | None = None
    type_id: int = 0
    # Whether it gets the show, as far as FPP can tell
    wanted: bool = False
    # Everything that it is known by
    names: frozenset[str] = frozenset()

    def as_dict(self) -> dict[str, Any]:
        """Return what the card needs."""
        return {
            "kind": self.kind,
            "key": self.key,
            "name": self.name,
            "model": self.model,
            "address": self.address,
        }


def plain(host: str | None) -> str:
    """Return a name or address in the same way each time."""
    return (host or "").strip().rstrip(".").lower().removesuffix(".local")


def _mac(value: str | None) -> str:
    """Return the hardware address in an ID, as FPP 10 makes them."""
    kind, _, address = (value or "").partition(":")
    return address.replace(":", "").lower() if kind == "MAC" else ""


@callback
def _async_players(hass: HomeAssistant) -> list[FppConfigEntry]:
    return [
        entry
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
        if not is_remote(entry)
    ]


@callback
def async_targets(hass: HomeAssistant, entry: FppConfigEntry) -> list[FppTarget]:
    """Return where a player and its remotes send colors, with the name of each."""
    sources = [entry]
    if entry in _async_players(hass)[:1]:
        # Nobody can tell which player a remote follows. Mostly there is just one.
        sources += [
            other
            for other in hass.config_entries.async_loaded_entries(DOMAIN)
            if is_remote(other) and other is not entry
        ]
    found: dict[str, FppTarget] = {}
    for source in sources:
        for target in source.runtime_data.boards.sent.targets:
            found.setdefault(plain(target.address), target)
    return list(found.values())


@callback
def _async_taken(hass: HomeAssistant) -> set[str]:
    """Return what is in a show already, or a controller of its own here."""
    taken: set[str] = set()
    for entry in hass.config_entries.async_entries(DOMAIN):
        for board in async_boards(entry):
            taken |= {board.key, plain(board.address)}
            if entry.state is ConfigEntryState.LOADED:
                taken.add(plain(entry.runtime_data.boards.address_of(board)))
        taken |= {board.device for board in async_wled_boards(hass, entry)}
        taken.add(plain(URL(entry.data[CONF_URL]).host))
        if entry.state is ConfigEntryState.LOADED:
            taken |= {plain(item) for item in entry.runtime_data.boards.with_fpp}
    return taken - {""}


@callback
def _async_wled_names(hass: HomeAssistant) -> dict[str, set[str]]:
    """Return what the WLED boards of Home Assistant are known by, by device."""
    found: dict[str, set[str]] = {}
    registry = dr.async_get(hass)
    for entry in hass.config_entries.async_entries(WLED, include_ignore=False):
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            names = {plain(entry.data.get("host"))}
            if device.configuration_url:
                names.add(plain(URL(device.configuration_url).host))
            names |= {
                item[1].replace(":", "").lower()
                for item in device.identifiers
                if item[0] == WLED
            }
            found[device.id] = names - {""}
    return found


@callback
def async_offers(hass: HomeAssistant, entry: FppConfigEntry) -> list[Offer]:
    """Return the controllers that could be added to the show of a player."""
    if entry.state is not ConfigEntryState.LOADED or is_remote(entry):
        return []
    boards = entry.runtime_data.boards
    targets = {plain(item.address): item for item in async_targets(hass, entry)}
    taken, left_out = _async_taken(hass), set(entry.options.get(CONF_LEFT_OUT, []))
    here = _async_wled_names(hass)
    offers: dict[str, Offer] = {}
    seen: set[str] = set()

    def offer(new: Offer) -> None:
        if new.names & taken:
            return
        if new.names & left_out:
            new = replace(new, wanted=False)
        # One that is there twice, because it has two addresses
        if (old := offers.get(new.key)) is None or (new.wanted and not old.wanted):
            offers[new.key] = new

    def offer_wled(names: Iterable[str], other: FppOther | None, name: str) -> None:
        known = {item for item in names if item}
        for device, called in here.items():
            if known & called:
                offer(
                    Offer(
                        WLED_BOARD,
                        device,
                        async_name(hass, device),
                        model="WLED",
                        address=other.address if other else None,
                        wanted=True,
                        names=frozenset({device, *known}),
                    )
                )
                return
        if other:
            offer(
                Offer(
                    NEW_WLED,
                    other.uuid or other.address,
                    name,
                    model="WLED",
                    address=other.address,
                    type_id=other.type_id,
                    wanted=True,
                    names=frozenset(known | {other.uuid or other.address}),
                )
            )

    for other in boards.found.values():
        names = {plain(other.address), plain(other.name)}
        target = next((targets[name] for name in names if name in targets), None)
        if target:
            seen |= names
        # Without a name of its own, FPP repeats the address or the model.
        named = other.name not in (other.address, other.model)
        name = other.name if named or not target else target.name or other.name
        if other.type_id == WLED_TYPE:
            if target:
                offer_wled({*names, _mac(other.uuid)}, other, name)
            continue
        maker = maker_of(other.type_id)
        if not maker and not target:
            continue  # Such as a computer with software for shows
        offer(
            Offer(
                BOARD if maker else UNKNOWN,
                other.uuid or other.address,
                name,
                model=other.model,
                address=other.address,
                type_id=other.type_id,
                wanted=bool(target or other.follows or boards.sent.everyone),
                names=frozenset(
                    {plain(other.address), other.uuid or plain(other.address)}
                ),
            )
        )

    for address, target in targets.items():
        if address in seen:
            continue
        if any(address in called for called in here.values()):
            offer_wled({address}, None, target.name or target.address)
            continue
        if async_pinged(hass, target.address) is False:
            continue  # Once it is there, FPP may find out what it is.
        offer(
            Offer(
                UNKNOWN,
                target.address,
                target.name or target.address,
                address=target.address,
                wanted=True,
                names=frozenset({address}),
            )
        )
    return sorted(offers.values(), key=lambda item: item.name.casefold())


@callback
def async_leave_out(
    options: dict[str, Any], names: Iterable[str], left_out: bool
) -> dict[str, Any]:
    """Return options that remember not to ask about something, or to ask again."""
    old, some = set(options.get(CONF_LEFT_OUT, [])), {name for name in names if name}
    new = old | some if left_out else old - some
    rest = {key: value for key, value in options.items() if key != CONF_LEFT_OUT}
    return rest | ({CONF_LEFT_OUT: sorted(new)} if new else {})
