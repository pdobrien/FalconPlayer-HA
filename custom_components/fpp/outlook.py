"""Tells about rain, snow and wind in the forecast, before they come.

No weather integration has everything: some know the chance of rain and others
how much, and only a few know gusts. So this looks at as many as someone picks.
It does not need the controllers, which are off most of the day.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.const import (
    ATTR_SUPPORTED_FEATURES,
    STATE_UNAVAILABLE,
    UnitOfLength,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.unit_conversion import (
    DistanceConverter,
    SpeedConverter,
    TemperatureConverter,
)
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from .alerts import async_send_to
from .check import DATA_CHECKS
from .const import (
    CONF_WEATHER,
    CONF_WEATHER_NOTIFY,
    CONF_WEATHER_QUIET,
    CONF_WEATHER_QUIET_FROM,
    CONF_WEATHER_QUIET_UNTIL,
    CONF_WEATHER_RAIN,
    CONF_WEATHER_RAIN_CHANCE,
    CONF_WEATHER_SNOW,
    CONF_WEATHER_SNOW_CHANCE,
    CONF_WEATHER_SOURCES,
    CONF_WEATHER_WIND,
    CONF_WEATHER_WIND_SPEED,
    DOMAIN,
    EVENT_WEATHER_ALERT,
    LOGGER,
)
from .coordinator import FppConfigEntry
from .entity import device_id

RAIN = "rain"
SNOW = "snow"
WIND = "wind"

OPTIONS = (
    CONF_WEATHER,
    CONF_WEATHER_SOURCES,
    CONF_WEATHER_NOTIFY,
    CONF_WEATHER_RAIN,
    CONF_WEATHER_RAIN_CHANCE,
    CONF_WEATHER_SNOW,
    CONF_WEATHER_SNOW_CHANCE,
    CONF_WEATHER_WIND,
    CONF_WEATHER_WIND_SPEED,
    CONF_WEATHER_QUIET,
    CONF_WEATHER_QUIET_FROM,
    CONF_WEATHER_QUIET_UNTIL,
)

INTERVAL = timedelta(minutes=15)
# Someone who opens the card does not need a newer look than this.
FRESH = timedelta(minutes=5)
AHEAD = timedelta(hours=24)
SAVE_DELAY = 5
HOURLY = 2  # WeatherEntityFeature.FORECAST_HOURLY
# Some forecasts take larger steps further ahead.
LONGEST_STEP = timedelta(hours=6)

# With less than this in between, it is the same spell.
APART = timedelta(hours=3)
# Tell again when it comes this much earlier than told,
EARLIER = timedelta(hours=3)
# or when the wind gets this much stronger.
STRONGER = 1.25

RAINY = frozenset({"rainy", "pouring", "lightning-rainy", "snowy-rainy", "hail"})
SNOWY = frozenset({"snowy", "snowy-rainy"})
# In °C. Around this, rain turns into snow.
SNOW_BELOW = 1.0
# In mm for each hour. Less than this is no rain, in a forecast without chances.
TRACE = 0.1

type Spell = tuple[float, float]


@dataclass(slots=True)
class Hour:
    """A step of a forecast, in the units of this Home Assistant."""

    start: float
    end: float
    condition: str | None
    chance: float | None
    amount: float | None
    celsius: float | None
    speed: float | None
    gust: float | None

    @property
    def kinds(self) -> set[str]:
        """Return what falls, if anything does."""
        kinds = set()
        if self.condition in RAINY:
            kinds.add(RAIN)
        if self.condition in SNOWY:
            kinds.add(SNOW)
        if not kinds and (self.chance or self.amount):
            # Only the most important condition is in a forecast, such as wind.
            cold = self.celsius is not None and self.celsius <= SNOW_BELOW
            kinds.add(SNOW if cold else RAIN)
        return kinds


@dataclass(slots=True)
class Expected:
    """What is coming, of one kind."""

    kind: str
    spells: list[Spell]
    chance: int | None = None
    amount: float | None = None
    speed: int | None = None
    gust: int | None = None
    # When the wind is at its strongest
    at: float | None = None
    # Whether some of it is during a show
    show: bool = False

    @property
    def peak(self) -> int:
        """Return the strongest wind, with or without gusts."""
        return max(self.speed or 0, self.gust or 0)


@dataclass(slots=True)
class Told:
    """What someone was told about one kind of weather."""

    start: float
    until: float
    peak: int = 0


@dataclass(slots=True)
class Memory:
    """What to remember of one player."""

    told: dict[str, Told] = field(default_factory=dict)
    # When the last message was
    at: float | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Memory:
        """Read it back."""
        return cls(
            {kind: Told(**told) for kind, told in data["told"].items()}, data["at"]
        )


def wind_unit(hass: HomeAssistant) -> str:
    """Return the unit for wind, which is the one that weather entities use."""
    if hass.config.units == US_CUSTOMARY_SYSTEM or hass.config.country == "GB":
        return UnitOfSpeed.MILES_PER_HOUR
    return UnitOfSpeed.KILOMETERS_PER_HOUR


# Reading a forecast


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) else None


def parse_forecast(
    hass: HomeAssistant, forecast: Iterable[Mapping[str, Any]], units: Mapping[str, Any]
) -> list[Hour]:
    """Read an hourly forecast."""
    steps: list[tuple[float, Mapping[str, Any]]] = []
    for step in forecast:
        at = dt_util.parse_datetime(str(step.get("datetime")))
        if at is not None:
            steps.append((dt_util.as_utc(at).timestamp(), step))
    steps.sort(key=lambda item: item[0])

    speed_unit = units.get("wind_speed_unit") or UnitOfSpeed.KILOMETERS_PER_HOUR
    wanted_speed = wind_unit(hass)
    length_unit = units.get("precipitation_unit") or UnitOfLength.MILLIMETERS
    wanted_length = hass.config.units.accumulated_precipitation_unit
    degrees = units.get("temperature_unit") or UnitOfTemperature.CELSIUS

    def speed(value: Any) -> float | None:
        if (number := _number(value)) is None:
            return None
        return SpeedConverter.convert(number, speed_unit, wanted_speed)

    hours = []
    last = timedelta(hours=1).total_seconds()
    for index, (at, step) in enumerate(steps):
        if index + 1 < len(steps):
            last = min(steps[index + 1][0] - at, LONGEST_STEP.total_seconds())
        amount = _number(step.get("precipitation"))
        celsius = _number(step.get("temperature"))
        hours.append(
            Hour(
                at,
                at + last,
                step.get("condition"),
                _number(step.get("precipitation_probability")),
                None
                if amount is None
                else DistanceConverter.convert(amount, length_unit, wanted_length),
                None
                if celsius is None
                else TemperatureConverter.convert(
                    celsius, degrees, UnitOfTemperature.CELSIUS
                ),
                speed(step.get("wind_speed")),
                speed(step.get("wind_gust_speed")),
            )
        )
    return hours


def _spells(parts: Iterable[Spell]) -> list[Spell]:
    """Put what belongs together together."""
    spells: list[Spell] = []
    for start, end in sorted(parts):
        if spells and start - spells[-1][1] < APART.total_seconds():
            spells[-1] = (spells[-1][0], max(spells[-1][1], end))
        else:
            spells.append((start, end))
    return spells


def _most(values: Iterable[float | None]) -> float | None:
    return max((value for value in values if value is not None), default=None)


def _whole(value: float | None) -> int | None:
    return None if value is None else round(value)


def find_expected(
    sources: Iterable[list[Hour]],
    options: Mapping[str, Any],
    now: float,
    length_unit: str = UnitOfLength.MILLIMETERS,
) -> list[Expected]:
    """Return what someone wants to know about, for the next 24 hours."""
    until = now + AHEAD.total_seconds()
    trace = DistanceConverter.convert(TRACE, UnitOfLength.MILLIMETERS, length_unit)
    ahead = [
        [hour for hour in hours if hour.end > now and hour.start < until]
        for hours in sources
    ]

    def spells(hours: Iterable[Hour]) -> list[Spell]:
        return _spells((max(hour.start, now), min(hour.end, until)) for hour in hours)

    found = []
    for kind, wanted, least in (
        (RAIN, CONF_WEATHER_RAIN, CONF_WEATHER_RAIN_CHANCE),
        (SNOW, CONF_WEATHER_SNOW, CONF_WEATHER_SNOW_CHANCE),
    ):
        if not options.get(wanted):
            continue
        chosen = [
            [
                hour
                for hour in hours
                if kind in hour.kinds
                # A forecast without chances only mentions what it expects.
                and (
                    hour.chance >= options[least]
                    if hour.chance is not None
                    else hour.amount is None or hour.amount >= trace
                )
            ]
            for hours in ahead
        ]
        if every := [hour for hours in chosen for hour in hours]:
            amount = _most(
                sum(hour.amount for hour in hours if hour.amount is not None) or None
                for hours in chosen
            )
            found.append(
                Expected(
                    kind,
                    spells(every),
                    _whole(_most(hour.chance for hour in every)),
                    # For snow, this is the water in it, which says little.
                    round(amount, 2) if amount and kind == RAIN else None,
                )
            )
    if options.get(CONF_WEATHER_WIND):
        windy = [
            hour
            for hours in ahead
            for hour in hours
            if max(hour.speed or 0, hour.gust or 0) >= options[CONF_WEATHER_WIND_SPEED]
        ]
        if windy:
            top = max(windy, key=lambda hour: max(hour.speed or 0, hour.gust or 0))
            found.append(
                Expected(
                    WIND,
                    spells(windy),
                    speed=_whole(_most(hour.speed for hour in windy)),
                    gust=_whole(_most(hour.gust for hour in windy)),
                    at=max(top.start, now),
                )
            )
    return found


def is_news(expected: Expected, told: Told | None) -> bool:
    """Return whether someone should hear about it, and not a second time."""
    if told is None:
        return True
    return (
        any(start >= told.until + APART.total_seconds() for start, _ in expected.spells)
        or expected.spells[0][0] <= told.start - EARLIER.total_seconds()
        or (expected.kind == WIND and expected.peak >= told.peak * STRONGER)
    )


# In words


def _clock(hass: HomeAssistant, at: datetime) -> str:
    if hass.config.country not in (None, "US", "CA", "AU", "NZ", "IN", "PH") or (
        hass.config.country is None and hass.config.units != US_CUSTOMARY_SYSTEM
    ):
        return f"{at:%H:%M}"
    minutes = f":{at:%M}" if at.minute else ""
    return f"{at.hour % 12 or 12}{minutes} {'AM' if at.hour < 12 else 'PM'}"


def _say_spell(hass: HomeAssistant, spell: Spell, now: float) -> str:
    today = dt_util.now().date()
    start, end = (
        dt_util.as_local(dt_util.utc_from_timestamp(round(at / 60) * 60))
        for at in spell
    )

    def say(at: datetime, before: datetime | None = None) -> str:
        if not at.hour and not at.minute:
            return "midnight"
        day = (
            "" if at.date() == (before.date() if before else today) else "tomorrow at "
        )
        return f"{day}{_clock(hass, at)}"

    text = "now" if spell[0] <= now + 60 else f"from {say(start)}"
    if spell[1] < now + (AHEAD - timedelta(hours=1)).total_seconds():
        already = start if spell[0] > now + 60 else None
        text += f" until {say(end, already)}"
    return text


def say(hass: HomeAssistant, expected: Expected, now: float) -> str:
    """Tell about it in a sentence."""
    details = []
    if expected.kind == WIND:
        unit = wind_unit(hass)
        text = f"Wind up to {expected.speed or expected.gust} {unit}"
        if expected.gust and expected.gust > (expected.speed or 0):
            text = (
                f"Wind up to {expected.speed} {unit}, with gusts up to "
                if expected.speed
                else "Gusts up to "
            ) + f"{expected.gust} {unit}"
        if expected.at and expected.at > now + 60:
            strongest = dt_util.as_local(dt_util.utc_from_timestamp(expected.at))
            details.append(f"strongest around {_clock(hass, strongest)}")
    else:
        text = expected.kind.capitalize()
        if expected.chance is not None:
            details.append(f"{expected.chance}% chance")
        if expected.amount:
            unit = hass.config.units.accumulated_precipitation_unit
            details.append(f"about {expected.amount:g} {unit}")
    when = " and ".join(_say_spell(hass, spell, now) for spell in expected.spells[:3])
    if details:
        when += f" ({', '.join(details)})"
    return f"{text} {when}{', also during the show' if expected.show else ''}."


def usual_options(hass: HomeAssistant) -> dict[str, Any]:
    """Return what to start with."""
    unit = wind_unit(hass)
    return {
        CONF_WEATHER_RAIN: True,
        CONF_WEATHER_RAIN_CHANCE: 50,
        CONF_WEATHER_SNOW: True,
        CONF_WEATHER_SNOW_CHANCE: 50,
        CONF_WEATHER_WIND: True,
        CONF_WEATHER_WIND_SPEED: 25 if unit == UnitOfSpeed.MILES_PER_HOUR else 40,
        CONF_WEATHER_QUIET: True,
        CONF_WEATHER_QUIET_FROM: "22:00:00",
        CONF_WEATHER_QUIET_UNTIL: "07:00:00",
    }


def is_quiet(options: Mapping[str, Any], now: time) -> bool:
    """Return whether someone wants no messages now."""
    if not options[CONF_WEATHER_QUIET]:
        return False
    start, end = (
        dt_util.parse_time(options[key]) or time()
        for key in (CONF_WEATHER_QUIET_FROM, CONF_WEATHER_QUIET_UNTIL)
    )
    if start <= end:
        return start <= now < end
    return now >= start or now < end  # over midnight


def _provider(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return the name of the integration that an entity is from."""
    entity = er.async_get(hass).async_get(entity_id)
    if entity is None:
        return None
    try:
        return async_get_loaded_integration(hass, entity.platform).name
    except IntegrationNotLoaded:
        return entity.platform


