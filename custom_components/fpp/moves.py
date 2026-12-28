"""What the shows that move have in common: names, times and automations."""

from __future__ import annotations

from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Iterator
from datetime import date, datetime, time, timedelta
from typing import Any, NamedTuple, Protocol

from homeassistant.components.automation import DATA_COMPONENT, DOMAIN as AUTOMATION
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    WEEKDAYS,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
import voluptuous as vol

from .api import FppScheduled
from .const import CMD_START, DOMAIN, LOGGER

SUN_EVENT_NAMES = ("sunrise", "sunset")

# An automation is off from this long before its usual time until this long after.
HOLD = 30
# How far that is
WAITING = "waiting"
HELD = "held"
FREE = "free"

# The shows that start at another time today: which controller, when the
# schedule starts it, and when it starts instead
DATA_MOVED: HassKey[dict[str, tuple[float, float]]] = HassKey(f"{DOMAIN}_moved")


# The shows that someone wants to skip, by their usual start
DATA_SKIPPED: HassKey[dict[str, set[float]]] = HassKey(f"{DOMAIN}_skipped")


class Held(Protocol):
    """An automation that must not run at its usual time."""

    entity_id: str | None
    at: float
    hold: str


class Found(NamedTuple):
    """When an automation runs."""

    entity_id: str
    at: float
    # Which trigger it is, for an automation that does other things at other times
    trigger: dict[str, Any] | None = None


def move_error(key: str, **placeholders: str) -> HomeAssistantError:
    """Return what to tell someone who asks for the impossible."""
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


def timestamp() -> float:
    """Return the time."""
    return dt_util.utcnow().timestamp()


def local(at: float) -> datetime:
    """Return a time where Home Assistant is."""
    return dt_util.as_local(dt_util.utc_from_timestamp(at))


def clock(at: float) -> str:
    """Return a time to read."""
    return f"{local(at):%H:%M}"


def describe(item: FppScheduled) -> str:
    """Name an entry of FPP's schedule."""
    if item.command == CMD_START:
        return f"Start {', '.join(item.args[:1])}"
    return f"{item.command} (MultiSync)" if item.multisync else item.command


def without_repeating(schedule: Iterable[FppScheduled]) -> list[FppScheduled]:
    """Return the commands of a schedule, without entries that repeat in a day."""
    found = [item for item in schedule if not item.is_show]
    times = Counter((item.entry, local(item.start).date()) for item in found)
    return [
        item
        for item in found
        if item.entry is None or times[item.entry, local(item.start).date()] == 1
    ]


def _triggers(hass: HomeAssistant, entity_id: str) -> list[Any]:
    component = hass.data.get(DATA_COMPONENT)
    automation = component and component.get_entity(entity_id)
    config = (automation and automation.raw_config) or {}
    triggers = config.get("triggers", config.get("trigger")) or []
    return triggers if isinstance(triggers, list) else [triggers]


def _kind(trigger: Any) -> str | None:
    """Return what starts it, unless it is turned off."""
    if not isinstance(trigger, dict) or trigger.get("enabled") is False:
        return None
    return trigger.get("trigger", trigger.get("platform"))


def _about(trigger: dict[str, Any], index: int) -> dict[str, Any]:
    return {
        "id": str(trigger.get("id", index)),
        "idx": str(index),
        "alias": trigger.get("alias"),
    }


def _times(
    hass: HomeAssistant, entity_id: str
) -> Iterator[tuple[time, list[str], dict[str, Any]]]:
    """Yield the fixed times at which an automation runs, on which days, and why."""
    for index, trigger in enumerate(_triggers(hass, entity_id)):
        if _kind(trigger) != "time":
            continue
        days = trigger.get("weekday") or WEEKDAYS
        times = trigger.get("at")
        for at in times if isinstance(times, list) else [times]:
            text = str(at)
            # A helper with a time. One with a date is not for every evening.
            if text.startswith("input_datetime.") and (state := hass.states.get(text)):
                text = state.state
            if parsed := dt_util.parse_time(text):
                days = [days] if isinstance(days, str) else days
                yield parsed, days, _about(trigger, index)


@callback
def async_without_time(hass: HomeAssistant, entity_ids: list[str]) -> list[str]:
    """Return the automations that do not run at a fixed time."""
    return [item for item in entity_ids if not any(_times(hass, item))]


