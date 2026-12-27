"""Brightness that follows the daylight, from the sun or a light sensor.

People say how bright the lights are when it is dark outside, and in daylight.
In between, it changes gradually. This only does something during a show, and
shortly before one that is scheduled.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timedelta
from functools import partial
from math import isfinite, log1p
from statistics import median
from typing import Any

from astral import Observer
from astral.sun import elevation
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    LIGHT_LUX,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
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
    DAYLIGHT_OFF,
    DAYLIGHT_SENSOR,
    DAYLIGHT_SUN,
    DOMAIN,
    LOGGER,
)
from .coordinator import FppConfigEntry
from .levels import DATA_LEVELS

OPTIONS = (
    CONF_DAYLIGHT,
    CONF_DAYLIGHT_SENSOR,
    CONF_DARK,
    CONF_DARK_BRIGHTNESS,
    CONF_LIGHT,
    CONF_LIGHT_BRIGHTNESS,
)
INTERVAL = timedelta(seconds=30)
# The middle one of these counts, so headlights and small clouds do not. After
# sunset the lights do not get brighter again, so then a shadow has to last longer.
READINGS = 10
READINGS_NIGHT = 30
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


def source_problem(
    hass: HomeAssistant, options: Mapping[str, Any]
) -> tuple[str, str] | None:
    """Return which option about the source is wrong, and why."""
    if options[CONF_DAYLIGHT] != DAYLIGHT_SENSOR:
        return None
    if not (sensor := options.get(CONF_DAYLIGHT_SENSOR)):
        return CONF_DAYLIGHT_SENSOR, "no_light_sensor"
    state = hass.states.get(sensor)
    if (
        state
        and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        and read(state) is None
    ):
        return CONF_DAYLIGHT_SENSOR, "no_number"
    return None


def levels_problem(options: Mapping[str, Any]) -> tuple[str, str] | None:
    """Return which option about dark and daylight is wrong, and why."""
    if options[CONF_DARK] == options[CONF_LIGHT]:
        return CONF_LIGHT, "same_light"
    if (
        options[CONF_DAYLIGHT] == DAYLIGHT_SUN
        and options[CONF_DARK] > options[CONF_LIGHT]
    ):
        return CONF_LIGHT, "sun_order"
    return None


@dataclass
class Following:
    """What has to outlast a restart."""

    on: bool = True
    # Someone chose a brightness, which stays until the show is over.
    paused: bool = False
    # When this show started
    since: float | None = None
    # What was set
    level: int | None = None


class Daylight:
    """Follows the daylight for a player and its remotes."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FppConfigEntry,
        known: Following,
        save: Callable[[], None],
        notify: Callable[[], None],
    ) -> None:
        """Initialize."""
        self._hass = hass
        self._entry = entry
        self._known = known
        self._save = save
        self._saved: dict[str, Any] = {}
        self._notify = notify
        self._readings: deque[float] = deque(maxlen=READINGS_NIGHT)
        self._lux = False
        self._idle: datetime | None = None
        self._changed = 0
        self._busy = False

    @property
    def _options(self) -> Mapping[str, Any]:
        # These can change while this runs.
        return self._entry.options

    @property
    def wanted(self) -> bool:
        """Return whether someone chose something to follow."""
        return self._options.get(CONF_DAYLIGHT) in (DAYLIGHT_SUN, DAYLIGHT_SENSOR)

    # For the switch and the card

    @property
    def is_on(self) -> bool:
        """Return whether the brightness follows the daylight."""
        return self._known.on and not self._known.paused

    @property
    def attributes(self) -> dict[str, Any]:
        """Return what else is worth knowing."""
        return {
            "source": self._options.get(CONF_DAYLIGHT),
            "paused": self._known.on and self._known.paused,
            "goal": self._goal,
        }

    @property
    def _goal(self) -> int | None:
        """Return the brightness for the light outside."""
        if not self.wanted or (share := self._share()) is None:
            return None
        return self._steady(self._brightness(share))

    @property
    def doing(self) -> str:
        """Return what it is doing now, in a word."""
        if (
            not self._entry.runtime_data.status.last_update_success
            or self._hass.data[DATA_LEVELS].level(self._entry) is None
        ):
            return "away"
        if not self._known.on:
            return "stopped"
        if not self._is_show(dt_util.utcnow()):
            return "waiting"
        return "paused" if self._known.paused else "following"

    def as_dict(self) -> dict[str, Any]:
        """Return how it is going, for the card."""
        share = self._share() if self.wanted else None
        return {
            "doing": self.doing if self.wanted else "off",
            "goal": self._goal,
            "share": None if share is None else round(share, 3),
        }

    async def async_options_changed(self) -> None:
        """Work with other options from now on."""
        self._readings.clear()
        await self.async_switch(True)

    async def async_switch(self, on: bool) -> None:
        """Follow the daylight, or stop it until someone turns it on again."""
        self._known.on = on
        self._known.paused = False
        self._known.level = None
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
    def _tell(self) -> None:
        if (now := asdict(self._known)) != self._saved:
            self._saved = now
            self._save()
        self._notify()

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
        readings = list(self._readings)
        counts = [READINGS]
        if sun_height(self._hass) <= 0:
            # Both have to say that it got darker. The long one leaves out a longer
            # shadow, and the short one notices when that is gone.
            counts.append(READINGS_NIGHT)
        return max(
            share_of_day(
                median(readings[-count:]),
                self._options[CONF_DARK],
                self._options[CONF_LIGHT],
                self._lux,
            )
            for count in counts
        )

    def _brightness(self, share: float) -> int:
        dark = self._options[CONF_DARK_BRIGHTNESS]
        return round(dark + share * (self._options[CONF_LIGHT_BRIGHTNESS] - dark))

    def _steady(self, level: int) -> int:
        """Do not let other lights than the sky make a difference at night."""
        last = self._known.level
        now = dt_util.utcnow()
        height = sun_height(self._hass, now)
        if last is None or height > 0:
            return level
        dawn = height > NIGHT and height < sun_height(
            self._hass, now + timedelta(minutes=1)
        )
        # People can also want more brightness when it is dark.
        less = (
            self._options[CONF_DARK_BRIGHTNESS] < self._options[CONF_LIGHT_BRIGHTNESS]
        )
        return max(level, last) if dawn is less else min(level, last)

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
        if (
            self.wanted
            and self._known.since is None
            and self._is_show(dt_util.utcnow())
        ):
            self._entry.async_create_task(self._hass, self.async_look())

    async def async_look(self, _: datetime | None = None) -> None:
        """Change the brightness if it has to."""
        if not self.wanted:
            self._tell()
            return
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
                known.since = known.level = None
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
            known.level = None
            self._changed = 0
        if not self.is_on or (share := self._share()) is None:
            return
        if known.level is not None and levels.is_changed(self._entry):
            self._changed += 1
            if self._changed >= SURE:
                self.async_by_hand()
            return
        self._changed = 0
        level = self._steady(self._brightness(share))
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
        self._listeners: dict[str, list[Callable[[], None]]] = defaultdict(list)

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            known = {item.name for item in fields(Following)}
            self._known[entry_id] = Following(
                **{key: value for key, value in data.items() if key in known}
            )

    @callback
    def get(self, entry: FppConfigEntry) -> Daylight | None:
        """Return what follows the daylight for a player that is loaded."""
        return self._running.get(entry.entry_id)

    @callback
    def async_by_hand(self, entry: FppConfigEntry) -> None:
        """Hear that someone chose a brightness."""
        if daylight := self.get(entry):
            daylight.async_by_hand()

    @callback
    def async_listen(
        self, entry: FppConfigEntry, update: Callable[[], None]
    ) -> CALLBACK_TYPE:
        """Tell an entity or a card about changes, also when a player comes back."""
        listeners = self._listeners[entry.entry_id]
        listeners.append(update)
        return lambda: listeners.remove(update)

    def describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return the options, and how it is going."""
        options = {key: entry.options.get(key) for key in OPTIONS}
        options[CONF_DAYLIGHT] = options[CONF_DAYLIGHT] or DAYLIGHT_OFF
        daylight = self.get(entry)
        off = options[CONF_DAYLIGHT] == DAYLIGHT_OFF
        nothing = {
            "doing": "off" if off else "away",
            "goal": None,
            "share": None,
        }
        return {
            "options": options,
            "sun": round(sun_height(self._hass), 1),
            **(daylight.as_dict() if daylight else nothing),
        }

    async def async_choose(self, entry: FppConfigEntry, new: dict[str, Any]) -> None:
        """Change the options, without setting up the controller again."""
        problem = source_problem(self._hass, new)
        if not problem and new[CONF_DAYLIGHT] != DAYLIGHT_OFF:
            problem = levels_problem(new)
        if problem:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key=problem[1]
            )
        options = {**entry.options, **new}
        if new[CONF_DAYLIGHT] == DAYLIGHT_SUN:
            options.pop(CONF_DAYLIGHT_SENSOR, None)
        self._hass.config_entries.async_update_entry(entry, options=options)
        if daylight := self.get(entry):
            await daylight.async_options_changed()
        else:
            self._async_notify(entry)

    @callback
    def _async_notify(self, entry: FppConfigEntry) -> None:
        for update in list(self._listeners[entry.entry_id]):
            update()

    @callback
    def async_follow(self, entry: FppConfigEntry) -> None:
        """Start for a player. It only does something if someone wants that."""
        known = self._known.setdefault(entry.entry_id, Following())
        daylight = Daylight(
            self._hass, entry, known, self._save, partial(self._async_notify, entry)
        )
        self._running[entry.entry_id] = daylight

        @callback
        def look(now: datetime) -> None:
            entry.async_create_task(self._hass, daylight.async_look(now))

        @callback
        def stop() -> None:
            self._running.pop(entry.entry_id, None)
            self._async_notify(entry)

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
