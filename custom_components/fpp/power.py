"""The outlets that power the controllers.

Many people only power their controllers for the show. When Home Assistant
knows the outlet of a controller, one that is turned off is no surprise.
"""

from __future__ import annotations

from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant, callback

from .const import CONF_POWER_SWITCH
from .coordinator import FppConfigEntry

POWER_DOMAINS = ("switch", "light", "input_boolean")


@callback
def outlet_that_is_off(hass: HomeAssistant, entry: FppConfigEntry) -> str | None:
    """Return the name of the outlet of a controller, if it is off.

    An outlet that is not available says nothing: it may well be on.
    """
    if not (outlet := entry.options.get(CONF_POWER_SWITCH)):
        return None
    state = hass.states.get(outlet)
    return state.name if state and state.state == STATE_OFF else None
