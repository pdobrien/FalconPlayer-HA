"""WLED boards that belong to the show.

FPP sends them the colors of their lights over the network, and does not know
much more about them. Home Assistant has an integration of its own for WLED, so
this one never talks to the boards: it goes by the entities that are there.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.const import (
    STATE_OFF,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CoreState, HomeAssistant, State, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from .const import CONF_WLED, STILL_STARTING
from .coordinator import FppConfigEntry

WLED = "wled"
# What the entities are called in Home Assistant's integration
OVERRIDE = "live_override"
SIGNAL = "wifi_rssi"
# The option of the override that lets FPP control the lights
NO_OVERRIDE = "0"
# At this signal or less, in dBm, FPP's data may not get through in time.
WEAK = -70
# A board on Wi-Fi is gone for a moment now and then.
PATIENCE = timedelta(seconds=30)


@dataclass(frozen=True, slots=True)
class Board:
    """A WLED board that someone added to the show."""

    # The device in Home Assistant
    device: str
    outlet: str | None = None


@callback
def async_boards(hass: HomeAssistant, entry: FppConfigEntry) -> list[Board]:
    """Return the boards in the show of a player, without those that are gone."""
    boards = [Board(**item) for item in entry.options.get(CONF_WLED, [])]
    return [board for board in boards if is_wled(hass, board.device)]


@callback
def is_wled(hass: HomeAssistant, device_id: str) -> bool:
    """Return whether a device is a WLED board."""
    device = dr.async_get(hass).async_get(device_id)
    return device is not None and any(
        domain == WLED for domain, *_ in device.identifiers
    )


@callback
def async_name(hass: HomeAssistant, device_id: str) -> str:
    """Return what people call a board."""
    device = dr.async_get(hass).async_get(device_id)
    return (device and (device.name_by_user or device.name)) or "WLED"


@callback
def _async_entities(
    hass: HomeAssistant, device_id: str, disabled: bool = False
) -> list[er.RegistryEntry]:
    """Return the entities of a board, without what others added to its device."""
    return [
        entity
        for entity in er.async_entries_for_device(
            er.async_get(hass), device_id, include_disabled_entities=disabled
        )
        if entity.platform == WLED
    ]


@callback
def _async_state(hass: HomeAssistant, device_id: str, kind: str) -> State | None:
    """Return the state of an entity of a board, if there is something to tell."""
    for entity in _async_entities(hass, device_id):
        if entity.translation_key == kind:
            state = hass.states.get(entity.entity_id)
            if state and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                return state
    return None


@callback
def async_is_gone(hass: HomeAssistant, device_id: str) -> bool:
    """Return whether a board cannot be reached, and not only for a moment.

    All its entities follow the board, apart from a light or two that also
    depend on how it is set up.
    """
    states = [
        state
        for entity in _async_entities(hass, device_id)
        if (state := hass.states.get(entity.entity_id))
    ]
    if any(state.state != STATE_UNAVAILABLE for state in states):
        return False
    since = max((state.last_changed for state in states), default=None)
    return since is None or dt_util.utcnow() - since >= PATIENCE


@callback
def async_enable_signal(hass: HomeAssistant, device_id: str) -> None:
    """Turn on the sensor for the Wi-Fi signal, which is off at first.

    Home Assistant sets up the board again by itself then. When someone turned
    it off on purpose, it stays that way.
    """
    for entity in _async_entities(hass, device_id, disabled=True):
        if (
            entity.translation_key == SIGNAL
            and entity.disabled_by is er.RegistryEntryDisabler.INTEGRATION
        ):
            er.async_get(hass).async_update_entity(entity.entity_id, disabled_by=None)


@callback
def async_board_problems(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    is_starting: Callable[[str | None], bool],
) -> list[str]:
    """Return which boards do not show what FPP sends them."""
    if hass.state is not CoreState.running:
        return []  # They may still be on their way.
    problems = []
    for board in async_boards(hass, entry):
        name = async_name(hass, board.device)
        outlet = hass.states.get(board.outlet) if board.outlet else None
        if outlet and outlet.state == STATE_OFF:
            problems.append(f"{name} has no power: {outlet.name} is off")
        elif async_is_gone(hass, board.device):
            if is_starting(board.outlet):
                problems.append(f"{name}{STILL_STARTING}")
            else:
                problems.append(f"{name} cannot be reached")
        elif (
            override := _async_state(hass, board.device, OVERRIDE)
        ) and override.state != NO_OVERRIDE:
            problems.append(f"{name} ignores the show: its Live override is on")
    return problems


@callback
def async_board_notes(hass: HomeAssistant, entry: FppConfigEntry) -> list[str]:
    """Return what else is worth knowing about the boards before a show."""
    notes = []
    for board in async_boards(hass, entry):
        signal = _async_state(hass, board.device, SIGNAL)
        try:
            weak = signal is not None and float(signal.state) <= WEAK
        except ValueError:
            continue
        if weak:
            name = async_name(hass, board.device)
            notes.append(f"The Wi-Fi of {name} is weak ({signal.state} dBm)")
    return notes
