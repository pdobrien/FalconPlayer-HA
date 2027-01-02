"""Announcements over the music, by the Announcement Assistant plugin of FPP.

The plugin has six places for a recording. It turns the music down, plays one of
them, and turns the music up again. The lights go on as usual.

Its command always says that it worked, also when a recording is gone or when it
leaves one out. So this looks whether FPP really plays it, if FPP can tell: since
version 10, there is a list of everything that makes a sound.

The plugin's own command for stopping is not used (seen with version 1.1.5): FPP 10
may not answer anything for up to 20 seconds, because the command asks FPP while
FPP waits for it, and with FPP 9, the music stays quiet. In place of that, FPP 10
stops the recording itself. The plugin notices, and turns the music up.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FppError, FppResponseError
from .const import (
    CMD_ANNOUNCE,
    CMD_STOP_SLOT,
    DOMAIN,
    PLUGIN_ANNOUNCEMENTS,
    PLUGIN_PULSEMESH,
)
from .journal import DATA_JOURNALS
from .logs import FPP

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry
    from .plugins import Announcement, AnnouncementAssistant

# How long it may take until FPP plays it, and how often to look
STARTS_WITHIN = 8
STEP = 0.5
# How often to look whether it is over
LOOK = 3
# When nobody can tell how long a recording takes
UNKNOWN_LENGTH = 30
# The plugin does not wait for longer than this.
LONGEST = 185
# What turning the music down and up again takes at most
FADES = 5


async def _pause(seconds: float) -> None:
    await asyncio.sleep(seconds)


class Voice:
    """Speaks over the music of one player."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._entry: FppConfigEntry | None = None
        # What Home Assistant started, and until when it takes
        self.speaking: Announcement | None = None
        self._until: datetime | None = None
        self._asked: datetime | None = None
        self._lock = asyncio.Lock()
        self._timer: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []
        # Whether FPP can stop one, as far as that is known
        self.stops = True

    # What people do

    async def async_play(self, name: str) -> None:
        """Play an announcement, by its name, or its number in the plugin."""
        wanted = name.strip().casefold()
        await self._async_play(name, lambda one: one.name.casefold() == wanted)

    async def async_play_slot(self, slot: int, by_itself: bool = False) -> None:
        """Play an announcement. Names can be there twice."""
        await self._async_play(str(slot + 1), lambda one: one.slot == slot, by_itself)

    async def _async_play(
        self, name: str, is_it: Callable[[Announcement], bool], by_itself: bool = False
    ) -> None:
        entry = self._get_entry()
        async with self._lock:
            plugin, wanted = await self._async_find(entry, name, is_it)
            heard = await self._async_heard(entry)
            if self._is_busy(heard, plugin):
                # One that nobody asked for can wait.
                if by_itself or not wanted.interrupts:
                    raise ServiceValidationError(
                        translation_domain=DOMAIN, translation_key="announcement_busy"
                    )
                if self.stops:
                    await self._async_quiet(entry, plugin)
                    await _pause(3 * STEP)  # The music comes back.
            elif self._asked and not wanted.interrupts:
                # The plugin leaves out what comes too soon, and tells nobody.
                # It counts in whole seconds, so one more is on the safe side.
                rest = self._asked + timedelta(seconds=plugin.pause + 1)
                if (left := (rest - dt_util.utcnow()).total_seconds()) > 0:
                    await _pause(left)
            self._asked = dt_util.utcnow()
            self._stop_timer()
            self._until = None
            self._set(wanted)
            try:
                if not await self._async_send(
                    entry,
                    lambda now: wanted.file in now or self.speaking is not wanted,
                    CMD_ANNOUNCE,
                    wanted.slot,
                ):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="announcement_space"
                        if wanted.spaced
                        else "announcement_silent",
                        translation_placeholders={"name": wanted.name},
                    )
            except HomeAssistantError:
                self._set(None)
                raise
            if self.speaking is not wanted:
                return  # Someone stopped it already.
            took = wanted.length or UNKNOWN_LENGTH
            self._until = dt_util.utcnow() + timedelta(seconds=took + FADES)
            self._look_in(min(took + FADES, LOOK))
        text = f"Announcement: {wanted.name}{' (by itself)' if by_itself else ''}"
        self._hass.data[DATA_JOURNALS].async_add(entry, FPP, False, text, always=True)

    async def async_stop(self) -> None:
        """Stop what speaks, whoever started it."""
        entry = self._get_entry()
        await self._async_heard(entry)
        if not self.stops:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="announcement_no_stop"
            )
        plugin = entry.runtime_data.plugins.data.announcements
        self._set(None)
        if plugin:
            await self._async_quiet(entry, plugin)

    def _get_entry(self) -> FppConfigEntry:
        entry = self._entry
        if entry is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="psa_only_player"
            )
        if PLUGIN_ANNOUNCEMENTS not in entry.runtime_data.plugins.data.installed:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="announcement_no_plugin"
            )
        return entry

    async def _async_find(
        self, entry: FppConfigEntry, name: str, is_it: Callable[[Announcement], bool]
    ) -> tuple[AnnouncementAssistant, Announcement]:
        found = None
        for attempt in range(2):
            if attempt:  # It may be new, or its recording was gone.
                await entry.runtime_data.plugins.async_refresh()
            plugin = entry.runtime_data.plugins.data.announcements
            if plugin is None:
                continue
            known = plugin.announcements
            found = next(
                filter(is_it, known),
                next((one for one in known if str(one.slot + 1) == name.strip()), None),
            )
            if found and not found.missing:
                return plugin, found
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="announcement_missing" if found else "announcement_unknown",
            translation_placeholders={"name": found.name if found else name},
        )

    # What FPP plays

    async def _async_heard(self, entry: FppConfigEntry) -> dict[str, int] | None:
        """Return what FPP plays besides the show, or None if it does not tell."""
        try:
            heard = await entry.runtime_data.status.client.get_overlaid_media()
        except FppResponseError:
            self.stops = False  # FPP 9 does not know this question.
            return None
        except FppError:
            return None  # Ask again.
        self.stops = True
        return heard

    def _is_busy(
        self, heard: dict[str, int] | None, plugin: AnnouncementAssistant | None
    ) -> bool:
        if heard is None:
            return self.speaking is not None
        return plugin is not None and any(
            one.file in heard for one in plugin.announcements
        )

    async def _async_quiet(
        self, entry: FppConfigEntry, plugin: AnnouncementAssistant
    ) -> None:
        """Stop all of them."""
        heard = await self._async_heard(entry) or {}
        for file in {one.file for one in plugin.announcements}.intersection(heard):
            await self._async_send(
                entry,
                lambda now, file=file: file not in now,
                CMD_STOP_SLOT,
                heard[file],
            )

    async def _async_send(
        self,
        entry: FppConfigEntry,
        is_done: Callable[[dict[str, int]], bool],
        command: str,
        *args: Any,
    ) -> bool:
        """Send a command once, and return whether FPP did it.

        What FPP plays tells that, and not whether there was an answer in time.
        """
        sending = self._hass.async_create_task(
            entry.runtime_data.status.async_command(command, *args)
        )
        # Nobody may be interested in its answer any more.
        sending.add_done_callback(lambda task: task.cancelled() or task.exception())
        for _ in range(int(STARTS_WITHIN / STEP)):
            heard = await self._async_heard(entry)
            if not self.stops:
                await sending
                return True
            if heard is not None and is_done(heard):
                return True
            await _pause(STEP)
        if sending.done():
            await sending  # raises what went wrong
        return False

    @callback
    def _look_in(self, seconds: float) -> None:
        self._stop_timer()

        @callback
        def look(_: datetime) -> None:
            self._timer = None
            if self._entry:
                self._entry.async_create_background_task(
                    self._hass, self._async_look(), f"fpp voice {self._entry.title}"
                )

        self._timer = async_call_later(self._hass, seconds, look)

    @callback
    def _stop_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None

    async def _async_look(self) -> None:
        """Find out whether it is over."""
        entry, speaking, until = self._entry, self.speaking, self._until
        if entry is None or speaking is None or until is None:
            return
        heard = await self._async_heard(entry)
        if speaking is not self.speaking or until is not self._until:
            return  # Something happened in the meantime.
        left = (until - dt_util.utcnow()).total_seconds()
        if heard is None:
            over = left <= 0
        else:
            over = speaking.file not in heard or left <= -LONGEST
        if over:
            entry.runtime_data.plugins.async_played()
            self._set(None)
        else:
            self._look_in(min(max(left, 1), LOOK))

    # Following the player

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Work for a player."""
        self._entry = entry

        @callback
        def stop() -> None:
            self._set(None)
            self._entry = None  # It may be a remote the next time.

        return stop

    @callback
    def _set(self, speaking: Announcement | None) -> None:
        if speaking is None:
            self._stop_timer()
            self._until = None
        if speaking != self.speaking:
            self.speaking = speaking
            for update in list(self._listeners):
                update()

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell a dashboard card about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)


class Voices:
    """One for each player."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._known: dict[str, Voice] = {}

    @callback
    def get(self, entry: FppConfigEntry) -> Voice:
        """Return the one of a player."""
        return self._known.setdefault(entry.entry_id, Voice(self._hass))

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a player that was removed."""
        self._known.pop(entry.entry_id, None)

    @callback
    def async_describe(self, entry: FppConfigEntry) -> dict[str, Any] | None:
        """Return everything for the card, or None without the plugin."""
        if entry.state is not ConfigEntryState.LOADED:
            return None
        plugins = entry.runtime_data.plugins.data
        if (plugin := plugins.announcements) is None:
            return None
        speaking = self.get(entry).speaking
        return {
            "announcements": [
                {
                    "slot": one.slot,
                    "name": one.name,
                    "file": one.file,
                    "length": one.length,
                    "missing": one.missing,
                    "spaced": one.spaced,
                    "interrupts": one.interrupts,
                }
                for one in plugin.announcements
            ],
            "speaking": speaking.slot if speaking else None,
            "stops": self.get(entry).stops,
            # Phones play their own copy of the song, without the announcement.
            "phones": PLUGIN_PULSEMESH in plugins.installed,
        }


DATA_VOICES: HassKey[Voices] = HassKey(f"{DOMAIN}_voices")
