"""Data coordinators for the Falcon Player integration."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    FppAuthError,
    FppClient,
    FppCommandError,
    FppError,
    FppInfo,
    FppLights,
    FppModelState,
    FppNotRunningError,
    FppPort,
    FppQueue,
    FppShow,
    FppStatus,
)
from .const import (
    CONF_MODEL_LIGHTS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
    MODE_REMOTE,
    SYSTEM_SCAN_INTERVAL,
)

if TYPE_CHECKING:
    from .plugins import FppPluginCoordinator, RemoteFalconCoordinator
    from .push import FppPush
    from .songs import FppFiles, FppSongs
    from .testing import FppTester

# FPP announces a command just before it runs it, so wait a moment before
# reading the result, and fold a burst of MQTT messages into one request.
REFRESH_DELAY = 0.7

# Read the list of commands again after this many system updates.
COMMANDS_MAX_AGE = 15


@dataclass
class FppRuntimeData:
    """Everything a loaded config entry owns."""

    client: FppClient
    status: FppStatusCoordinator
    system: FppSystemCoordinator
    hardware: FppHardwareCoordinator
    push: FppPush
    tester: FppTester
    songs: FppSongs
    lengths: FppFiles[float | None]
    plugins: FppPluginCoordinator
    show: RemoteFalconCoordinator | None = None


type FppConfigEntry = ConfigEntry[FppRuntimeData]


@dataclass(frozen=True, slots=True)
class FppSystemData:
    """Slow-moving data: identity, utilization, and what can be played."""

    info: FppInfo
    playlists: tuple[str, ...] = ()
    sequences: tuple[str, ...] = ()
    presets: tuple[str, ...] = ()
    shows: tuple[FppShow, ...] = ()
    # Whether that is what FPP said, and not just nothing yet
    schedule_known: bool = False
    # Name -> FPP's description, with the arguments
    commands: dict[str, dict[str, Any]] = field(default_factory=dict)
    test_ports: tuple[FppLights, ...] = ()
    models: tuple[FppLights, ...] = ()


@dataclass(frozen=True, slots=True)
class FppHardwareData:
    """Things that only some controllers have."""

    ports: dict[str, FppPort] = field(default_factory=dict)
    brightness: int | None = None
    models: dict[str, FppModelState] = field(default_factory=dict)


class FppStatusCoordinator(DataUpdateCoordinator[FppStatus]):
    """Polls the player status. MQTT messages trigger extra refreshes."""

    config_entry: FppConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: FppConfigEntry, client: FppClient
    ) -> None:
        """Initialize."""
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{entry.title} status",
            update_interval=timedelta(seconds=interval),
            always_update=False,
            request_refresh_debouncer=Debouncer(
                hass, LOGGER, cooldown=REFRESH_DELAY, immediate=False
            ),
        )
        self.client = client
        self._queue: FppQueue | None = None
        self._queue_of: tuple[Any, ...] | None = None

    async def _async_update_data(self) -> FppStatus:
        try:
            status = await self.client.get_status()
            return replace(status, queue=await self._async_get_queue(status))
        except FppAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except FppError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    async def _async_get_queue(self, status: FppStatus) -> FppQueue | None:
        """Read the running playlist once for each item it plays.

        The order is only certain until the end of a loop: FPP may shuffle it.
        """
        if status.mode == MODE_REMOTE or not status.playlist_index:
            self._queue = self._queue_of = None
            return None
        item = (
            status.playlist,
            status.playlist_index,
            status.playlist_count,
            status.sequence,
            status.song,
        )
        if item != self._queue_of:
            self._queue = None
            try:
                self._queue = await self.client.get_queue(status)
            except FppAuthError:
                raise
            except FppError as err:
                LOGGER.debug("Could not read the running playlist: %s", err)
            # It may move on between the two requests. Then the next update
            # tries again.
            self._queue_of = item if self._queue else None
        return self._queue

    async def async_command(self, command: str, *args: Any) -> str:
        """Run an FPP command, then refresh."""
        try:
            result = await self.client.run_command(command, *args)
        except FppNotRunningError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_running"
            ) from err
        except FppCommandError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"command": command, "error": str(err)},
            ) from err
        except FppError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_not_sent",
                translation_placeholders={"command": command, "error": str(err)},
            ) from err
        await self.async_request_refresh()
        return result

    async def async_system_action(self, path: str) -> None:
        """Restart fppd, or reboot or shut down the controller."""
        try:
            await self.client.system_action(path)
        except FppError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"command": path, "error": str(err)},
            ) from err
        await self.async_request_refresh()


class FppSystemCoordinator(DataUpdateCoordinator[FppSystemData]):
    """Polls utilization, versions and the playable content."""

    config_entry: FppConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: FppConfigEntry, client: FppClient
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{entry.title} system",
            update_interval=SYSTEM_SCAN_INTERVAL,
            always_update=False,
        )
        self.client = client
        self._commands_age = 0

    async def _async_update_data(self) -> FppSystemData:
        old = self.data
        try:
            info = await self.client.get_system()
            playlists = await self.client.get_playlists()
            sequences = await self.client.get_sequences()
            test_ports = await self.client.get_test_ports()
        except FppAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except FppError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        # These are answered by fppd rather than the web server. Keep what is
        # known while it restarts.
        presets = old.presets if old else ()
        commands = old.commands if old else {}
        models = old.models if old else ()
        shows = old.shows if old else ()
        schedule_known = old.schedule_known if old else False
        try:
            presets = tuple(await self.client.get_presets())
            # A long list that only changes with FPP itself or its plugins
            self._commands_age += 1
            if (
                not commands
                or (old and old.info.version != info.version)
                or self._commands_age >= COMMANDS_MAX_AGE
            ):
                commands = {
                    item["name"]: item for item in await self.client.get_commands()
                }
                self._commands_age = 0
            models = tuple((await self.client.get_models())[0])
            if info.mode != MODE_REMOTE:
                shows = tuple(await self.client.get_shows())
                schedule_known = True
        except FppError as err:
            LOGGER.debug(
                "Could not read presets, commands, models or schedule: %s", err
            )

        if old and old.info.version != info.version:
            self._update_device_version(info.version)
        return FppSystemData(
            info=info,
            playlists=tuple(playlists),
            sequences=tuple(sequences),
            presets=presets,
            shows=shows,
            schedule_known=schedule_known,
            commands=commands,
            test_ports=tuple(test_ports),
            models=models,
        )

    def _update_device_version(self, version: str | None) -> None:
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(
            registry, self.config_entry.entry_id
        ):
            registry.async_update_device(device.id, sw_version=version)


class FppHardwareCoordinator(DataUpdateCoordinator[FppHardwareData]):
    """Polls port monitoring, the brightness plugin and model overlays."""

    config_entry: FppConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: FppConfigEntry, client: FppClient
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{entry.title} hardware",
            update_interval=SYSTEM_SCAN_INTERVAL,
            always_update=False,
            request_refresh_debouncer=Debouncer(
                hass, LOGGER, cooldown=REFRESH_DELAY, immediate=False
            ),
        )
        self.client = client
        self.data = FppHardwareData()
        self._fast = timedelta(
            seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        )
        self._model_lights = entry.options.get(CONF_MODEL_LIGHTS, False)

    async def _async_update_data(self) -> FppHardwareData:
        try:
            data = FppHardwareData(
                ports={port.name: port for port in await self.client.get_ports()},
                brightness=await self.client.get_brightness(),
                models=(await self.client.get_models())[1]
                if self._model_lights
                else {},
            )
        except FppAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except FppError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        # Look only now and then at a controller that has none of this.
        self.update_interval = (
            SYSTEM_SCAN_INTERVAL if data == FppHardwareData() else self._fast
        )
        return data
