"""Events: visitors who choose songs."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .alerts import async_send_request
from .const import PLUGIN_REMOTE_FALCON
from .coordinator import FppConfigEntry
from .entity import FppEntity, async_add_as_found
from .journal import DATA_JOURNALS
from .logs import REMOTE_FALCON
from .plugins import FppPluginCoordinator, QueuedSong, name_request, name_song

PARALLEL_UPDATES = 0

REQUESTED = "requested"
QUEUED = "queued"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the event, once Remote Falcon is found."""
    plugins = entry.runtime_data.plugins
    async_add_as_found(
        entry,
        plugins,
        async_add_entities,
        lambda: plugins.data.installed & {PLUGIN_REMOTE_FALCON},
        lambda _: [FppSongRequest(entry)],
    )


class FppSongRequest(FppEntity[FppPluginCoordinator], EventEntity):
    """Fires when a visitor asks for a song, and when it is about to play.

    The first needs an API token of Remote Falcon.
    """

    _attr_event_types = [REQUESTED, QUEUED]
    _attr_translation_key = "song_request"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.plugins, "song_request")
        self._entry = entry
        self._show = entry.runtime_data.show
        self._queued = self._last_queued
        self._waiting = self._requests

    @property
    def available(self) -> bool:
        """Return True while either side can tell about requests.

        Remote Falcon does so over the internet, also while the player is away.
        """
        return super().available or (
            self._show is not None and self._show.last_update_success
        )

    @property
    def _last_queued(self) -> QueuedSong | None:
        report = self.coordinator.data.remote_falcon
        return report.queued if report else None

    @property
    def _requests(self) -> frozenset[str]:
        if self._show is None or self._show.data is None:
            return frozenset()
        return frozenset(song.sequence for song in self._show.data.requests)

    async def async_added_to_hass(self) -> None:
        """Also follow the requests."""
        await super().async_added_to_hass()
        if self._show:
            self.async_on_remove(self._show.async_add_listener(self._handle_requests))

    @callback
    def _handle_coordinator_update(self) -> None:
        song = self._last_queued
        if song and (self._queued is None or song.at > self._queued.at):
            name = name_song(self._entry, song.sequence)
            chosen = {
                "title": name.title,
                "artist": name.artist,
                "sequence": song.sequence,
                "voted": song.voted,
            }
            self._trigger_event(QUEUED, chosen)
            # A request was already told about when it was made.
            if self._show is None or song.voted:
                async_send_request(self.hass, self._entry, chosen, playing=True)
        self._queued = song or self._queued
        super()._handle_coordinator_update()

    @callback
    def _handle_requests(self) -> None:
        if self._show is None or not self._show.last_update_success:
            return
        before, self._waiting = self._waiting, self._requests
        for song in self._show.data.requests:
            if song.sequence not in before and not song.by_owner:
                name = name_request(self._entry, song)
                chosen = {
                    "title": name.title,
                    "artist": name.artist,
                    "sequence": song.sequence,
                    "voted": False,
                }
                self._trigger_event(REQUESTED, chosen)
                async_send_request(self.hass, self._entry, chosen, playing=False)
                by = f" by {name.artist}" if name.artist else ""
                self.hass.data[DATA_JOURNALS].async_add(
                    self._entry,
                    REMOTE_FALCON,
                    False,
                    f"A visitor asks for {name.title}{by}",
                    always=True,
                )
                self.async_write_ha_state()
