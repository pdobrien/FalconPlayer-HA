"""Waits for a controller that was not there when Home Assistant set it up.

Home Assistant tries again by itself, but waits longer each time, up to ten
minutes. Controllers that only get power for the show are off for hours, and
then have to be there within a minute or two.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HassJob, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later

from .api import FppAuthError, FppClient, FppError
from .const import LOGGER
from .coordinator import FppConfigEntry
from .power import outlet_that_is_off

INTERVAL = timedelta(seconds=10)


@callback
def async_wait_for(
    hass: HomeAssistant, entry: FppConfigEntry, client: FppClient
) -> None:
    """Set up a controller as soon as it answers."""

    @callback
    def later() -> None:
        # Not with the entry: that lets go of everything when its setup fails.
        async_call_later(
            hass,
            INTERVAL,
            HassJob(look, f"fpp wait for {entry.title}", cancel_on_shutdown=True),
        )

    async def look(_: datetime) -> None:
        if entry.state is not ConfigEntryState.SETUP_RETRY:
            return  # Someone else did, or it was turned off or removed.
        if outlet_that_is_off(hass, entry) is None:
            try:
                await client.get_info()
            except FppAuthError:
                pass  # It is there, and setting it up asks for the password.
            except FppError:
                later()
                return
            if entry.state is ConfigEntryState.SETUP_RETRY:
                LOGGER.debug("%s is there now", entry.title)
                hass.config_entries.async_schedule_reload(entry.entry_id)
            return
        later()

    later()
