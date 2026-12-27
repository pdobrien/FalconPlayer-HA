"""Brightness that follows the daylight, from the sun or a light sensor.

People say how bright the lights are when it is dark outside, and in daylight.
In between, it changes gradually. This only does something during a show, and
shortly before one that is scheduled.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from math import isfinite, log1p
from statistics import median
from typing import Any

from astral import Observer
from astral.sun import elevation
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, LIGHT_LUX
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import (
    ACTIVE_STATES,
    CONF_DARK,
    CONF_DARK_BRIGHTNESS,
    CONF_DAYLIGHT,
    CONF_DAYLIGHT_SENSOR,
    CONF_LIGHT,
    CONF_LIGHT_BRIGHTNESS,
    DAYLIGHT_SENSOR,
    DAYLIGHT_SUN,
    DOMAIN,
    LOGGER,
)
from .coordinator import FppConfigEntry
from .levels import DATA_LEVELS

INTERVAL = timedelta(seconds=30)
# The middle one of these counts, so headlights and small clouds do not.
READINGS = 10
# The most that the brightness changes at a time
STEP = 3
# Be ready when a scheduled show starts.
LEAD = timedelta(minutes=5)
# A show is over when nothing played for this long.
GAP = timedelta(minutes=5)
# Lights that are always on start over once a day.
LONGEST = timedelta(hours=12)
# How often in a row FPP has to report another level than it was told. A single
# answer may be from just before that.
SURE = 4
# With the sun this far below the horizon, no light in the sky is left.
NIGHT = -12
SAVE_DELAY = 5


@callback
def sun_height(hass: HomeAssistant, when: datetime | None = None) -> float:
    """Return how many degrees the sun is above the horizon."""
    place = Observer(hass.config.latitude, hass.config.longitude)
    return elevation(place, when or dt_util.utcnow())


def read(state: State | None) -> float | None:
    """Return the number that a sensor shows, if it does."""
    try:
        value = float(state.state) if state else None
    except ValueError:
        return None
    return value if value is not None and isfinite(value) else None


def is_lux(state: State | None) -> bool:
    """Return whether a sensor measures light in lux."""
    return (
        state is not None
        and state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) == LIGHT_LUX
    )


def share_of_day(value: float, dark: float, light: float, lux: bool) -> float:
    """Return where a value is between dark (0) and daylight (1).

    Daylight has thousands of lux and dusk only a few, so what counts there is
    how many times brighter it is.
    """
    if lux:
        value, dark, light = (log1p(max(item, 0)) for item in (value, dark, light))
    if dark == light:
        return 1
    return min(max((value - dark) / (light - dark), 0), 1)


@dataclass
class Following:
    """What has to outlast a restart."""

    on: bool = True
    # Someone chose a brightness, which stays until the show is over.
    paused: bool = False
    # When this show started
    since: float | None = None
    # What was set, and how much daylight that was for
    level: int | None = None
    share: float | None = None


class Daylight:
    """Follows the daylight for a player and its remotes."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FppConfigEntry,
        known: Following,
        save: Callable[[], None],
    ) -> None:
        """Initialize."""
        self._hass = hass
        self._entry = entry
        self._known = known
        self._save = save
        self._saved: dict[str, Any] = {}
        self._options: Mapping[str, Any] = entry.options
        self._readings: deque[float] = deque(maxlen=READINGS)
        self._lux = False
        self._idle: datetime | None = None
        self._changed = 0
        self._busy = False
        self._listeners: list[Callable[[], None]] = []

    # For the switch

    @property
    def is_on(self) -> bool:
        """Return whether the brightness follows the daylight."""
        return self._known.on and not self._known.paused

    @property
    def attributes(self) -> dict[str, Any]:
        """Return what else is worth knowing."""
        share = self._share()
        return {
            "source": self._options[CONF_DAYLIGHT],
            "paused": self._known.on and self._known.paused,
            "goal": None if share is None else self._brightness(share),
        }

    async def async_switch(self, on: bool) -> None:
        """Follow the daylight, or stop it until someone turns it on again."""
        self._known.on = on
        self._known.paused = False
        self._known.level = self._known.share = None
        self._changed = 0
        self._tell()
        if on:
            await self.async_look()

    @callback
    def async_by_hand(self) -> None:
        """Leave the brightness to the person who just chose one."""
        if self._known.on and self._known.since and not self._known.paused:
            LOGGER.debug("Someone chose a brightness for %s", self._entry.title)
            self._known.paused = True
            self._tell()

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell an entity about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _tell(self) -> None:
        if (now := asdict(self._known)) != self._saved:
            self._saved = now
            self._save()
        for update in list(self._listeners):
            update()

    # How bright it should be

    @callback
    def _async_measure(self) -> None:
        if self._options[CONF_DAYLIGHT] == DAYLIGHT_SUN:
            # Nothing gets in the way of this one.
            self._readings.clear()
            self._readings.append(sun_height(self._hass))
            return
        state = self._hass.states.get(self._options[CONF_DAYLIGHT_SENSOR])
        # While it is unavailable, the last readings count.
        if (value := read(state)) is not None:
            self._readings.append(value)
            self._lux = is_lux(state)

    def _share(self) -> float | None:
        if not self._readings:
            return None
        return share_of_day(
            median(self._readings),
            self._options[CONF_DARK],
            self._options[CONF_LIGHT],
            self._lux,
        )

    def _brightness(self, share: float) -> int:
        dark = self._options[CONF_DARK_BRIGHTNESS]
        return round(dark + share * (self._options[CONF_LIGHT_BRIGHTNESS] - dark))

    def _steady(self, share: float) -> float:
        """Do not let other lights than the sky make a difference at night."""
        last = self._known.share
        now = dt_util.utcnow()
        height = sun_height(self._hass, now)
        if last is None or height > 0:
            return share
        dawn = height > NIGHT and height < sun_height(
            self._hass, now + timedelta(minutes=1)
        )
        return max(share, last) if dawn else min(share, last)

    # Doing it

    def _is_show(self, now: datetime) -> bool:
        status = self._entry.runtime_data.status.data
        if status.state in ACTIVE_STATES:
            return True
        return (
            status.next_start is not None
            and timedelta() <= status.next_start - now <= LEAD
        )

    @callback
    def async_show_started(self) -> None:
        """Do not wait for the next look when a show starts."""
        if self._known.since is None and self._is_show(dt_util.utcnow()):
            self._entry.async_create_task(self._hass, self.async_look())

    async def async_look(self, _: datetime | None = None) -> None:
        """Change the brightness if it has to."""
        self._async_measure()
        if self._busy:
            return
        self._busy = True
        try:
            await self._async_follow()
        except HomeAssistantError as err:
            # A controller that did not hear it is told when it is back.
            LOGGER.debug("Could not follow the daylight: %s", err)
        finally:
            self._busy = False
        self._tell()

    async def _async_follow(self) -> None:
        known = self._known
        levels = self._hass.data[DATA_LEVELS]
        now = dt_util.utcnow()
        if (
            not self._entry.runtime_data.status.last_update_success
            or levels.level(self._entry) is None
        ):
            return
        if not self._is_show(now):
            self._idle = self._idle or now
            if known.since is not None and now - self._idle >= GAP:
                followed = self.is_on and known.level is not None
                known.since = known.level = known.share = None
                known.paused = False
                if followed:
                    # So that a test of the lights is as bright as always
                    await levels.async_set(self._entry, self._brightness(1))
            return
        self._idle = None
        if (
            known.since is None
            or now.timestamp() - known.since > LONGEST.total_seconds()
        ):
            known.since = now.timestamp()
            known.paused = False
            known.level = known.share = None
            self._changed = 0
        if not self.is_on or (share := self._share()) is None:
            return
        if known.level is not None and levels.is_changed(self._entry):
            self._changed += 1
            if self._changed >= SURE:
                self.async_by_hand()
            return
        self._changed = 0
        known.share = self._steady(share)
        level = self._brightness(known.share)
        if known.level is not None:
            level = min(max(level, known.level - STEP), known.level + STEP)
        if level != known.level:
            known.level = level
            await levels.async_set(self._entry, level)


