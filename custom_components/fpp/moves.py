"""What the shows that move have in common: names, times and automations."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import datetime, time, timedelta
from typing import Any, NamedTuple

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
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FppScheduled
from .const import CMD_START, DOMAIN

# An automation is off from this long before its usual time until this long after.
HOLD = 30

# The shows that start at another time today: which controller, when the
# schedule starts it, and when it starts instead
DATA_MOVED: HassKey[dict[str, tuple[float, float]]] = HassKey(f"{DOMAIN}_moved")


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


def _times(
    hass: HomeAssistant, entity_id: str
) -> Iterator[tuple[time, list[str], dict[str, Any]]]:
    """Yield the fixed times at which an automation runs, on which days, and why."""
    component = hass.data.get(DATA_COMPONENT)
    automation = component and component.get_entity(entity_id)
    config = (automation and automation.raw_config) or {}
    triggers = config.get("triggers", config.get("trigger")) or []
    for index, trigger in enumerate(
        triggers if isinstance(triggers, list) else [triggers]
    ):
        if (
            not isinstance(trigger, dict)
            or trigger.get("trigger", trigger.get("platform")) != "time"
            or trigger.get("enabled") is False
        ):
            continue
        days = trigger.get("weekday") or WEEKDAYS
        times = trigger.get("at")
        for at in times if isinstance(times, list) else [times]:
            text = str(at)
            # A helper with a time. One with a date is not for every evening.
            if text.startswith("input_datetime.") and (state := hass.states.get(text)):
                text = state.state
            if parsed := dt_util.parse_time(text):
                about = {
                    "id": str(trigger.get("id", index)),
                    "idx": str(index),
                    "alias": trigger.get("alias"),
                }
                yield parsed, [days] if isinstance(days, str) else days, about


@callback
def async_without_time(hass: HomeAssistant, entity_ids: list[str]) -> list[str]:
    """Return the automations that do not run at a fixed time."""
    return [item for item in entity_ids if not any(_times(hass, item))]


def find_runs(
    hass: HomeAssistant, entity_ids: Iterable[str], after: float, until: float
) -> list[Found]:
    """Find when automations run within a time, at most once each."""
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


def moved_start(hass: HomeAssistant, entry_id: str, start: datetime) -> datetime:
    """Return when a show starts, if that is not when the schedule says."""
    if moved := hass.data.get(DATA_MOVED, {}).get(entry_id):
        usual, instead = moved
        if abs(start.timestamp() - usual) <= 2:
            return dt_util.utc_from_timestamp(instead)
    return start
