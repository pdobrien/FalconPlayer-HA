"""Shuts controllers down before their outlet goes off.

FPP writes to its SD card, and cutting the power in the middle of that can
damage it. So this stops what plays, has each controller shut down, and only
then turns off the outlet.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.const import STATE_OFF
from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.hass_dict import HassKey

from .api import FppError
from .check import is_there
from .const import ACTIVE_STATES, CMD_STOP, DOMAIN, LOGGER, STATE_PAUSED
from .coordinator import FppConfigEntry
from .entity import is_remote
from .power import outlet_of

STOPPING = "stopping"
SHUTTING_DOWN = "shutting_down"
# It does not answer any more, but may still be writing.
FINISHING = "finishing"

# How long to wait for the lights to stop, looking this often
STOP_TRIES = 10
STOP_PAUSE = 1
# On Wi-Fi, one missing answer means nothing.
MISSING = 3
LOOK_PAUSE = 3
# FPP's web server is one of the first things to stop. The rest needs this long.
FINISH_TIME = 30
# After this many looks, something is wrong. That is about three minutes.
LOOKS = 60


@dataclass(slots=True)
class Progress:
    """How far the shutdown of the controllers on one outlet is."""

    stage: str | None
    error: str | None = None


async def _pause(seconds: float) -> None:
    await asyncio.sleep(seconds)


class Shutdowns:
    """What is shutting down now, by outlet. It goes on without the card."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._progress: dict[str, Progress] = {}
        self._listeners: list[Callable[[], None]] = []

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell a dashboard card about the progress."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def get(self, outlet: str | None) -> Progress | None:
        """Return how far it is, or why the last time failed."""
        progress = self._progress.get(outlet) if outlet else None
        if outlet and progress and progress.error:
            state = self._hass.states.get(outlet)
            if state and state.state == STATE_OFF:
                self._progress.pop(outlet)  # It is off after all.
                return None
        return progress

    @callback
    def _set(self, outlet: str, progress: Progress | None) -> None:
        if progress is None:
            self._progress.pop(outlet, None)
        else:
            self._progress[outlet] = progress
        for update in list(self._listeners):
            update()

    @callback
    def async_dismiss(self, outlet: str) -> None:
        """Forget why the last time failed."""
        if (progress := self.get(outlet)) and progress.stage is None:
            self._set(outlet, None)

    @callback
    def async_start(
        self, outlet: str, entries: list[FppConfigEntry], context: Context
    ) -> None:
        """Shut down the controllers on an outlet, and then turn it off."""
        if (progress := self.get(outlet)) and progress.stage:
            return  # busy with it
        self._set(outlet, Progress(STOPPING))
        self._hass.async_create_background_task(
            self._async_run(outlet, [e for e in entries if is_there(e)], context),
            f"fpp shut down {outlet}",
        )

    async def _async_run(
        self, outlet: str, entries: list[FppConfigEntry], context: Context
    ) -> None:
        try:
            # The one that plays first, or its remotes only stop one by one.
            for entry in entries:
                if not is_remote(entry):
                    await self._async_stop_playing(entry)
            self._set(outlet, Progress(SHUTTING_DOWN))
            results = await asyncio.gather(
                *(self._async_shut_down(entry) for entry in entries),
                return_exceptions=True,
            )
            for result in results:
                if isinstance(result, BaseException):
                    raise result
            if entries:
                self._set(outlet, Progress(FINISHING))
                await _pause(FINISH_TIME)
            await self._hass.services.async_call(
                "homeassistant",
                "turn_off",
                {"entity_id": outlet},
                blocking=True,
                context=context,
            )
        except (FppError, HomeAssistantError) as err:
            LOGGER.warning("Did not turn off %s: %s", outlet, err)
            self._set(outlet, Progress(None, str(err)))
        except BaseException:
            self._set(outlet, Progress(None, "Something went wrong. See the logs"))
            raise
        else:
            self._set(outlet, None)

    async def _async_stop_playing(self, entry: FppConfigEntry) -> None:
        status = entry.runtime_data.status
        for attempt in range(STOP_TRIES):
            if status.data.state not in (*ACTIVE_STATES, STATE_PAUSED):
                return
            if attempt == 0:
                await status.async_command(CMD_STOP)
            else:
                await _pause(STOP_PAUSE)
            await status.async_refresh()
        # It shuts down all the same, which also stops the lights.

    async def _async_shut_down(self, entry: FppConfigEntry) -> None:
        """Return once a controller does not answer any more."""
        client = entry.runtime_data.client
        await entry.runtime_data.status.async_system_action("system/shutdown")
        missing = 0
        for _ in range(LOOKS):
            await _pause(LOOK_PAUSE)
            try:
                await client.get_info()
            except FppError:
                missing += 1
                if missing >= MISSING:
                    return
            else:
                missing = 0
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="still_on",
            translation_placeholders={"name": entry.title},
        )


@callback
def controllers_on(hass: HomeAssistant, outlet: str) -> list[FppConfigEntry]:
    """Return the controllers that an outlet powers."""
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False)
        if outlet_of(entry) == outlet
    ]


DATA_SHUTDOWNS: HassKey[Shutdowns] = HassKey(f"{DOMAIN}_shutdowns")
