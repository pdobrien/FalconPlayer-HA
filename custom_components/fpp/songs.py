"""Song titles from the tags of the media files on the controller."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from pathlib import PurePosixPath

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .api import FppClient, FppError, FppItem, FppResponseError, FppTags
from .const import LOGGER

# FPP starts a program for each file it reads, on a small computer that may be
# playing a show. So never more than one, and with some rest in between.
PAUSE = 2


class FppSongs:
    """Looks up tags when they are needed, and remembers them."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: FppClient,
        on_change: Callable[[], None],
    ) -> None:
        """Initialize."""
        self._hass = hass
        self._entry = entry
        self._client = client
        self._on_change = on_change
        self._tags: dict[str, FppTags] = {}
        self._wanted: list[str] = []
        self._task: asyncio.Task[None] | None = None

    @callback
    def async_request(self, soon: Iterable[str], later: Iterable[str] = ()) -> None:
        """Look up songs: those on screen now, and those that can wait."""
        self._wanted = [
            song
            for song in dict.fromkeys([*soon, *later, *self._wanted])
            if song not in self._tags
        ]
        if self._wanted and (self._task is None or self._task.done()):
            self._task = self._entry.async_create_background_task(
                self._hass, self._async_run(), f"fpp songs {self._entry.title}"
            )

    async def _async_run(self) -> None:
        while self._wanted:
            song = self._wanted.pop(0)
            try:
                self._tags[song] = await self._client.get_tags(song)
            except FppResponseError as err:
                LOGGER.debug("No tags for %s: %s", song, err)
                self._tags[song] = FppTags()
            except FppError as err:
                # The next status update asks again.
                LOGGER.debug("Could not read tags: %s", err)
                self._wanted.clear()
                return
            self._on_change()
            if self._wanted:
                await asyncio.sleep(PAUSE)

    def get(self, song: str | None) -> FppTags:
        """Return what is known about a song."""
        return self._tags.get(song or "") or FppTags()

    def is_known(self, song: str | None) -> bool:
        """Return whether there is nothing left to look up."""
        return not song or song in self._tags

    def title(self, item: FppItem) -> str:
        """Return what to call an item of a playlist."""
        if item.song:
            return self.get(item.song).title or PurePosixPath(item.song).stem
        return PurePosixPath(item.sequence).stem if item.sequence else item.label
