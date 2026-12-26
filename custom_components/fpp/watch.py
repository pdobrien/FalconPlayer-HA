"""Watches a show, and tells when something goes wrong."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.const import STATE_ON
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .alerts import async_send, wants
from .check import (
    DATA_CHECKS,
    controller_problems,
    is_there,
    service_problems,
    without_minutes,
)
from .const import (
    CONF_ALERT_PROBLEMS,
    DOMAIN,
    STATE_IDLE,
    STATE_PAUSED,
    STATE_PLAYING,
    STATE_TESTING,
)
from .coordinator import FppConfigEntry
from .entity import base_id

INTERVAL = timedelta(seconds=15)
# Short interruptions are not worth a message, and neither is their end.
LASTING = timedelta(minutes=1)


@callback
def async_watch_show(hass: HomeAssistant, entry: FppConfigEntry) -> CALLBACK_TYPE:
    """Watch the shows of a player, if someone wants to know."""
    if not wants(entry, CONF_ALERT_PROBLEMS):
        return lambda: None
    watch = ShowWatch(hass, entry)
    return async_track_time_interval(hass, watch.async_look, INTERVAL)


class ShowWatch:
    """Remembers the problems of the current show."""

    def __init__(self, hass: HomeAssistant, entry: FppConfigEntry) -> None:
        """Initialize."""
        self._hass = hass
        self._entry = entry
        self._running = False
        self._idle_since: datetime | None = None
        # Since when each problem is there, and since when a told one is not
        self._seen: dict[str, datetime] = {}
        self._gone: dict[str, datetime] = {}
        self._told: dict[str, str] = {}

    @callback
    def async_look(self, _: datetime) -> None:
        """Compare with the last time."""
        now = dt_util.utcnow()
        there = is_there(self._entry)
        if there:
            state = self._entry.runtime_data.status.data.state
            if state in (STATE_PLAYING, STATE_PAUSED):
                self._running, self._idle_since = True, None
            elif state in (STATE_IDLE, STATE_TESTING):
                # Between two playlists, FPP is idle for a moment.
                self._idle_since = self._idle_since or now
                if now - self._idle_since >= LASTING:
                    self._running = False
        if not self._running:
            # The show is over. Turning everything off now is no problem.
            self._seen, self._gone, self._told = {}, {}, {}
            return

        problems = {without_minutes(text): text for text in self._problems(there)}
        self._seen = {key: self._seen.get(key, now) for key in problems}
        new = [
            key
            for key, since in self._seen.items()
            if key not in self._told and now - since >= LASTING
        ]
        solved = []
        # While the player is away, nobody knows about the rest.
        if there:
            self._gone = {
                key: self._gone.get(key, now)
                for key in self._told
                if key not in problems
            }
            solved = [
                key for key, since in self._gone.items() if now - since >= LASTING
            ]
        if new:
            self._told |= {key: problems[key] for key in new}
            self._send("Light show problem", [problems[key] for key in new])
        if solved:
            self._send("Light show: solved", [self._told.pop(key) for key in solved])

    def _send(self, title: str, lines: list[str]) -> None:
        async_send(self._hass, self._entry, CONF_ALERT_PROBLEMS, title, lines)

    def _problems(self, there: bool) -> list[str]:
        entries = self._hass.data[DATA_CHECKS].controllers(self._entry)
        problems = controller_problems(entries)[0]
        if not there:
            return problems
        registry = er.async_get(self._hass)
        for entry in entries:
            entity_id = registry.async_get_entity_id(
                "binary_sensor", DOMAIN, f"{base_id(entry)}_out_of_step"
            )
            state = self._hass.states.get(entity_id) if entity_id else None
            if state and state.state == STATE_ON:
                problems.append(
                    f"{entry.title} does not play along with {self._entry.title}"
                )
        return problems + service_problems(self._entry)