def _sun_times(
    hass: HomeAssistant, entity_id: str, day: date
) -> Iterator[tuple[float, dict[str, Any]]]:
    """Yield when an automation runs because of the sun."""
    for index, trigger in enumerate(_triggers(hass, entity_id)):
        if _kind(trigger) != "sun" or trigger.get("event") not in SUN_EVENT_NAMES:
            continue
        try:
            offset = cv.time_period(trigger.get("offset") or 0)
        except vol.Invalid:
            continue
        if at := get_astral_event_date(hass, trigger["event"], day):
            yield (at + offset).timestamp(), _about(trigger, index)


def find_runs(
    hass: HomeAssistant,
    entity_ids: Iterable[str],
    after: float,
    until: float,
    sun: bool = False,
) -> list[Found]:
    """Find when automations run within a time, at most once each.

    With the sun, also those that run at sunrise or sunset.
    """
    found = []
    for entity_id in entity_ids:
        if not hass.states.is_state(entity_id, STATE_ON):
            continue
        times: dict[float, dict[str, Any]] = {}
        for usual, weekdays, about in _times(hass, entity_id):
            for day in (0, 1):
                at = datetime.combine(
                    local(after).date() + timedelta(days=day),
                    usual,
                    dt_util.get_default_time_zone(),
                )
                if (
                    after < at.timestamp() <= until
                    and WEEKDAYS[at.weekday()] in weekdays
                ):
                    times.setdefault(at.timestamp(), about)
        for day in (0, 1) if sun else ():
            date_ = local(after).date() + timedelta(days=day)
            for moment, about in _sun_times(hass, entity_id, date_):
                if after < moment <= until:
                    times.setdefault(moment, about)
        found += [Found(entity_id, at, times[at]) for at in sorted(times)]
    return found


def name_of(hass: HomeAssistant, entity_id: str) -> str:
    """Return the name of an automation."""
    state = hass.states.get(entity_id)
    return state.name if state else entity_id


async def async_turn(hass: HomeAssistant, entity_id: str, on: bool) -> None:
    """Turn an automation on or off, but let it finish what it does."""
    data: dict[str, Any] = {ATTR_ENTITY_ID: entity_id}
    if not on:
        data["stop_actions"] = False
    await hass.services.async_call(
        AUTOMATION, SERVICE_TURN_ON if on else SERVICE_TURN_OFF, data, blocking=True
    )


@callback
def async_run(
    hass: HomeAssistant, entity_id: str, trigger: dict[str, Any] | None
) -> None:
    """Run an automation as if it were its usual time.

    The action for this does not tell which trigger it is, and then an
    automation that looks at that does nothing.
    """
    component = hass.data.get(DATA_COMPONENT)
    if not (automation := component and component.get_entity(entity_id)):
        return
    about = {
        **(trigger or {}),
        "platform": "time",
        "now": dt_util.now(),
        "description": "time",
        "entity_id": None,
    }
    hass.async_create_task(
        automation.async_trigger({"trigger": about}), f"fpp moved {entity_id}"
    )


async def async_hold(
    hass: HomeAssistant, item: Held, save: Callable[[], Awaitable[None]]
) -> float | None:
    """Keep an automation from running at its usual time. Return when to go on."""
    if item.entity_id is None or item.hold == FREE:
        return None
    now = timestamp()
    if now < item.at - HOLD:
        return item.at - HOLD
    try:
        if now < item.at + HOLD:
            if hass.states.is_state(item.entity_id, STATE_ON):
                item.hold = HELD
                await save()
                await async_turn(hass, item.entity_id, False)
            elif item.hold == WAITING:
                item.hold = FREE  # Someone turned it off.
                return None
            return item.at + HOLD
        if item.hold == HELD:
            await async_turn(hass, item.entity_id, True)
    except HomeAssistantError as err:
        LOGGER.error("Could not hold %s: %s", item.entity_id, err)
    item.hold = FREE
    return None


def is_skipped(hass: HomeAssistant, entry_id: str, start: datetime) -> bool:
    """Return whether someone wants to skip the show that starts then."""
    skipped = hass.data.get(DATA_SKIPPED, {}).get(entry_id, ())
    return any(abs(start.timestamp() - usual) <= 2 for usual in skipped)


def moved_start(hass: HomeAssistant, entry_id: str, start: datetime) -> datetime:
    """Return when a show starts, if that is not when the schedule says."""
    if moved := hass.data.get(DATA_MOVED, {}).get(entry_id):
        usual, instead = moved
        if abs(start.timestamp() - usual) <= 2:
            return dt_util.utc_from_timestamp(instead)
    return start
