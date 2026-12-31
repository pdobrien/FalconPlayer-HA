"""The player itself."""

from __future__ import annotations

from datetime import datetime, time as dt_time, timedelta
import json
from typing import Any

from homeassistant.components.media_player import (
    BrowseError,
    BrowseMedia,
    MediaClass,
    MediaPlayerDeviceClass,
    MediaPlayerEnqueue,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    RepeatMode,
)
from homeassistant.core import HomeAssistant, ServiceResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import FppError, default_argument
from .const import (
    ACTIVE_STATES,
    CMD_INSERT_NEXT,
    CMD_INSERT_NOW,
    CMD_NEXT,
    CMD_PAUSE,
    CMD_PREV,
    CMD_REPEAT,
    CMD_RESUME,
    CMD_START,
    CMD_START_AT,
    CMD_STOP,
    CMD_STOP_GRACEFULLY,
    CMD_VOLUME,
    DOMAIN,
    STATE_NOT_RUNNING,
    STATE_PAUSED,
)
from .coordinator import FppConfigEntry, FppStatusCoordinator
from .effects import DATA_EFFECTS
from .entity import FppEntity, is_remote
from .levels import DATA_VOLUMES
from .plugins import SongName, name_song
from .psa import DATA_ANNOUNCERS, async_find_playable, playing_psa, psas_of
from .skip import DATA_SKIPS
from .testing import DEFAULT_PATTERN, DEFAULT_SPEED
from .times import DATA_TIMES
from .voice import DATA_VOICES

PARALLEL_UPDATES = 0

BROWSE_PLAYLISTS = "playlists"
BROWSE_SEQUENCES = "sequences"

# FPP reports whole seconds, so ignore differences smaller than this.
POSITION_TOLERANCE = timedelta(seconds=3)

