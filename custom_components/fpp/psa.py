"""Announcements (PSAs): short sequences between the songs, when someone wants one.

FPP remembers only one thing to play after the current item, and Remote Falcon puts
the songs of the visitors there, in the last seconds of each song. So a PSA waits
here, goes to FPP shortly before that, and if a visitor's song took its place, it
interrupts that song in its first second. FPP goes on with the song afterwards.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FppStatus
from .const import (
    CMD_INSERT_NEXT,
    CMD_INSERT_NOW,
    CONF_PSAS,
    CONF_PSAS_LEFT_OUT,
    CONF_REMOTE_FALCON_TOKEN,
    DOMAIN,
    LOGGER,
    PLUGIN_REMOTE_FALCON,
    STATE_PAUSED,
    STATE_PLAYING,
)

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry, FppRuntimeData
    from .plugins import RemoteFalconSong

# More than anyone needs
MOST = 50
# Where a PSA comes from, unless someone chose it here
REMOTE_FALCON = "remote_falcon"

# So many seconds before the end of a song, FPP gets what comes next. Remote Falcon
# asks for the next song later than that (3 seconds, if nobody changed it).
LEAD = 10
# With less than this left, a visitor's song may be waiting in FPP already.
TAKEN = 6
# FPP needs a moment to go on.
MOMENT = 0.7
# How often to look whether the next item plays, and for how long
LOOK = 1
PATIENCE = 20
# A player without anything to play may only be between two items.
STOPPED = 15
BETWEEN = "Global Pause"

AFTER_SONG = "after_song"
NOW = "now"


def psas_of(entry: FppConfigEntry) -> dict[str, str]:
    """Return the names of the PSAs of a player, by their sequence or playlist."""
    return {item["file"]: item["name"] for item in entry.options.get(CONF_PSAS, [])}


def playing_psa(entry: FppConfigEntry, status: FppStatus) -> str | None:
    """Return the PSA that plays, whoever started it."""
    if status.state not in (STATE_PLAYING, STATE_PAUSED):
        return None
    known = psas_of(entry)
    return next(
        (name for name in (status.playlist, status.sequence) if name in known), None
    )


@callback
def async_save_psas(
    hass: HomeAssistant, entry: FppConfigEntry, psas: list[dict[str, str]]
) -> None:
    """Remember which ones someone wants, and which ones not."""
    chosen = {psa["file"] for psa in psas}
    # Where they come from stays, also when someone gives them another name.
    sources = {
        psa["file"]: psa["source"]
        for psa in entry.options.get(CONF_PSAS, [])
        if "source" in psa
    }
    psas = [
        psa | ({"source": sources[psa["file"]]} if psa["file"] in sources else {})
        for psa in psas
    ]
    left_out = [
        file
        for file in dict.fromkeys(
            [*entry.options.get(CONF_PSAS_LEFT_OUT, []), *psas_of(entry)]
        )
        if file not in chosen
    ]
    options = dict(entry.options) | {CONF_PSAS: psas, CONF_PSAS_LEFT_OUT: left_out}
    hass.config_entries.async_update_entry(
        entry,
        options={
            key: value
            for key, value in options.items()
            if value or key not in (CONF_PSAS, CONF_PSAS_LEFT_OUT)
        },
    )
    if entry.state is ConfigEntryState.LOADED:
        entry.runtime_data.status.async_update_listeners()


@callback
def async_add_from_remote_falcon(
    hass: HomeAssistant, entry: FppConfigEntry, found: Sequence[RemoteFalconSong]
) -> None:
    """Add the PSAs that Remote Falcon knows, unless someone took them out."""
    known = psas_of(entry)
    left_out = entry.options.get(CONF_PSAS_LEFT_OUT, [])
    system = entry.runtime_data.system.data
    files = {name.casefold(): name for name in (*system.playlists, *system.sequences)}
    new, theirs = {}, set()
    for song in found:
        name = song.sequence.casefold()
        file = files.get(f"{name}.fseq") or files.get(name)
        if file:
            theirs.add(file)
        if file and file not in known and file not in left_out:
            new[file] = song.title.removesuffix(".fseq")[:100]
    before = entry.options.get(CONF_PSAS, [])
    psas = [*before, *({"file": file, "name": name} for file, name in new.items())]
    # Also those from before this was remembered
    psas = [
        psa | ({"source": REMOTE_FALCON} if psa["file"] in theirs else {})
        for psa in psas[:MOST]
    ]
    if psas != before:
        async_save_psas(hass, entry, psas)


async def async_find_playable(data: FppRuntimeData, name: str) -> str:
    """Check a name. FPP itself says OK to starting something unknown."""
    for attempt in range(2):
        system = data.system.data
        for candidate in (name, f"{name}.fseq"):
            if candidate in system.playlists or candidate in system.sequences:
                return candidate
        if attempt == 0:  # It may have been uploaded a moment ago.
            await data.system.async_refresh()
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="unknown_playlist",
        translation_placeholders={"name": name},
    )


def _is_playing(status: FppStatus, file: str) -> bool:
    return status.state in (STATE_PLAYING, STATE_PAUSED) and file in (
        status.playlist,
        status.sequence,
    )


type Item = tuple[str | None, int | None, str | None, str | None]


def _item(status: FppStatus) -> Item:
    return status.playlist, status.playlist_index, status.sequence, status.song


class Announcer:
    """Plays the PSAs of one player."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._entry: FppConfigEntry | None = None
        # Those that wait for the end of a song, the next one first
        self.waiting: list[str] = []
        # The song after which the first one plays, and how far that was
        self._after: tuple[Item, int] | None = None
        # Whether it is in FPP already. It cannot be taken back then.
        self.sent = False
        # Those that nobody asked for
        self._by_itself: set[str] = set()
        # When it interrupted another song, and since when nothing plays
        self._forced: float | None = None
        self._idle: float | None = None
        self._lock = asyncio.Lock()
        self._timer: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []

    # What people do

    async def async_play_by_itself(self, file: str, when: str) -> None:
        """Play one that nobody asked for, and only during a show."""
        if (entry := self._entry) is None or file in self.waiting:
            return
        system = entry.runtime_data.system.data
        if file not in system.playlists and file not in system.sequences:
            return  # The card tells that it is not there any more.
        if when == NOW:
            await self.async_play(file, NOW, only_while_playing=True)
            return
        self.waiting.append(file)
        self._by_itself.add(file)
        self._tell()
        await self._async_step()

    async def async_play(
        self, name: str, when: str, only_while_playing: bool = False
    ) -> None:
        """Play something after the current song, or right now."""
        if (entry := self._entry) is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="psa_only_player"
            )
        by_name = {name.casefold(): file for file, name in psas_of(entry).items()}
        data = entry.runtime_data
        file = await async_find_playable(data, by_name.get(name.casefold(), name))
        await data.status.async_refresh()
        status = data.status.data
        if status.state not in (STATE_PLAYING, STATE_PAUSED):
            if status.state and status.state.startswith("stopping"):
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="psa_too_late"
                )
            if not only_while_playing:
                await data.status.async_command(CMD_INSERT_NOW, file)
            return
        if when == NOW:
            if not self._may_be_taken(status):
                self._take_out(file)
                await data.status.async_command(CMD_INSERT_NOW, file)
                self._tell()
                return
            # In a few seconds, as the first one
            if not self.sent:
                self._take_out(file)
                self.waiting.insert(0, file)
                self._after = None
        elif status.ending:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="psa_too_late"
            )
        if file not in self.waiting:
            self.waiting.append(file)
        self._tell()
        await self._async_step()

    @callback
    def async_cancel(self, file: str) -> bool:
        """Take one back. Return False if FPP has it already."""
        if self.sent and self.waiting[:1] == [file]:
            return False
        self._take_out(file)
        self._tell()
        return True

    @callback
    def _take_out(self, file: str) -> None:
        if file in self.waiting and not (self.sent and self.waiting[0] == file):
            if self.waiting[0] == file:
                self._after = None
            self.waiting.remove(file)
            self._by_itself.discard(file)

    # Following the player

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Look at each change of the player."""
        self._entry = entry

        @callback
        def look() -> None:
            if self.waiting:
                self._start_step(refresh=False)

        stop_listening = entry.runtime_data.status.async_add_listener(look)
        look()

        @callback
        def stop() -> None:
            stop_listening()
            self._stop_timer()
            self._entry = None  # It may be a remote the next time.

        return stop

    @callback
    def _start_step(self, refresh: bool) -> None:
        if self._entry is None:
            return
        self._entry.async_create_background_task(
            self._hass, self._async_step(refresh), f"fpp psa {self._entry.title}"
        )

    @callback
    def _look_in(self, seconds: float) -> None:
        self._stop_timer()

        @callback
        def look(_: datetime) -> None:
            self._timer = None
            self._start_step(refresh=True)

        self._timer = async_call_later(self._hass, max(seconds, LOOK / 2), look)

    @callback
    def _stop_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None

    async def _async_step(self, refresh: bool = False) -> None:
        """Do what is due for the first one that waits."""
        entry = self._entry
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            return
        coordinator = entry.runtime_data.status
        if refresh:
            await coordinator.async_refresh()
        async with self._lock:
            if not self.waiting:
                self._stop_timer()
                return
            if not coordinator.last_update_success:
                self._look_in(PATIENCE)
                return
            try:
                await self._async_go_on(entry, coordinator.data)
            except HomeAssistantError as err:
                LOGGER.warning("Could not play a PSA on %s: %s", entry.title, err)
                self._done()

    async def _async_go_on(self, entry: FppConfigEntry, status: FppStatus) -> None:
        file, now = self.waiting[0], dt_util.utcnow().timestamp()
        command = entry.runtime_data.status.async_command
        if status.state == STATE_PAUSED and not _is_playing(status, file):
            return  # The next change comes when it goes on.
        if status.state != STATE_PLAYING and not _is_playing(status, file):
            self._idle = self._idle or now
            if now - self._idle >= STOPPED:
                self._give_up()
            else:
                self._look_in(STOPPED)
            return
        self._idle = None
        item, elapsed, left = _item(status), status.elapsed or 0, status.remaining
        another = self._after is not None and (
            item != self._after[0] or elapsed < self._after[1]
        )
        if another and _is_playing(status, file):
            self._done()
            if self.waiting:
                self._look_in(LOOK)
            return
        if self._forced is not None:
            # On its way
            if now - self._forced >= PATIENCE:
                self._done()
            else:
                self._look_in(LOOK)
            return

        if self._after is None:
            if not left and elapsed <= LOOK:
                self._look_in(LOOK)  # It just began, and FPP does not know yet.
                return
            if left is not None and left > LEAD:
                self._look_in(left - LEAD)
                return
            self._after = item, elapsed
            if not self._may_be_taken(status):
                self.sent = True
                self._tell()
                await command(CMD_INSERT_NEXT, file)
            self._look_in((left or 0) + MOMENT)
            return
        if (
            BETWEEN in (status.sequence, status.song, status.playlist)
            or not (status.sequence or status.song)
            or not another
        ):
            self._look_in(max((left or 0) + MOMENT, LOOK))
            return
        if file in self._by_itself and playing_psa(entry, status):
            self._done()  # Remote Falcon played one, and one is enough.
            return
        # Another song plays, so its place was taken.
        self._forced, self.sent = now, True
        self._tell()
        await command(CMD_INSERT_NOW, file)
        self._look_in(LOOK)

    def _may_be_taken(self, status: FppStatus) -> bool:
        """Return whether FPP may have a visitor's song, which would be lost."""
        assert self._entry is not None
        return (
            PLUGIN_REMOTE_FALCON in self._entry.runtime_data.plugins.data.installed
            and status.state == STATE_PLAYING
            and status.remaining is not None
            and status.remaining < TAKEN
        )

    @callback
    def _done(self) -> None:
        """Go on with the next one."""
        self._stop_timer()
        self._by_itself.difference_update(self.waiting[:1])
        del self.waiting[:1]
        self._after = self._forced = self._idle = None
        self.sent = False
        self._tell()

    @callback
    def _give_up(self) -> None:
        """Forget all of them: the show is over."""
        self.waiting.clear()
        self._by_itself.clear()
        self._done()

    # For the card

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell a dashboard card about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def async_tell(self) -> None:
        """Tell the cards that something around the PSAs changed."""
        self._tell()

    @callback
    def _tell(self) -> None:
        for update in list(self._listeners):
            update()