def is_hourly(hass: HomeAssistant, entity_id: str) -> bool:
    """Return whether an entity has a forecast by the hour."""
    state = hass.states.get(entity_id)
    return bool(
        state
        and entity_id.startswith("weather.")
        and state.attributes.get(ATTR_SUPPORTED_FEATURES, 0) & HOURLY
    )


def weather_problem(
    hass: HomeAssistant, new: Mapping[str, Any]
) -> tuple[str, str] | None:
    """Return which option is wrong, and why."""
    if not new[CONF_WEATHER]:
        return None
    if not (sources := new.get(CONF_WEATHER_SOURCES)):
        return CONF_WEATHER_SOURCES, "weather_no_source"
    if any(
        (state := hass.states.get(source))
        and state.state != STATE_UNAVAILABLE
        and not is_hourly(hass, source)
        for source in sources
    ):
        return CONF_WEATHER_SOURCES, "weather_not_hourly"
    if not new.get(CONF_WEATHER_NOTIFY):
        return CONF_WEATHER_NOTIFY, "weather_no_phone"
    if (
        new[CONF_WEATHER_QUIET]
        and new[CONF_WEATHER_QUIET_FROM] == new[CONF_WEATHER_QUIET_UNTIL]
    ):
        return CONF_WEATHER_QUIET_UNTIL, "weather_same_time"
    return None


