"""Watches a show, and tells when something goes wrong."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.const import STATE_ON
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .alerts import async_send, async_send_falcon
from .check import (
    DATA_CHECKS,
    controller_problems,
    falcon_lost,
    is_there,
    service_problems,
    without_minutes,
)
from .const import (
    CONF_ALERT_PROBLEMS,
    CONF_ALERT_REMOTE_FALCON,
    DOMAIN,
    EVENT_SHOW_PROBLEM,
    STATE_IDLE,
    STATE_PAUSED,
    STATE_PLAYING,
    STATE_TESTING,
    STILL_STARTING,
)
from .coordinator import FppConfigEntry
from .entity import base_id, device_id
from .power import outlet_that_is_off
from .relay import DATA_RELAY, is_still_there

INTERVAL = timedelta(seconds=15)
# Short interruptions are not worth a message, and neither is their end.
LASTING = timedelta(minutes=1)
# What comes back during the same show has to last longer from then on.
COMES_AND_GOES = 2
LASTING_LONG = timedelta(minutes=10)
FALCON = "Remote Falcon: "
AGAIN = (
    " for the second time. If it keeps coming and going, you only hear about it"
    " when it lasts 10 minutes."
)


@callback
def async_watch_show(hass: HomeAssistant, entry: FppConfigEntry) -> CALLBACK_TYPE:
    """Watch the shows of a player."""
    watch = ShowWatch(hass, entry)
    return async_track_time_interval(hass, watch.async_look, INTERVAL)


def out_of_step(
    hass: HomeAssistant, player: FppConfigEntry, entries: list[FppConfigEntry]
) -> list[str]:
    """Return which controllers do not play along."""
    registry = er.async_get(hass)
    problems = []
    for entry in entries:
        entity_id = registry.async_get_entity_id(
            "binary_sensor", DOMAIN, f"{base_id(entry)}_out_of_step"
        )
        state = hass.states.get(entity_id) if entity_id else None
        if state and state.state == STATE_ON:
            problems.append(f"{entry.title} does not play along with {player.title}")
    return problems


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
        # How many times each was told during this show
        self._times: dict[str, int] = {}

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
        elif outlet_that_is_off(self._hass, self._entry):
            # Someone wanted that, for example to end the show at once.
            self._running = False
        elif heard := self._hass.data[DATA_RELAY].get(self._entry):
            # Another controller knows that it goes on, or that it is over.
            self._idle_since = None if heard.plays else self._idle_since or now
            if self._idle_since and now - self._idle_since >= LASTING:
                self._running = False
        if not self._running:
            # The show is over. Turning everything off now is no problem.
            self._seen, self._gone, self._told, self._times = {}, {}, {}, {}
            return

        problems = {without_minutes(text): text for text in self._problems(there)}
        self._seen = {key: self._seen.get(key, now) for key in problems}
        new = [
            key
            for key, since in self._seen.items()
            if key not in self._told and now - since >= self._lasting(key)
        ]
        solved = []
        self._gone = {k: v for k, v in self._gone.items() if k not in problems}
        # While the player is away, nobody knows about the rest.
        if there:
            self._gone = {
                key: self._gone.get(key, now)
                for key in self._told
                if key not in problems
            }
            solved = [
                key
                for key, since in self._gone.items()
                if now - since >= self._lasting(key)
            ]
        if new:
            self._told |= {key: problems[key] for key in new}
            lines = []
            for key in new:
                times = self._times[key] = self._times.get(key, 0) + 1
                lines.append(problems[key] + (AGAIN if times == COMES_AND_GOES else ""))
            self._tell(False, lines)
        # One that cannot be reached at all any more is not solved.
        changed = [key for key in solved if is_still_there(key, problems)]
        solved = [
            text
            for key in solved
            if (text := self._told.pop(key)) and key not in changed
        ]
        if solved:
            self._tell(True, solved)

    def _lasting(self, key: str) -> timedelta:
        """Return how long a problem has to be there, or be gone, to tell."""
        return LASTING_LONG if self._times.get(key, 0) >= COMES_AND_GOES else LASTING

    def _tell(self, solved: bool, problems: list[str]) -> None:
        """Send messages, and an event for automations."""
        self._hass.bus.async_fire(
            EVENT_SHOW_PROBLEM,
            {
                "device_id": device_id(self._hass, self._entry),
                "name": self._entry.title,
                "solved": solved,
                "problems": problems,
            },
        )
        word = "No longer: " if solved else ""
        falcon = [text for text in problems if text.startswith(FALCON)]
        if rest := [f"{word}{text}" for text in problems if text not in falcon]:
            title = "Light show: solved" if solved else "Light show problem"
            async_send(self._hass, self._entry, CONF_ALERT_PROBLEMS, title, rest)
        # Someone may want these on other phones.
        if falcon:
            async_send_falcon(
                self._hass,
                self._entry,
                CONF_ALERT_REMOTE_FALCON,
                "Remote Falcon: solved" if solved else "Remote Falcon problem",
                [f"{word}{text.removeprefix(FALCON)}" for text in falcon],
            )

    def _problems(self, there: bool) -> list[str]:
        entries = self._hass.data[DATA_CHECKS].controllers(self._entry)
        problems = [
            text
            for text in controller_problems(self._hass, entries)[0]
            if not text.endswith(STILL_STARTING)
        ]
        if not there:
            return problems
        problems += out_of_step(self._hass, self._entry, entries)
        return problems + service_problems(self._entry) + falcon_lost(self._entry)