VOLUME = MediaPlayerEntityFeature.VOLUME_SET | MediaPlayerEntityFeature.VOLUME_STEP
CONTROLS = (
    MediaPlayerEntityFeature.BROWSE_MEDIA
    | MediaPlayerEntityFeature.MEDIA_ENQUEUE
    | MediaPlayerEntityFeature.NEXT_TRACK
    | MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PLAY_MEDIA
    | MediaPlayerEntityFeature.PREVIOUS_TRACK
    | MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.STOP
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the media player."""
    async_add_entities([FppMediaPlayer(entry)])


class FppMediaPlayer(FppEntity[FppStatusCoordinator], MediaPlayerEntity):
    """Plays playlists and sequences on one controller."""

    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_media_content_type = MediaType.PLAYLIST
    _attr_name = None
    _attr_translation_key = "player"
    _attr_volume_step = 0.05

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.status, "player")
        self._data = entry.runtime_data
        self._last_playlist: str | None = None
        self._update_attrs()

    async def async_added_to_hass(self) -> None:
        """Also follow the list of playlists."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._data.system.async_add_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_attrs()
        super()._handle_coordinator_update()

    @callback
    def _update_attrs(self) -> None:
        status = self.coordinator.data
        system = self._data.system.data

        if status.state == STATE_NOT_RUNNING:
            self._attr_state = MediaPlayerState.OFF
        elif status.state == STATE_PAUSED:
            self._attr_state = MediaPlayerState.PAUSED
        elif status.state in ACTIVE_STATES:
            self._attr_state = MediaPlayerState.PLAYING
        else:
            self._attr_state = MediaPlayerState.IDLE

        # A remote follows its player; only the volume is its own.
        features = VOLUME
        if not is_remote(self.coordinator.config_entry):
            features |= CONTROLS
            if CMD_REPEAT in system.commands:
                features |= MediaPlayerEntityFeature.REPEAT_SET
        self._attr_supported_features = features

        self._attr_volume_level = None if status.volume is None else status.volume / 100
        self._attr_repeat = RepeatMode.ALL if status.repeat else RepeatMode.OFF
        self._attr_source_list = list(system.playlists)
        self._attr_source = self._attr_media_playlist = status.playlist
        if status.playlist:
            self._last_playlist = status.playlist

        self._attr_media_content_id = status.sequence or status.song
        self._attr_media_title = self._attr_media_artist = None
        self._attr_media_image_url = None
        self._attr_media_album_name = self._data.songs.get(status.song).album
        if status.song or status.sequence:
            name = name_song(
                self.coordinator.config_entry, status.sequence, status.song
            )
            if psa := playing_psa(self.coordinator.config_entry, status):
                name = SongName(psas_of(self.coordinator.config_entry)[psa])
            self._attr_media_title, self._attr_media_artist = name.title, name.artist
            if status.state in ACTIVE_STATES:
                self._attr_media_image_url = name.image
        self._update_position()

    @callback
    def _update_position(self) -> None:
        """Move the position only when playback did not simply continue."""
        status = self.coordinator.data
        if status.elapsed is None or status.remaining is None:
            self._attr_media_position = None
            self._attr_media_duration = None
            self._attr_media_position_updated_at = None
            return
        now = dt_util.utcnow()
        duration = status.elapsed + status.remaining
        old, since = self._attr_media_position, self._attr_media_position_updated_at
        if old is not None and since is not None:
            expected = timedelta(seconds=old)
            if self._playing_before:
                expected += now - since
            same_item = (
                self._item_before == self._item
                and abs((self._attr_media_duration or 0) - duration) <= 1
            )
            same_state = self._playing_before == self._is_playing
            drift = abs(expected - timedelta(seconds=status.elapsed))
            if same_item and same_state and drift < POSITION_TOLERANCE:
                return
        self._attr_media_position = status.elapsed
        self._attr_media_duration = duration
        self._attr_media_position_updated_at = now
        self._item_before = self._item
        self._playing_before = self._is_playing

    _item_before: tuple[Any, ...] | None = None
    _playing_before = False

    @property
    def _item(self) -> tuple[Any, ...]:
        status = self.coordinator.data
        return (status.playlist, status.playlist_index, status.sequence, status.song)

    @property
    def _is_playing(self) -> bool:
        return self._attr_state == MediaPlayerState.PLAYING

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return where in the playlist FPP is."""
        status = self.coordinator.data
        return {
            "sequence": status.sequence,
            "playlist_item": status.playlist_index,
            "playlist_items": status.playlist_count,
        }

    # Playback

    async def async_media_play(self) -> None:
        """Resume, or start what played last."""
        if self.state == MediaPlayerState.PLAYING:
            return
        if self.state == MediaPlayerState.PAUSED:
            await self.coordinator.async_command(CMD_RESUME)
            return
        if not self._last_playlist:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="nothing_to_play"
            )
        await self.async_start_playlist(self._last_playlist)

    async def async_media_pause(self) -> None:
        """Pause."""
        await self.coordinator.async_command(CMD_PAUSE)

    async def async_media_stop(self) -> None:
        """Stop now."""
        await self.coordinator.async_command(CMD_STOP)

    async def async_media_next_track(self) -> None:
        """Go to the next item."""
        await self.coordinator.async_command(CMD_NEXT)

    async def async_media_previous_track(self) -> None:
        """Go to the previous item."""
        await self.coordinator.async_command(CMD_PREV)

    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume."""
        entry = self.coordinator.config_entry
        volumes = self.hass.data[DATA_VOLUMES]
        if await volumes.async_set_one(entry, round(volume * 100)):
            return
        await self.coordinator.async_command(CMD_VOLUME, round(volume * 100))

    async def async_set_repeat(self, repeat: RepeatMode) -> None:
        """Turn repeating the playlist on or off."""
        await self.coordinator.async_command(CMD_REPEAT, repeat != RepeatMode.OFF)

    async def async_select_source(self, source: str) -> None:
        """Start a playlist."""
        await self.async_start_playlist(source)

    async def async_play_media(
        self,
        media_type: MediaType | str,
        media_id: str,
        enqueue: MediaPlayerEnqueue | None = None,
        announce: bool | None = None,
        **kwargs: Any,
    ) -> None:
        """Start a playlist or sequence, or insert it into the running one."""
        if enqueue in (MediaPlayerEnqueue.NEXT, MediaPlayerEnqueue.ADD):
            command = CMD_INSERT_NEXT
        elif enqueue is MediaPlayerEnqueue.PLAY:
            command = CMD_INSERT_NOW
        else:
            await self.async_start_playlist(media_id)
            return
        name = await async_find_playable(self._data, media_id)
        await self.coordinator.async_command(command, name)

    async def async_browse_media(
        self,
        media_content_type: MediaType | str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        """Browse the playlists and sequences."""
        system = self._data.system.data
        if not media_content_id:
            return BrowseMedia(
                title=str(self.coordinator.config_entry.title),
                media_class=MediaClass.DIRECTORY,
                media_content_type="library",
                media_content_id="",
                can_play=False,
                can_expand=True,
                children=[
                    self._folder(BROWSE_PLAYLISTS, "Playlists"),
                    self._folder(BROWSE_SEQUENCES, "Sequences"),
                ],
            )
        if media_content_id == BROWSE_PLAYLISTS:
            folder = self._folder(BROWSE_PLAYLISTS, "Playlists")
            names, media_class = system.playlists, MediaClass.PLAYLIST
        elif media_content_id == BROWSE_SEQUENCES:
            folder = self._folder(BROWSE_SEQUENCES, "Sequences")
            names, media_class = system.sequences, MediaClass.TRACK
        else:
            raise BrowseError(f"Unknown folder: {media_content_id}")
        folder.children_media_class = media_class
        folder.children = [
            BrowseMedia(
                title=name.removesuffix(".fseq"),
                media_class=media_class,
                media_content_type=MediaType.PLAYLIST,
                media_content_id=name,
                can_play=True,
                can_expand=False,
            )
            for name in names
        ]
        return folder

    @staticmethod
    def _folder(key: str, title: str) -> BrowseMedia:
        return BrowseMedia(
            title=title,
            media_class=MediaClass.DIRECTORY,
            media_content_type="library",
            media_content_id=key,
            can_play=False,
            can_expand=True,
        )

    # Actions of this integration, see services.py

    async def async_start_playlist(
        self,
        playlist: str,
        repeat: bool = False,
        start_item: int | None = None,
        if_not_running: bool = False,
        schedule_protected: bool = False,
    ) -> None:
        """Start a playlist or sequence."""
        if is_remote(self.coordinator.config_entry):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="remote_mode"
            )
        name = await async_find_playable(self._data, playlist)
        options = (repeat, if_not_running, schedule_protected)
        if start_item is None:
            await self.coordinator.async_command(CMD_START, name, *options)
        else:
            await self.coordinator.async_command(
                CMD_START_AT, name, start_item, *options
            )

    async def async_stop_playlist(self, when: str) -> None:
        """Stop now, after the current item, or after the current loop."""
        if when == "now":
            await self.coordinator.async_command(CMD_STOP)
        else:
            await self.coordinator.async_command(
                CMD_STOP_GRACEFULLY, when == "after_loop"
            )

    async def async_run_command(
        self, command: str, arguments: list[Any] | dict[str, Any] | None = None
    ) -> ServiceResponse:
        """Run any FPP command."""
        if isinstance(arguments, dict):
            arguments = self._order_arguments(command, arguments)
        text = await self.coordinator.async_command(command, *(arguments or []))
        try:
            result = json.loads(text)
        except ValueError:
            result = text.strip()
        return {"result": result}

    def _order_arguments(self, command: str, named: dict[str, Any]) -> list[Any]:
        """Put named arguments in FPP's order and fill in its defaults."""
        if (description := self._data.system.data.commands.get(command)) is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_command",
                translation_placeholders={"command": command},
            )
        left = {str(name).casefold(): value for name, value in named.items()}
        values: list[Any] = []
        for argument in description.get("args") or []:
            name = str(argument.get("name"))
            if name.casefold() in left:
                values.append(left.pop(name.casefold()))
            elif argument.get("optional") or argument.get("default") is not None:
                values.append(default_argument(argument))
            else:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="missing_argument",
                    translation_placeholders={"command": command, "argument": name},
                )
        if left:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_argument",
                translation_placeholders={
                    "command": command,
                    "argument": ", ".join(sorted(left)),
                },
            )
        return values

    async def async_test_lights(
        self,
        ports: list[str] | None = None,
        models: list[str] | None = None,
        pattern: str = DEFAULT_PATTERN,
        color: tuple[int, int, int] | None = None,
        brightness: int = 100,
        speed: int = DEFAULT_SPEED,
        duration: timedelta | None = None,
    ) -> None:
        """Test ports, models or everything."""
        await self._data.tester.async_start(
            ports or [],
            models or [],
            color or pattern,
            brightness,
            speed,
            duration.total_seconds() if duration else None,
        )

    async def async_play_psa(self, name: str, when: str) -> None:
        """Play an announcement after the current song, or right now."""
        announcers = self.hass.data[DATA_ANNOUNCERS]
        await announcers.get(self.coordinator.config_entry).async_play(name, when)

    async def async_play_announcement(self, name: str) -> None:
        """Play an announcement over the music."""
        voices = self.hass.data[DATA_VOICES]
        await voices.get(self.coordinator.config_entry).async_play(name)

    async def async_run_effect(
        self, name: str, duration: timedelta, amount: int | None = None
    ) -> None:
        """Run a device such as a snow machine for some time."""
        effects = self.hass.data[DATA_EFFECTS]
        entry, key = effects.async_find(self.coordinator.config_entry, name)
        await effects.async_run(entry, key, duration.total_seconds(), amount)

    async def async_stop_effect(self, name: str) -> None:
        """End that before its time."""
        effects = self.hass.data[DATA_EFFECTS]
        await effects.async_stop(
            *effects.async_find(self.coordinator.config_entry, name)
        )

    async def async_stop_announcement(self) -> None:
        """Stop the announcement that plays over the music."""
        voices = self.hass.data[DATA_VOICES]
        await voices.get(self.coordinator.config_entry).async_stop()

    async def async_extend_show(self, minutes: int) -> None:
        """Let the running show go on for longer, tonight only."""
        await self.hass.data[DATA_TIMES].async_extend(
            self.coordinator.config_entry, minutes
        )

    async def async_end_show_early(self, time: dt_time | None = None) -> None:
        """Let the running show end sooner, tonight only."""
        now = dt_util.now()
        at = datetime.combine(now, time, now.tzinfo) if time else now
        if now - at > timedelta(hours=12):
            at += timedelta(days=1)  # after midnight
        await self.hass.data[DATA_TIMES].async_end_early(
            self.coordinator.config_entry, at.timestamp()
        )

    async def async_skip_next_show(self, skip: bool, automations: list[str]) -> None:
        """Do without the next show, or with it after all."""
        skips = self.hass.data[DATA_SKIPS]
        entry = self.coordinator.config_entry
        if skip:
            await skips.async_skip(entry, automations)
        else:
            await skips.async_play_after_all(entry)

    async def async_stop_test(self) -> None:
        """Stop testing."""
        await self._data.tester.async_stop()

    async def async_get_commands(self) -> ServiceResponse:
        """List the commands this controller supports."""
        try:
            commands = await self._data.client.get_commands()
        except FppError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        return {
            "commands": [
                {
                    "name": item["name"],
                    "description": item.get("description") or None,
                    "arguments": [
                        {
                            "name": arg.get("name"),
                            "description": arg.get("description"),
                            "type": arg.get("type"),
                            "optional": bool(arg.get("optional")),
                        }
                        for arg in item.get("args") or []
                        if isinstance(arg, dict)
                    ],
                }
                for item in commands
            ]
        }