class Outlooks:
    """Looks at the forecast for each player that wants it."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.weather")
        self._known: dict[str, Memory] = defaultdict(Memory)
        # The options that each player had at the last look
        self._options: dict[str, dict[str, Any]] = {}
        self._forecasts: dict[str, list[Hour]] = {}
        self._expected: dict[str, list[Expected]] = {}
        self._looked: datetime | None = None
        self._listeners: dict[str, list[Callable[[], None]]] = defaultdict(list)

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = Memory.from_dict(data)

    @callback
    def async_start(self) -> None:
        """Look now, and regularly from now on."""

        async def look(_: datetime | None = None) -> None:
            await self.async_look()

        async_track_time_interval(self._hass, look, INTERVAL, cancel_on_shutdown=True)
        self._hass.async_create_task(look(), f"{DOMAIN} weather")

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {key: asdict(memory) for key, memory in self._known.items()},
            SAVE_DELAY,
        )

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a player that was removed."""
        self._options.pop(entry.entry_id, None)
        self._expected.pop(entry.entry_id, None)
        if self._known.pop(entry.entry_id, None):
            self._save()

    # For the card

    @callback
    def async_listen(
        self, entry: FppConfigEntry, update: Callable[[], None]
    ) -> CALLBACK_TYPE:
        """Tell a card about changes."""
        listeners = self._listeners[entry.entry_id]
        listeners.append(update)
        return lambda: listeners.remove(update)

    def describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return the options, what there is to choose from, and what is coming."""
        now = dt_util.utcnow().timestamp()
        expected = self._expected.get(entry.entry_id)
        memory = self._known.get(entry.entry_id)
        states = self._hass.states
        return {
            "options": {
                **usual_options(self._hass),
                CONF_WEATHER: False,
                CONF_WEATHER_SOURCES: None,
                CONF_WEATHER_NOTIFY: None,
                **{key: v for key, v in entry.options.items() if key in OPTIONS},
            },
            "sources": [
                {
                    "entity_id": state.entity_id,
                    "name": state.name,
                    "provider": _provider(self._hass, state.entity_id),
                    "gives": self._gives(state.entity_id),
                }
                for state in states.async_all("weather")
                if is_hourly(self._hass, state.entity_id)
            ],
            "expected": None
            if expected is None
            else [
                asdict(item) | {"text": say(self._hass, item, now)} for item in expected
            ],
            "unit": wind_unit(self._hass),
            "told": memory.at if memory else None,
        }

    def _gives(self, entity_id: str) -> list[str] | None:
        """Return what is in a forecast, if there is one."""
        if not (hours := self._forecasts.get(entity_id)):
            return None
        return [
            name
            for name in ("chance", "amount", "speed", "gust")
            if any(getattr(hour, name) is not None for hour in hours)
        ]

    async def async_refresh(self) -> None:
        """Look for someone who opens the card."""
        if (
            self._looked is None
            or dt_util.utcnow() - self._looked > FRESH
            or any(
                is_hourly(self._hass, state.entity_id)
                and state.entity_id not in self._forecasts
                for state in self._hass.states.async_all("weather")
            )
        ):
            await self.async_look()

    @callback
    def async_reschedule(self, entry: FppConfigEntry) -> None:
        """Use new options, also when the controller is not there."""
        if self._looked and any(
            entry.options.get(name) != self._options.get(entry.entry_id, {}).get(name)
            for name in OPTIONS
            if name in entry.options
        ):
            self._hass.async_create_task(self.async_look(), f"{DOMAIN} weather")

    async def async_choose(self, entry: FppConfigEntry, new: dict[str, Any]) -> None:
        """Change the options, without setting up the controller again."""
        chosen = {**entry.options, **new}
        if problem := weather_problem(self._hass, chosen):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key=problem[1]
            )
        self._hass.config_entries.async_update_entry(entry, options=chosen)
        await self.async_look()

    @callback
    def async_send_now(self, entry: FppConfigEntry) -> None:
        """Send what is coming, to see that messages arrive."""
        now = dt_util.utcnow().timestamp()
        expected = self._expected.get(entry.entry_id) or []
        lines = [say(self._hass, item, now) for item in expected]
        async_send_to(
            self._hass,
            entry.options.get(CONF_WEATHER_NOTIFY, []),
            "Weather for the light show",
            lines or ["Nothing to worry about in the next 24 hours."],
        )

    # Looking

    def _players(self) -> list[FppConfigEntry]:
        entries: list[FppConfigEntry] = self._hass.config_entries.async_entries(
            DOMAIN, include_ignore=False, include_disabled=False
        )
        return entries

    async def _async_read(self, entity_id: str) -> None:
        """Get a forecast. Without an answer, the last one still counts."""
        try:
            answer = await self._hass.services.async_call(
                "weather",
                "get_forecasts",
                {"type": "hourly", "entity_id": entity_id},
                blocking=True,
                return_response=True,
            )
        except Exception as err:  # noqa: BLE001
            # This is what someone else's integration does.
            LOGGER.debug("No forecast from %s: %s", entity_id, err)
            return
        found = (answer or {}).get(entity_id)
        state = self._hass.states.get(entity_id)
        if not isinstance(found, dict) or not state or not found.get("forecast"):
            return
        self._forecasts[entity_id] = parse_forecast(
            self._hass, found["forecast"], state.attributes
        )

    async def async_look(self) -> None:
        """Get the forecasts, and tell what is new."""
        players = self._players()
        wanted = {
            source
            for entry in players
            if entry.options.get(CONF_WEATHER)
            for source in entry.options.get(CONF_WEATHER_SOURCES, [])
        }
        if any(self._listeners.values()):
            # The card tells what each one knows.
            wanted |= {
                state.entity_id
                for state in self._hass.states.async_all("weather")
                if is_hourly(self._hass, state.entity_id)
            }
        for entity_id in sorted(wanted):
            await self._async_read(entity_id)
        self._looked = dt_util.utcnow()
        for entry in players:
            self._judge(entry)
            for update in list(self._listeners[entry.entry_id]):
                update()

    @callback
    def _judge(self, entry: FppConfigEntry) -> None:
        """Find what is coming for a player, and tell what is new."""
        key = entry.entry_id
        usual = usual_options(self._hass)
        options = {name: entry.options.get(name, usual.get(name)) for name in OPTIONS}
        if not options[CONF_WEATHER]:
            self._expected.pop(key, None)
            self._options.pop(key, None)
            if self._known.pop(key, None):
                self._save()
            return
        now = dt_util.utcnow().timestamp()
        sources = [
            hours
            for source in options[CONF_WEATHER_SOURCES]
            # An old one says nothing about the time after it.
            if (hours := self._forecasts.get(source)) and hours[-1].end > now
        ]
        if not sources:
            self._expected.pop(key, None)
            return
        expected = self._expected[key] = find_expected(
            sources,
            options,
            now,
            self._hass.config.units.accumulated_precipitation_unit,
        )
        shows = self._hass.data[DATA_CHECKS].get(entry).shows
        for item in expected:
            item.show = any(
                start < show.end.timestamp() and end > show.start.timestamp()
                for start, end in item.spells
                for show in shows
            )

        memory = self._known[key]
        if self._options.get(key, options) != options:
            # Someone wants to know other things now.
            memory.told.clear()
        self._options[key] = options
        if is_quiet(options, dt_util.now().time()):
            return  # What is still coming after that is told then.
        before = asdict(memory)
        news = [item for item in expected if is_news(item, memory.told.get(item.kind))]
        self._remember(memory, expected, news, now)
        if news:
            memory.at = now
            self._tell(entry, news, now)
        if asdict(memory) != before:
            self._save()

    @callback
    def _remember(
        self, memory: Memory, expected: list[Expected], news: list[Expected], now: float
    ) -> None:
        for kind, told in list(memory.told.items()):
            if told.until + APART.total_seconds() < now:
                del memory.told[kind]
        for item in expected:
            told = memory.told.get(item.kind)
            until = item.spells[-1][1]
            if item in news or told is None:
                memory.told[item.kind] = Told(item.spells[0][0], until, item.peak)
            else:
                told.until = max(told.until, until)

    @callback
    def _tell(self, entry: FppConfigEntry, news: list[Expected], now: float) -> None:
        lines = [say(self._hass, item, now) for item in news]
        async_send_to(
            self._hass, entry.options[CONF_WEATHER_NOTIFY], "Weather alert", lines
        )

        def moment(at: float) -> str:
            return dt_util.as_local(dt_util.utc_from_timestamp(at)).isoformat()

        self._hass.bus.async_fire(
            EVENT_WEATHER_ALERT,
            {
                "device_id": device_id(self._hass, entry),
                "name": entry.title,
                "messages": lines,
                "alerts": [
                    {
                        "kind": item.kind,
                        "start": moment(item.spells[0][0]),
                        "end": moment(item.spells[-1][1]),
                        "chance": item.chance,
                        "wind_speed": item.speed,
                        "wind_gust_speed": item.gust,
                        "during_show": item.show,
                    }
                    for item in news
                ],
            },
        )


DATA_OUTLOOKS: HassKey[Outlooks] = HassKey(f"{DOMAIN}_outlooks")


async def async_setup_outlooks(hass: HomeAssistant) -> None:
    """Begin, once the weather integrations had the time to start."""
    outlooks = hass.data[DATA_OUTLOOKS] = Outlooks(hass)
    await outlooks.async_load()

    @callback
    def started(_: HomeAssistant) -> None:
        outlooks.async_start()

    async_at_started(hass, started)
