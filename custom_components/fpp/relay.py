"""Asks the other controllers about one that Home Assistant cannot reach.

Often only the Wi-Fi of a controller is gone, and it goes on playing. The others
still hear it on the network of the show, and FPP can ask one for another.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FppError, FppStatus
from .const import ACTIVE_STATES, DOMAIN, LOGGER, STATE_PAUSED
from .coordinator import FppConfigEntry
from .power import outlet_that_is_off

INTERVAL = timedelta(seconds=15)
# Without an answer, ask less and less often: it may be off for days.
LONGEST = timedelta(minutes=5)
# One answer that is missing says little.
MISSES = 2

# Someone wants to use the controller, whether it is there or not.
WANTED = (
    ConfigEntryState.LOADED,
    ConfigEntryState.SETUP_IN_PROGRESS,
    ConfigEntryState.SETUP_RETRY,
)


@dataclass(frozen=True, slots=True)
class Heard:
    """What another controller knows about one that is out of reach."""

    # The name of the one that knows
    by: str
    status: FppStatus

    @property
    def plays(self) -> bool:
        """Return whether a show goes on."""
        return self.status.state in ACTIVE_STATES or self.status.state == STATE_PAUSED

    def as_dict(self) -> dict[str, Any]:
        """Return what the card shows."""
        name = self.status.sequence or self.status.song or ""
        return {
            "by": self.by,
            "running": self.status.running,
            "plays": self.plays,
            "playing": name.rsplit(".", 1)[0] if self.plays else None,
            "warnings": list(self.status.warnings),
        }


@dataclass(slots=True)
class _Lost:
    """A controller that is out of reach."""

    heard: Heard | None = None
    misses: int = 0
    again: datetime = field(default_factory=dt_util.utcnow)


def is_there(entry: FppConfigEntry) -> bool:
    """Return whether a controller can be reached."""
    return (
        entry.state is ConfigEntryState.LOADED
        and entry.runtime_data.status.last_update_success
    )


class Relay:
    """Keeps asking, as long as a controller is out of reach."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._lost: dict[str, _Lost] = {}
        self._busy = False
        self._listeners: list[Callable[[], None]] = []
        async_track_time_interval(
            hass, self.async_look, INTERVAL, cancel_on_shutdown=True
        )

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell a dashboard card about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def get(self, entry: FppConfigEntry) -> Heard | None:
        """Return what is known about a controller that is out of reach."""
        lost = self._lost.get(entry.entry_id)
        return lost.heard if lost and not is_there(entry) else None

    async def async_look(self, _: datetime) -> None:
        """Ask about all that are out of reach."""
        if self._busy:
            return
        self._busy = True
        before = {key: lost.heard for key, lost in self._lost.items() if lost.heard}
        try:
            await self._async_ask_all()
        finally:
            self._busy = False
        after = {key: lost.heard for key, lost in self._lost.items() if lost.heard}
        if before != after:
            for update in list(self._listeners):
                update()

    async def _async_ask_all(self) -> None:
        entries: list[FppConfigEntry] = self._hass.config_entries.async_entries(
            DOMAIN, include_ignore=False, include_disabled=False
        )
        missing = {
            entry.entry_id: entry
            for entry in entries
            if entry.state in WANTED
            and not is_there(entry)
            and not outlet_that_is_off(self._hass, entry)
        }
        self._lost = {key: lost for key, lost in self._lost.items() if key in missing}
        others = [
            entry
            for entry in entries
            if is_there(entry) and entry.runtime_data.status.data.running
        ]
        for key, entry in missing.items():
            lost = self._lost.setdefault(key, _Lost())
            now = dt_util.utcnow()
            if now < lost.again:
                continue
            if heard := await self._async_ask(entry, others):
                lost.heard, lost.misses, lost.again = heard, 0, now
                continue
            lost.misses += 1
            if lost.misses >= MISSES:
                lost.heard = None
                lost.again = now + min(INTERVAL * 2 ** min(lost.misses, 9), LONGEST)

    async def _async_ask(
        self, entry: FppConfigEntry, others: list[FppConfigEntry]
    ) -> Heard | None:
        for other in others:
            try:
                status = await other.runtime_data.client.get_status_of(entry.unique_id)
            except FppError as err:
                LOGGER.debug("%s knows nothing: %s", other.title, err)
                continue
            if status:
                return Heard(other.title, status)
        return None


DATA_RELAY: HassKey[Relay] = HassKey(f"{DOMAIN}_relay")


def out_of_reach(hass: HomeAssistant, entry: FppConfigEntry) -> list[str]:
    """Return the problems of a controller that Home Assistant cannot reach."""
    text = f"{entry.title} cannot be reached"
    if not (heard := hass.data[DATA_RELAY].get(entry)):
        return [text]
    if not heard.status.running:
        return [text, f"FPP is not running on {entry.title}"]
    how = "still plays" if heard.plays else "is on"
    problems = [f"{text}, but it {how}. Look at its Wi-Fi or its cable"]
    return problems + stalled(entry, heard.status)


def stalled(entry: FppConfigEntry, status: FppStatus) -> list[str]:
    """Return whether FPP hangs. The lights stay dark then, or do not move."""
    warnings = status.warnings + status.ignored_warnings
    if any("main loop is stalled" in warning for warning in warnings):
        return [f"FPP hangs on {entry.title}"]
    return []


def is_still_there(key: str, problems: Iterable[str]) -> bool:
    """Return whether a problem only got better or worse, and is not solved."""
    return any(_base(other) == _base(key) for other in problems)


def _base(problem: str) -> str:
    return problem.split(", but it ")[0]
