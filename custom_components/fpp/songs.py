"""What the files on the controller say: song titles, and sequence lengths."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime
from pathlib import PurePosixPath

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later

from .api import FppClient, FppError, FppItem, FppResponseError, FppTags
from .const import LOGGER

# FPP starts a program for each file it reads, on a small computer that may be
# playing a show. So never more than one, and with some rest in between.
PAUSE = 1
# When the controller did not answer
RETRY = 30


class FppFiles[ValueT]:
    """Asks something about files when it is needed, and remembers it."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        lock: asyncio.Lock,
        read: Callable[[str], Awaitable[ValueT]],
        unknown: ValueT,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        """Initialize. Those that share a lock take turns."""
        self._hass = hass
        self._entry = entry
        self._lock = lock
        self._read = read
        self._unknown = unknown
        self._on_change = on_change
        self._found: dict[str, ValueT] = {}
        self._wanted: list[str] = []
        self._task: asyncio.Task[None] | None = None
        self._cancel_retry: CALLBACK_TYPE | None = None
        entry.async_on_unload(self._async_cancel_retry)

    @callback
    def async_request(self, soon: Iterable[str], later: Iterable[str] = ()) -> None:
        """Look at files: those on screen now, and those that can wait."""
        self._wanted = [
            name
            for name in dict.fromkeys([*soon, *later, *self._wanted])
            if name not in self._found
        ]
        if self._wanted and (self._task is None or self._task.done()):
            self._task = self._entry.async_create_background_task(
                self._hass, self._async_run(), f"fpp files {self._entry.title}"
            )

    @callback
    def _try_later(self) -> None:
        self._async_cancel_retry()

        @callback
        def try_again(_: datetime) -> None:
            self._cancel_retry = None
            self.async_request([])

        self._cancel_retry = async_call_later(self._hass, RETRY, try_again)

    @callback
    def _async_cancel_retry(self) -> None:
        if self._cancel_retry:
            self._cancel_retry()
            self._cancel_retry = None

    async def _async_run(self) -> None:
        while self._wanted:
            async with self._lock:
                if not self._wanted:
                    return
                name = self._wanted.pop(0)
                try:
                    self._found[name] = await self._read(name)
                except FppResponseError as err:
                    LOGGER.debug("Could not read %s: %s", name, err)
                    self._found[name] = self._unknown
                except FppError as err:
                    LOGGER.debug("Could not read files: %s", err)
                    self._wanted.insert(0, name)
                    self._try_later()
                    return
                if self._on_change:
                    self._on_change()
                if self._wanted:
                    await asyncio.sleep(PAUSE)

    def get(self, name: str | None) -> ValueT:
        """Return what is known about a file."""
        return self._found.get(name or "", self._unknown)

    def is_known(self, name: str | None) -> bool:
        """Return whether there is nothing left to look up."""
        return not name or name in self._found


class FppSongs(FppFiles[FppTags]):
    """The tags of media files."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: FppClient,
        lock: asyncio.Lock,
        on_change: Callable[[], None],
    ) -> None:
        """Initialize."""
        super().__init__(hass, entry, lock, client.get_tags, FppTags(), on_change)

    def title(self, item: FppItem) -> str:
        """Return what to call an item of a playlist."""
        if item.song:
            return self.get(item.song).title or PurePosixPath(item.song).stem
        return PurePosixPath(item.sequence).stem if item.sequence else item.label
