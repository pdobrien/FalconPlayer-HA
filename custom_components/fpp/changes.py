"""What changed on the ports since someone last looked at that.

After an upload from xLights, this tells which wires belong somewhere else now. It
compares names and pixels, for controllers with FPP and boards of other makers.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry

SAVE_DELAY = 10
# So many lines are enough for a list, and for a line in the logs
MOST = 40
NAMED = 2

# The name and pixels of a prop, and what is on each port in this order
type Prop = tuple[str | None, int]
type Setup = dict[str, list[Prop]]


def setup_of(groups: list[dict[str, Any]]) -> Setup:
    """Return what is on each port, without what does not matter for the wires."""
    return {
        port["name"]: [(prop["name"], prop["pixels"]) for prop in port["props"]]
        for group in groups
        for port in group["ports"]
    }


def _call(name: str | None) -> str:
    """Say "Tree, string 3" instead of what xLights calls it."""
    whole, dash, number = (name or "").rpartition("-str-")
    if dash and whole and number.isdecimal():
        return f"{whole}, string {number}"
    return name or "A prop without a name"


def _count(pixels: int) -> str:
    return f"{pixels} pixel{'' if pixels == 1 else 's'}"


def compare(old: Setup, new: Setup) -> list[str]:
    """Return what is different, one line for each prop."""
    lines: list[str] = []
    names = dict.fromkeys(
        name for setup in (new, old) for props in setup.values() for name, _ in props
    )
    moved: set[str] = set()
    for name in names:
        places = [
            Counter(
                (port, pixels)
                for port, props in setup.items()
                for other, pixels in props
                if other == name
            )
            for setup in (old, new)
        ]
        # The same thing in the same place is not worth a word.
        gone = sorted((places[0] - places[1]).elements(), key=_order)
        came = sorted((places[1] - places[0]).elements(), key=_order)
        moved |= {port for port, _ in (*gone, *came)}
        called = _call(name)
        for before in list(gone):
            same = [after for after in came if after[0] == before[0]]
            if same:
                gone.remove(before)
                came.remove(same[0])
                lines.append(
                    f"{called} on port {before[0]}: {_count(same[0][1])}, "
                    f"before {before[1]}"
                )
        while gone and came:
            before, after = gone.pop(0), came.pop(0)
            text = f"{called}: port {after[0]}, before port {before[0]}"
            if after[1] != before[1]:
                text += f". {_count(after[1])}, before {before[1]}"
            lines.append(text)
        lines += [f"{called} is new on port {port}, {_count(n)}" for port, n in came]
        lines += [f"{called} is not on port {port} any more" for port, _ in gone]
    for port, props in new.items():
        if port in moved or port not in old or props == old[port]:
            continue
        order = ", ".join(_call(name) for name, _ in props)
        lines.append(f"Port {port} has another order: {order}")
    return lines


def _order(place: tuple[str, int]) -> tuple[int, str]:
    number = place[0].rstrip("ABCDEF")
    return (int(number) if number.isdecimal() else 0, place[0])


def describe(name: str, lines: list[str]) -> str:
    """Return one line for the logs."""
    more = len(lines) - NAMED
    text = "; ".join(lines[:NAMED])
    if more > 0:
        text += f"; and {more} more"
    return f"The setup of the ports of {name} changed. {text}"


@callback
def log_changes(
    hass: HomeAssistant, entry: FppConfigEntry, name: str, lines: list[str]
) -> None:
    """Put changes into the logs of the shows that a controller is a part of."""
    from .check import DATA_CHECKS
    from .journal import DATA_JOURNALS, FPP

    for player in hass.data[DATA_CHECKS].players(entry):
        hass.data[DATA_JOURNALS].async_add(player, FPP, False, describe(name, lines))


class SetupChanges:
    """Remembers how the ports were when someone last said that it is fine."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.changes")
        # By the entry, and then the key of a board, or nothing for FPP itself
        self._known: dict[str, dict[str, dict[str, Any]]] = {}

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, known in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = known

    @callback
    def async_look(
        self, entry: FppConfigEntry, key: str, groups: list[dict[str, Any]] | None
    ) -> list[str]:
        """Take over a setup, and return what changed since the last one."""
        setup = setup_of(groups or [])
        if not setup:
            return []  # FPP may not have read its setup yet.
        known = self._known.setdefault(entry.entry_id, {})
        if key not in known:
            known[key] = {"fine": setup, "now": setup, "at": None}
            self._save()
            return []
        before = _read(known[key]["now"])
        if before == setup:
            return []
        known[key]["now"] = setup
        known[key]["at"] = dt_util.utcnow().isoformat()
        self._save()
        return compare(before, setup)

    @callback
    def async_describe(self, entry: FppConfigEntry, key: str) -> dict[str, Any] | None:
        """Return what changed since someone said that it is fine, for the card."""
        known = self._known.get(entry.entry_id, {}).get(key)
        if not known or not known["at"]:
            return None
        lines = compare(_read(known["fine"]), _read(known["now"]))
        if not lines:
            return None
        at: datetime | None = dt_util.parse_datetime(known["at"])
        return {
            "at": at.timestamp() if at else None,
            "lines": lines[:MOST],
            "more": max(len(lines) - MOST, 0),
        }

    @callback
    def async_accept(self, entry: FppConfigEntry, key: str) -> None:
        """Take the setup as it is for fine."""
        if known := self._known.get(entry.entry_id, {}).get(key):
            known["fine"], known["at"] = known["now"], None
            self._save()

    @callback
    def async_forget(self, entry: FppConfigEntry, key: str | None = None) -> None:
        """Forget a board, or a controller with all of its boards."""
        if key is None:
            gone = self._known.pop(entry.entry_id, None)
        else:
            gone = self._known.get(entry.entry_id, {}).pop(key, None)
        if gone is not None:
            self._save()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: self._known, SAVE_DELAY)


def _read(saved: dict[str, Any]) -> Setup:
    """Return a setup that may come from disk, where tuples become lists."""
    return {
        port: [(name, pixels) for name, pixels in props]
        for port, props in saved.items()
    }


DATA_CHANGES: HassKey[SetupChanges] = HassKey(f"{DOMAIN}_changes")
