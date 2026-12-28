"""The outlets that power the controllers and their receivers.

Many people only power their controllers for the show. When Home Assistant
knows the outlet of a controller, one that is turned off is no surprise.

Receivers have a power supply of their own, and FPP cannot tell whether one is
on: they only listen. So their outlet is all there is to go by.
"""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant, callback

from .const import CONF_ALWAYS_POWERED, CONF_POWER_SWITCH, CONF_RECEIVER_POWER
from .coordinator import FppConfigEntry
from .wiring import DATA_WIRING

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
