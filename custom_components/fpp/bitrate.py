"""Finds the songs whose MP3 file has a variable bitrate.

In such a file, a place in the song is only an estimate, and so can be its length.
Then the lights may not be where the music is. xLights warns about them as well.

FPP does not tell this. So read the beginning of each file, once, and only while
nothing plays. Only the songs of the next shows count.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import FppClient, FppError, FppResponseError
from .const import ACTIVE_STATES, DOMAIN, LOGGER
from .coordinator import FppConfigEntry

SAVE_DELAY = 10
FIRST_LOOK = 60
TICK = timedelta(minutes=5)
# How often to look for new or changed files
USUAL = timedelta(hours=1)
# Between two files, and how long before a show to leave the controller alone
PAUSE = 0.5
BEFORE_SHOW = timedelta(minutes=3)
# The notes of a file are at most this big, pictures included.
MAX_TAG = 20_000_000
# About a hundred frames or more, when the file itself does not tell
ENOUGH = 64 * 1024
FEWEST = 20
# Name this many songs in the check
NAMED = 3

# In kbit/s, for layer 3 of MPEG 1, and of MPEG 2 and 2.5
BITRATES = {
    True: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    False: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
# What LAME calls the ways to a constant bitrate
CONSTANT = (1, 8)


def tag_size(data: bytes) -> int:
    """Return how long the notes at the beginning are, or 0 without any."""
    if len(data) < 10 or data[:3] != b"ID3" or any(byte & 0x80 for byte in data[6:10]):
        return 0
    size = data[6] << 21 | data[7] << 14 | data[8] << 7 | data[9]
    return size + (20 if data[5] & 0x10 else 10)


def _frame(data: bytes, at: int) -> tuple[int, int, bool, bool] | None:
    """Return the bitrate, the length and the kind of a frame of layer 3."""
    if at + 4 > len(data) or data[at] != 0xFF or data[at + 1] & 0xE6 != 0xE2:
        return None
    version = data[at + 1] >> 3 & 3
    bitrate, rate = data[at + 2] >> 4, data[at + 2] >> 2 & 3
    if version == 1 or not 0 < bitrate < 15 or rate == 3:
        return None
    first = version == 3
    kbits = BITRATES[first][bitrate]
    length = (144000 if first else 72000) * kbits // RATES[version][rate]
    length += data[at + 2] >> 1 & 1
    return kbits, length, first, data[at + 3] >> 6 == 3


def is_variable(data: bytes) -> bool | None:
    """Return whether the bitrate changes, or None when this is no usual MP3."""
    at = 0
    while at < len(data) - 4:
        # Two frames in a row, because other data can look like the start of one
        if (frame := _frame(data, at)) and _frame(data, at + frame[1]):
            break
        at += 1
    else:
        return None
    first, mono = frame[2:]
    begin = at + 4 + ((17 if mono else 32) if first else (9 if mono else 17))
    told = data[begin : begin + 4]
    found = []
    start = at
    while this := _frame(data, start):
        found.append(this[0])
        start += this[1]
    if told in (b"Xing", b"Info") or data[at + 36 : at + 40] == b"VBRI":
        # The first frame has no music, but tells about all the others.
        del found[0]
        if told == b"Info":
            return False
        if told == b"Xing" and (method := _method(data, begin)):
            return method not in CONSTANT
        if data[at + 36 : at + 40] == b"VBRI":
            return True
    if len(found) < FEWEST:
        return None
    return len(set(found)) > 1


def _method(data: bytes, begin: int) -> int:
    """Return how LAME made a file, or 0 when another program did."""
    flags = int.from_bytes(data[begin + 4 : begin + 8], "big")
    at = begin + 8
    for bit, size in ((1, 4), (2, 4), (4, 100), (8, 4)):
        if flags & bit:
            at += size
    name, method = data[at : at + 4], data[at + 9 : at + 10]
    return method[0] & 0x0F if name in (b"LAME", b"Lavc", b"Lavf") and method else 0


async def async_read(client: FppClient, name: str) -> bool | None:
    """Return whether a file on a controller has a variable bitrate."""
    start = 0
    data = await client.read_song(name, 0, 4096)
    for _ in range(3):  # Some programs put notes before notes.
        if not (size := tag_size(data)):
            break
        start += size
        if start > MAX_TAG:
            return None
        data = await client.read_song(name, start, 4096)
    if start == 0 or len(data) == 4096:
        data = await client.read_song(name, start, ENOUGH)
    return is_variable(data)


class Bitrates:
    """What is known about the songs of each player."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.bitrates")
        # files: name -> size, time, whether it is variable. songs: what the next
        # shows play. fine: those that someone leaves as they are.
        self._known: dict[str, dict[str, Any]] = {}
        self._looked: dict[str, datetime] = {}
        self._looking: set[str] = set()
        self._listeners: list[Callable[[], None]] = []

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, known in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = known

    @callback
    def async_variable(self, entry: FppConfigEntry) -> list[str]:
        """Return the songs of the next shows that have a variable bitrate."""
        known = self._known.get(entry.entry_id, {})
        files, fine = known.get("files", {}), known.get("fine", {})
        return [
            name
            for name in known.get("songs", [])
            if name in files and files[name][2] and fine.get(name) != files[name][0]
        ]

    @callback
    def async_notes(self, entry: FppConfigEntry) -> list[str]:
        """Return what is worth knowing before a show."""
        names = [name[:-4] for name in self.async_variable(entry)]
        if not names:
            return []
        more = len(names) - NAMED
        text = ", ".join(names[:NAMED]) + (f" and {more} more" if more > 0 else "")
        what = "Songs with a variable bitrate, so the lights may not match the music"
        return [f"{what}: {text}"]

    @callback
    def async_leave(self, entry: FppConfigEntry, name: str) -> None:
        """Do not tell about a file again until there is another one."""
        known = self._known.get(entry.entry_id, {})
        if name in known.get("files", {}):
            known.setdefault("fine", {})[name] = known["files"][name][0]
            self._changed()

    def describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return what helps to find a mistake, without names."""
        known = self._known.get(entry.entry_id, {})
        kinds = [item[2] for item in known.get("files", {}).values()]
        return {
            "songs": len(known.get("songs", [])),
            "variable": kinds.count(True),
            "constant": kinds.count(False),
            "not_known": kinds.count(None),
            "left_alone": len(known.get("fine", {})),
        }

    # Looking

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Look now and then, until the returned function is called."""

        @callback
        def look(_: datetime) -> None:
            last = self._looked.get(entry.entry_id)
            if last and dt_util.utcnow() - last < USUAL:
                return
            if self._is_free(entry) and entry.entry_id not in self._looking:
                entry.async_create_background_task(
                    self._hass, self.async_look(entry), f"fpp bitrates {entry.title}"
                )

        stops = [
            async_call_later(self._hass, FIRST_LOOK, look),
            async_track_time_interval(self._hass, look, TICK, cancel_on_shutdown=True),
        ]

        @callback
        def stop() -> None:
            self._looked.pop(entry.entry_id, None)
            for each in stops:
                each()

        return stop

    @staticmethod
    def _is_free(entry: FppConfigEntry) -> bool:
        """Return whether the controller has time for this."""
        status = entry.runtime_data.status
        data = status.data
        now = dt_util.utcnow()
        return (
            status.answers
            and data.running
            and data.state not in ACTIVE_STATES
            and not data.testing
            and not (data.next_start and now <= data.next_start <= now + BEFORE_SHOW)
        )

    async def async_look(self, entry: FppConfigEntry) -> None:
        """Read what is new, one file after the other."""
        key = entry.entry_id
        self._looking.add(key)
        try:
            if await self._async_look(entry):
                self._looked[key] = dt_util.utcnow()
        except FppError as err:
            LOGGER.debug("Could not look at the songs of %s: %s", entry.title, err)
        finally:
            self._looking.discard(key)

    async def _async_look(self, entry: FppConfigEntry) -> bool:
        """Return whether nothing is left to do."""
        data = entry.runtime_data
        client, system = data.client, data.system.data
        names = {show.name for show in system.shows}
        if (falcon := data.plugins.data.remote_falcon) and falcon.playlist:
            names.add(falcon.playlist)
        songs: set[str] = set()
        for name in sorted(names & set(system.playlists)):
            songs |= await client.get_playlist_songs(name)
        songs = {name for name in songs if name.lower().endswith(".mp3")}
        if not songs:
            # Without a schedule, what was known before stays.
            return True
        there = await client.get_song_files()
        known = self._known.setdefault(entry.entry_id, {})
        files = known.setdefault("files", {})
        known["songs"] = sorted(songs, key=str.casefold)
        for name in [name for name in files if name not in there]:
            del files[name]
        known["fine"] = {
            name: size for name, size in known.get("fine", {}).items() if name in files
        }
        for name in known["songs"]:
            if name not in there or files.get(name, [])[:2] == list(there[name]):
                continue
            if not self._is_free(entry) or entry.entry_id not in self._known:
                self._changed()
                return False
            try:
                variable = await async_read(client, name)
            except FppResponseError as err:
                LOGGER.debug("Could not read %s: %s", name, err)
                variable = None
            files[name] = [*there[name], variable]
            await asyncio.sleep(PAUSE)
        self._changed()
        return True

    # Keeping

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Call this after changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _changed(self) -> None:
        self._store.async_delay_save(lambda: self._known, SAVE_DELAY)
        for update in list(self._listeners):
            update()

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed."""
        if self._known.pop(entry.entry_id, None):
            self._store.async_delay_save(lambda: self._known, SAVE_DELAY)


DATA_BITRATES: HassKey[Bitrates] = HassKey(f"{DOMAIN}_bitrates")
