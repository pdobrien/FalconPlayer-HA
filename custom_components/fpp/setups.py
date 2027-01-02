"""What is plugged in where on the boards of other makers, by their own setup.

Remembered, because these boards are often off when someone looks at the map or
chooses an outlet. It has the same shape as the wiring of a controller with FPP.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

from .changes import DATA_CHANGES, log_changes
from .const import DOMAIN

if TYPE_CHECKING:
    from .boards import Port
    from .coordinator import FppConfigEntry

SAVE_DELAY = 10


def groups_of(ports: Iterable[Port]) -> list[dict[str, Any]]:
    """Return the ports with something on them, by the receiver that they are on."""
    groups: dict[str, dict[str, Any]] = {}
    for port in sorted(ports, key=lambda port: (port.receiver, port.number)):
        if not port.pixels:
            continue
        first = (port.number - 1) // 4 * 4 + 1
        group = groups.setdefault(
            port.group,
            {
                "title": None,
                "receiver": port.receiver or None,
                "kind": None,
                "first": first if port.receiver else None,
                "last": first + 3 if port.receiver else None,
                "ports": [],
            },
        )
        props = [
            {"name": name, "pixels": pixels}
            for name, pixels in zip(port.props, port.sizes, strict=True)
        ]
        if rest := port.pixels - sum(port.sizes):
            props.append({"name": None, "pixels": rest})
        group["ports"].append(
            {"name": port.name, "label": None, "props": props, "light": port.light}
        )
    return sorted(
        groups.values(),
        key=lambda group: (group["first"] or 0, group["receiver"] or ""),
    )


class SetupStore:
    """The ports of these boards, by the controller that sends to them."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.boards")
        self._known: dict[str, dict[str, list[dict[str, Any]]]] = {}

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, boards in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = boards

    @callback
    def async_groups(
        self, entry: FppConfigEntry, key: str
    ) -> list[dict[str, Any]] | None:
        """Return the ports of a board, or None if it never told."""
        return self._known.get(entry.entry_id, {}).get(key)

    @callback
    def async_remember(
        self, entry: FppConfigEntry, key: str, name: str, ports: Iterable[Port]
    ) -> None:
        """Keep what a board tells."""
        groups = groups_of(ports)
        if changed := self._hass.data[DATA_CHANGES].async_look(entry, key, groups):
            log_changes(self._hass, entry, name, changed)
        boards = self._known.setdefault(entry.entry_id, {})
        if boards.get(key) != groups:
            boards[key] = groups
            self._save()

    @callback
    def async_forget(self, entry: FppConfigEntry, key: str | None = None) -> None:
        """Forget a board, or all of a controller."""
        if key is None:
            gone = self._known.pop(entry.entry_id, None)
        else:
            gone = self._known.get(entry.entry_id, {}).pop(key, None)
        if gone is not None:
            self._save()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: self._known, SAVE_DELAY)


DATA_SETUPS: HassKey[SetupStore] = HassKey(f"{DOMAIN}_setups")