class DaylightStore:
    """Knows which players follow the daylight."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.daylight")
        self._known: dict[str, Following] = {}
        self._running: dict[str, Daylight] = {}

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            self._known[entry_id] = Following(**data)

    @callback
    def get(self, entry: FppConfigEntry) -> Daylight | None:
        """Return what follows the daylight for a player, if it does."""
        return self._running.get(entry.entry_id)

    @callback
    def async_by_hand(self, entry: FppConfigEntry) -> None:
        """Hear that someone chose a brightness."""
        if daylight := self.get(entry):
            daylight.async_by_hand()

    @callback
    def async_follow(self, entry: FppConfigEntry) -> None:
        """Start for a player, if someone wants that."""
        if entry.options.get(CONF_DAYLIGHT) not in (DAYLIGHT_SUN, DAYLIGHT_SENSOR):
            return
        known = self._known.setdefault(entry.entry_id, Following())
        daylight = Daylight(self._hass, entry, known, self._save)
        self._running[entry.entry_id] = daylight

        @callback
        def look(now: datetime) -> None:
            entry.async_create_task(self._hass, daylight.async_look(now))

        @callback
        def stop() -> None:
            self._running.pop(entry.entry_id, None)

        entry.async_on_unload(
            async_track_time_interval(
                self._hass, look, INTERVAL, cancel_on_shutdown=True
            )
        )
        entry.async_on_unload(
            entry.runtime_data.status.async_add_listener(daylight.async_show_started)
        )
        entry.async_on_unload(stop)
        entry.async_create_task(self._hass, daylight.async_look())

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a player that was removed."""
        if self._known.pop(entry.entry_id, None):
            self._save()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {key: asdict(known) for key, known in self._known.items()},
            SAVE_DELAY,
        )


DATA_DAYLIGHT: HassKey[DaylightStore] = HassKey(f"{DOMAIN}_daylight")
