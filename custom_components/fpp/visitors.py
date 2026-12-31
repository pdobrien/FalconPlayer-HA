"""Messages about what visitors choose in Remote Falcon.

With an API token, Home Assistant hears about a request when a visitor makes it.
Without one, and with votes, only when the plugin hands the song to FPP, a few seconds
before it plays.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import PurePosixPath

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .alerts import async_send_song, wants_falcon
from .const import CONF_ALERT_REQUEST_PLAYS, CONF_ALERT_REQUESTS, STATE_PLAYING
from .coordinator import FppConfigEntry
from .plugins import QueuedSong, SongName, name_request, name_song
from .psa import psas_of

# A song that does not play by then was taken out again.
SOON = timedelta(minutes=10)


def _key(name: str) -> str:
    return PurePosixPath(name).name.removesuffix(".fseq").casefold()


def _text(name: SongName) -> str:
    return f"{name.title} by {name.artist}" if name.artist else name.title


class Visitors:
    """Follows the songs that visitors choose, from asking to playing."""

    def __init__(self, hass: HomeAssistant, entry: FppConfigEntry) -> None:
        """Take what is there already as known."""
        self._hass = hass
        self._entry = entry
        data = entry.runtime_data
        self._status, self._plugins, self._show = data.status, data.plugins, data.show
        self._queued = self._last_queued
        self._waiting: set[str] = set()
        # Who wanted the songs that wait: visitors, or the owner and Remote Falcon
        self._asked: set[str] = set()
        self._added: set[str] = set()
        # What FPP plays in a moment
        self._soon: dict[str, tuple[QueuedSong, datetime]] = {}
        self._look_at_requests(tell=False)

    @callback
    def async_follow(self) -> CALLBACK_TYPE:
        """Follow them for as long as the player is loaded."""
        removers = [
            self._plugins.async_add_listener(self._look_at_queue),
            self._status.async_add_listener(self._look_at_player),
        ]
        if self._show:
            removers.append(self._show.async_add_listener(self._look_at_requests))

        @callback
        def stop() -> None:
            for remove in removers:
                remove()

        return stop

    @property
    def _last_queued(self) -> QueuedSong | None:
        report = self._plugins.data.remote_falcon
        return report.queued if report else None

    @callback
    def _look_at_requests(self, tell: bool = True) -> None:
        if not self._show or not self._show.data or not self._show.last_update_success:
            return
        before = self._waiting
        self._waiting = set()
        for song in self._show.data.requests:
            key = _key(song.sequence)
            self._waiting.add(key)
            (self._added if song.by_owner else self._asked).add(key)
            if tell and not song.by_owner and key not in before:
                name = name_request(self._entry, song)
                self._send(CONF_ALERT_REQUESTS, "Song request", _text(name))

    @callback
    def _look_at_queue(self) -> None:
        song, before = self._last_queued, self._queued
        self._queued = song or before
        if not song or (before and song.at <= before.at):
            return
        key = _key(song.sequence)
        by_visitor = key in self._asked or key not in self._added
        self._asked.discard(key)
        self._added.discard(key)
        if not by_visitor or key in map(_key, psas_of(self._entry)):
            return
        self._soon[key] = song, dt_util.utcnow()
        # With a token, someone heard about it when a visitor asked. And one message
        # about a song that plays in a few seconds is enough.
        if (self._show is None or song.voted) and not wants_falcon(
            self._entry, CONF_ALERT_REQUEST_PLAYS
        ):
            text = _text(name_song(self._entry, song.sequence))
            title = "Voted for by visitors" if song.voted else "Song request"
            self._send(CONF_ALERT_REQUESTS, title, f"{text} is about to play")
        self._look_at_player()

    @callback
    def _look_at_player(self) -> None:
        now = dt_util.utcnow()
        self._soon = {k: v for k, v in self._soon.items() if now - v[1] < SOON}
        status = self._status.data
        if status.state != STATE_PLAYING or not self._status.answers:
            return
        if not (found := self._soon.pop(_key(status.sequence or ""), None)):
            return
        song, _ = found
        self._send(
            CONF_ALERT_REQUEST_PLAYS,
            "Playing the winner of the vote" if song.voted else "Playing a request",
            _text(name_song(self._entry, song.sequence)),
        )

    def _send(self, alert: str, title: str, text: str) -> None:
        async_send_song(self._hass, self._entry, alert, title, text)
