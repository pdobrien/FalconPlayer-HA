"""The outlets that power the controllers and their receivers.

Many people only power their controllers for the show. When Home Assistant
knows the outlet of a controller, one that is turned off is no surprise.

Receivers have a power supply of their own, and FPP cannot tell whether one is
on: they only listen. So their outlet is all there is to go by. The same goes
for things that FPP knows nothing about, such as an FM transmitter.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FALCON_V5_RECEIVER
from .boards import async_boards as async_others, board_receiver_outlets
from .const import (
    CONF_ALWAYS_POWERED,
    CONF_POWER_SWITCH,
    CONF_RECEIVER_POWER,
    CONF_THINGS,
    DOMAIN,
    START_TIME,
    STATE_PLAYING,
)
from .coordinator import FppConfigEntry
from .wiring import DATA_WIRING
from .wled import async_boards

POWER_DOMAINS = ("switch", "light", "input_boolean")
# In place of an outlet, for what never goes off
ALWAYS = "always"


@dataclass(frozen=True, slots=True)
class Receiver:
    """A board at the other end of a cable from a controller."""

    # Its first port, with a letter for all but the first one on a cable. That
    # one only gets its letter in FPP when a second one joins it.
    key: str
    name: str
    kind: str | None
    ports: tuple[str, ...]
    props: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Thing:
    """Something that belongs to the show and only has an outlet."""

    key: str
    name: str
    outlet: str | None
    # Whether someone wants to know when it has no power
    needed: bool = True


@callback
def async_things(entry: FppConfigEntry) -> list[Thing]:
    """Return what someone added to the show of a player."""
    return [Thing(**item) for item in entry.options.get(CONF_THINGS, [])]


@callback
def async_receivers(hass: HomeAssistant, entry: FppConfigEntry) -> list[Receiver]:
    """Return the receivers that a controller has pixels on, also while it is off."""
    found = []
    for group in hass.data[DATA_WIRING].async_groups(entry):
        if (letter := group["receiver"]) is None:
            continue
        name = f"{group['first']}-{group['last']}"
        props = [prop["name"] for port in group["ports"] for prop in port["props"]]
        found.append(
            Receiver(
                f"{group['first']}{letter.removeprefix('A')}",
                f"{name} {letter}" if letter else name,
                group["kind"],
                tuple(port["name"] for port in group["ports"]),
                tuple(dict.fromkeys(prop for prop in props if prop)),
            )
        )
    return found


@callback
def outlet_of(entry: FppConfigEntry, receiver: str | None = None) -> str | None:
    """Return the entity that powers a controller or a receiver, or ALWAYS."""
    if receiver is None:
        if entry.options.get(CONF_ALWAYS_POWERED):
            return ALWAYS
        return entry.options.get(CONF_POWER_SWITCH)
    return entry.options.get(CONF_RECEIVER_POWER, {}).get(receiver)


@callback
def outlet_that_is_off(
    hass: HomeAssistant, entry: FppConfigEntry, receiver: str | None = None
) -> str | None:
    """Return the name of the outlet of a controller or receiver, if it is off.

    An outlet that is not available says nothing: it may well be on.
    """
    if (outlet := outlet_of(entry, receiver)) in (None, ALWAYS):
        return None
    state = hass.states.get(outlet)
    return state.name if state and state.state == STATE_OFF else None


@callback
def async_receiver_problems(hass: HomeAssistant, entry: FppConfigEntry) -> list[str]:
    """Return which receivers of a controller stay dark, by outlet."""
    off: dict[str, list[str]] = {}
    for receiver in async_receivers(hass, entry):
        if outlet := outlet_that_is_off(hass, entry, receiver.key):
            off.setdefault(outlet, []).append(receiver.name)
    return [
        f"Receiver {names[0]} of {entry.title} has no power: {outlet} is off"
        if len(names) == 1
        else f"Receivers {', '.join(names)} of {entry.title} have no power: "
        f"{outlet} is off"
        for outlet, names in off.items()
    ]


@callback
def async_silent_receivers(entry: FppConfigEntry) -> list[str]:
    """Return which Falcon V5 receivers never answered FPP.

    FPP asks them while it sends to the lights, and only on some boards. Those
    boards can hear receivers of any kind, but only this kind answers. It
    remembers the last answer for good, so one that stops later goes unnoticed.
    """
    data = entry.runtime_data
    if data.status.data.state != STATE_PLAYING:
        return []
    ports, listening = data.hardware.data.ports, data.hardware.data.listening
    silent = []
    for receiver in async_receivers(data.status.hass, entry):
        if receiver.kind != FALCON_V5_RECEIVER or outlet_that_is_off(
            data.status.hass, entry, receiver.key
        ):
            continue  # That is told already.
        names = [
            f"{name}{'' if name[-1:].isalpha() else 'A'}" for name in receiver.ports
        ]
        if all(name[:-1] in listening for name in names) and not any(
            f"Port {name}" in ports for name in names
        ):
            silent.append(receiver.name)
    return [f"Receiver {name} of {entry.title} does not answer" for name in silent]


@callback
def async_thing_problems(hass: HomeAssistant, entry: FppConfigEntry) -> list[str]:
    """Return what else has no power for the show."""
    problems = []
    for thing in async_things(entry):
        state = hass.states.get(thing.outlet) if thing.needed and thing.outlet else None
        if state and state.state == STATE_OFF:
            problems.append(f"{thing.name} has no power: {state.name} is off")
    return problems


class PowerUps:
    """When the outlets of the controllers went on.

    Their state alone does not tell. After a restart of Home Assistant, or when
    the connection to an outlet was gone, it looks as if it had just gone on.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._outlets: set[str] = set()
        # The last thing known for sure, so not that an outlet is unavailable
        self._is_on: dict[str, bool] = {}
        self._since: dict[str, datetime] = {}
        self._listeners: list[Callable[[], None]] = []
        self._stop: CALLBACK_TYPE | None = None
        async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._changed)
        self._follow()

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell a dashboard card about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def since(self, outlet: str | None) -> datetime | None:
        """Return when an outlet went on, if that was seen."""
        return self._since.get(outlet) if outlet else None

    @callback
    def is_starting(self, outlet: str | None) -> bool:
        """Return whether what an outlet powers may still be starting."""
        since = self.since(outlet)
        return since is not None and dt_util.utcnow() < since + START_TIME

    @callback
    def ready_at(self, entries: Iterable[FppConfigEntry]) -> datetime | None:
        """Return when everything had the time to start, if that was seen."""
        times = [
            since + START_TIME
            for entry in entries
            for outlet in (
                outlet_of(entry),
                *(board.outlet for board in async_boards(self._hass, entry)),
                *(board.outlet for board in async_others(entry)),
            )
            if (since := self.since(outlet))
        ]
        return max(times, default=None)

    @callback
    def _changed(self, _: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == DOMAIN:
            self._follow()

    @callback
    def _follow(self) -> None:
        """Follow the outlets that power a controller or a WLED board now."""
        outlets = {
            outlet
            for entry in self._hass.config_entries.async_entries(DOMAIN)
            for outlet in (
                outlet_of(entry),
                *(board.outlet for board in async_boards(self._hass, entry)),
                *(board.outlet for board in async_others(entry)),
                *(
                    outlet
                    for board in async_others(entry)
                    for outlet in board_receiver_outlets(entry, board.key).values()
                ),
            )
            if outlet not in (None, ALWAYS)
        }
        if outlets == self._outlets:
            return
        for outlet in self._outlets - outlets:
            self._is_on.pop(outlet, None)
            self._since.pop(outlet, None)
        for outlet in outlets - self._outlets:
            if state := self._hass.states.get(outlet):
                self._async_see(outlet, state)
        self._outlets = outlets
        if self._stop:
            self._stop()
        self._stop = async_track_state_change_event(
            self._hass, outlets, self._async_switched
        )

    @callback
    def _async_switched(self, event: Event[EventStateChangedData]) -> None:
        if state := event.data["new_state"]:
            self._async_see(state.entity_id, state)

    @callback
    def _async_see(self, outlet: str, state: State) -> None:
        if state.state not in (STATE_ON, STATE_OFF):
            return
        was_on = self._is_on.get(outlet)
        self._is_on[outlet] = is_on = state.state == STATE_ON
        if is_on and was_on is False:
            self._since[outlet] = state.last_changed
        elif is_on or self._since.pop(outlet, None) is None:
            return
        for update in list(self._listeners):
            update()


DATA_POWER_UPS: HassKey[PowerUps] = HassKey(f"{DOMAIN}_power_ups")