class Announcers:
    """One for each player. They go on when its settings change."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._known: dict[str, Announcer] = {}

    @callback
    def get(self, entry: FppConfigEntry) -> Announcer:
        """Return the one of a player."""
        return self._known.setdefault(entry.entry_id, Announcer(self._hass))

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a player that was removed."""
        self._known.pop(entry.entry_id, None)

    @callback
    def async_describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return everything for the card."""
        announcer = self.get(entry)
        loaded = entry.state is ConfigEntryState.LOADED
        status = entry.runtime_data.status if loaded else None
        there = status is not None and status.last_update_success
        files: set[str] = set()
        if loaded:
            system = entry.runtime_data.system.data
            files = {*system.playlists, *system.sequences}
        return {
            "psas": [
                {
                    "file": psa["file"],
                    "name": psa["name"],
                    "missing": there and psa["file"] not in files,
                    "source": psa.get("source"),
                }
                for psa in entry.options.get(CONF_PSAS, [])
            ],
            "waiting": list(announcer.waiting),
            "sent": announcer.sent,
            "playing": playing_psa(entry, status.data) if there and status else None,
            "online": there,
            # Whether Remote Falcon adds its own, or could
            "remote_falcon": "asked"
            if entry.options.get(CONF_REMOTE_FALCON_TOKEN)
            else "installed"
            if loaded
            and PLUGIN_REMOTE_FALCON in entry.runtime_data.plugins.data.installed
            else None,
        }


DATA_ANNOUNCERS: HassKey[Announcers] = HassKey(f"{DOMAIN}_announcers")
