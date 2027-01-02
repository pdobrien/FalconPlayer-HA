"""Data coordinators for the Falcon Player integration."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import re
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    FppAuthError,
    FppClient,
    FppCommandError,
    FppError,
    FppGroup,
    FppInfo,
    FppLights,
    FppModelState,
    FppNotRunningError,
    FppPort,
    FppQueue,
    FppScheduled,
    FppShow,
    FppStatus,
    FppWifi,
    FppWiring,
    warning_key,
)
from .const import (
    CMD_STOP,
    CONF_IGNORED_WARNINGS,
    CONF_MODEL_LIGHTS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
    MODE_REMOTE,
    OLDEST_FPP,
    SYSTEM_SCAN_INTERVAL,
    TEST_SCAN_INTERVAL,
)
from .guess import guess_of
from .moves import is_skipped, moved_start, without_repeating

if TYPE_CHECKING:
    from .boards import FppBoards
    from .plugins import FppPluginCoordinator, RemoteFalconCoordinator
    from .push import FppPush
    from .songs import FppFiles, FppSongs
    from .testing import FppTester

# FPP announces a command just before it runs it, so wait a moment before
# reading the result, and fold a burst of MQTT messages into one request.
REFRESH_DELAY = 0.7

# A controller only counts as gone after this long. Until then, ask more often.
PATIENCE = timedelta(seconds=30)
RETRY_INTERVAL = timedelta(seconds=10)
# To know it right away, ask this often in a row, with this many seconds between.
TRIES = 3
RETRY_DELAY = 5

# The first version that lists the groups of models from xLights
GROUPS_SINCE = (10, 6)
# Read the list of commands again after this many system updates.
COMMANDS_MAX_AGE = 15


@callback
def find_device(
    hass: HomeAssistant, entry: FppConfigEntry, name: str
) -> dr.DeviceEntry | None:
    """Return a device of a controller by what identifies it."""
    return next(
        (
            device
            for device in dr.async_entries_for_config_entry(
                dr.async_get(hass), entry.entry_id
            )
            if (DOMAIN, name) in device.identifiers
        ),
        None,
    )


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
    boards: FppBoards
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
    # What else the schedule does, except for what it does all the time
    commands_ahead: tuple[FppScheduled, ...] = ()
    # Whether that is what FPP said, and not just nothing yet
    schedule_known: bool = False
    # Name -> FPP's description, with the arguments
    commands: dict[str, dict[str, Any]] = field(default_factory=dict)
    test_ports: tuple[FppLights, ...] = ()
    wiring: FppWiring = field(default_factory=FppWiring)
    wifi: FppWifi | None = None
    models: tuple[FppLights, ...] = ()
    # Which channels leave this controller. Only read when that helps to find a device.
    sent_channels: tuple[tuple[int, int], ...] = ()
    # The groups of models from xLights, since FPP 10.6
    groups: tuple[FppGroup, ...] = ()


@dataclass(frozen=True, slots=True)
class FppHardwareData:
    """Things that only some controllers have."""

    ports: dict[str, FppPort] = field(default_factory=dict)
    # The numbers of the ports where the board can hear from receivers
    listening: frozenset[str] = frozenset()
    brightness: int | None = None
    models: dict[str, FppModelState] = field(default_factory=dict)

    @property
    def has_fuses(self) -> bool:
        """Return whether the board tells about its electronic fuses."""
        return any(port.fuse_ok is not None for port in self.ports.values())

    @property
    def tripped_ports(self) -> list[str]:
        """Return the ports without power because of their fuse."""
        return [port.name for port in self.ports.values() if port.fuse_ok is False]


def version_of(version: str | None) -> tuple[int, int]:
    """Return the first two numbers of a version of FPP."""
    found = re.match(r"v?(\d+)\.(\d+)", version or "")
    return (int(found[1]), int(found[2])) if found else (0, 0)


def has_restarted(before: float | None, now: float | None) -> bool:
    """Return whether FPP started again, by when it says that it did.

    That can take less time than between two questions. It tells whole seconds.
    """
    return before is not None and now is not None and now - before > 5


@contextmanager
def tell_errors(command: str) -> Iterator[None]:
    """Turn errors into messages for the person who wanted this."""
    try:
        yield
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


class FppCoordinator[DataT](DataUpdateCoordinator[DataT]):
    """Rides out short interruptions, which are normal on Wi-Fi.

    Until an interruption takes too long, what is known stays as it is.
    """

    config_entry: FppConfigEntry

    _missing_since: datetime | None = None
    _usual_interval: timedelta | None = None
    _patient = True

    @property
    def answers(self) -> bool:
        """Return whether the controller answered the last time."""
        return self.last_update_success and self._missing_since is None

    async def _async_read(self) -> DataT:
        """Ask the controller."""
        raise NotImplementedError

    async def _async_update_data(self) -> DataT:
        if self._usual_interval:
            self.update_interval, self._usual_interval = self._usual_interval, None
        try:
            data = await self._async_read()
        except FppAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except FppError as err:
            if self._can_wait():
                LOGGER.debug("No answer for %s yet: %s", self.name, err)
                return self.data
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._missing_since = None
        return data

    def _can_wait(self) -> bool:
        if self.data is None or not self.last_update_success or not self._patient:
            return False
        now = dt_util.utcnow()
        self._missing_since = self._missing_since or now
        if now - self._missing_since >= PATIENCE:
            return False
        if self.update_interval and self.update_interval > RETRY_INTERVAL:
            self._usual_interval = self.update_interval
            self.update_interval = RETRY_INTERVAL
        return True

    async def async_ask(self) -> None:
        """Refresh, and find out right away whether the controller is there."""
        for left in reversed(range(TRIES)):
            self._patient = left > 0
            try:
                await self.async_refresh()
            finally:
                self._patient = True
            if self.answers or not self.last_update_success:
                return
            await asyncio.sleep(RETRY_DELAY)


class FppStatusCoordinator(FppCoordinator[FppStatus]):
    """Polls the player status. MQTT messages trigger extra refreshes."""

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

    async def _async_read(self) -> FppStatus:
        status = self._leave_out(await self.client.get_status())
        if status.next_start and is_skipped(
            self.hass, self.config_entry.entry_id, status.next_start
        ):
            # Until FPP can be told, or knows it
            status = replace(status, next_playlist=None, next_start=None)
        if status.next_start:
            start = moved_start(
                self.hass, self.config_entry.entry_id, status.next_start
            )
            status = replace(status, next_start=start)
        return replace(status, queue=await self._async_get_queue(status))

    def _leave_out(self, status: FppStatus) -> FppStatus:
        """Set the warnings apart that someone chose not to see."""
        keys = {
            warning_key(warning)
            for warning in self.config_entry.options.get(CONF_IGNORED_WARNINGS, [])
        }
        every = status.warnings + status.ignored_warnings
        return replace(
            status,
            warnings=tuple(w for w in every if warning_key(w) not in keys),
            ignored_warnings=tuple(w for w in every if warning_key(w) in keys),
        )

    @callback
    def async_ignore(self, warning: str, ignore: bool) -> None:
        """Choose whether a warning counts, from now on."""
        options = dict(self.config_entry.options)
        key = warning_key(warning)
        ignored = [
            other
            for other in options.pop(CONF_IGNORED_WARNINGS, [])
            if warning_key(other) != key
        ]
        if ignore:
            ignored.append(warning)
        if ignored:
            options[CONF_IGNORED_WARNINGS] = ignored
        self.hass.config_entries.async_update_entry(self.config_entry, options=options)
        if self.answers:
            self.async_set_updated_data(self._leave_out(self.data))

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
        with tell_errors(command):
            if command == CMD_STOP:
                result = await self.client.stop_now()
            else:
                result = await self.client.run_command(command, *args)
        await self.async_request_refresh()
        return result

    async def async_set_dark(self, ranges: list[tuple[int, int]], dark: bool) -> None:
        """Keep channels dark, or let them go again."""
        with tell_errors("Overlay range"):
            await self.client.set_dark(ranges, dark)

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


class FppSystemCoordinator(FppCoordinator[FppSystemData]):
    """Polls utilization, versions and the playable content."""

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

    async def _async_read(self) -> FppSystemData:
        old = self.data
        info = await self.client.get_system()
        playlists = await self.client.get_playlists()
        sequences = await self.client.get_sequences()
        test_ports, wiring = await self.client.get_test_ports()
        wifi = await self.client.get_wifi(old.wifi if old else None)

        # These are answered by fppd rather than the web server. Keep what is
        # known while it restarts.
        presets = old.presets if old else ()
        commands = old.commands if old else {}
        models = old.models if old else ()
        sent_channels = old.sent_channels if old else ()
        groups = old.groups if old else ()
        shows = old.shows if old else ()
        commands_ahead = old.commands_ahead if old else ()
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
            if models and version_of(info.version) >= GROUPS_SINCE:
                groups = tuple(await self.client.get_model_groups())
            # It hardly ever changes, so now and then is enough.
            if any(guess_of(model) for model in models) and (
                not old or models != old.models or self._commands_age == 0
            ):
                sent_channels = tuple(await self.client.get_sent_channels())
            if info.mode != MODE_REMOTE:
                found, scheduled = await self.client.get_shows()
                shows = tuple(found)
                commands_ahead = tuple(without_repeating(scheduled))
                schedule_known = True
        except FppError as err:
            LOGGER.debug(
                "Could not read presets, commands, models or schedule: %s", err
            )

        if old is None or old.info.version != info.version:
            self._tell_about_old_version(info.version)
        if old and old.info.version != info.version:
            self._update_device_version(info.version)
        return FppSystemData(
            info=info,
            playlists=tuple(playlists),
            sequences=tuple(sequences),
            presets=presets,
            shows=shows,
            commands_ahead=commands_ahead,
            schedule_known=schedule_known,
            commands=commands,
            test_ports=tuple(test_ports),
            wiring=wiring,
            wifi=wifi,
            models=models,
            sent_channels=sent_channels,
            groups=groups,
        )

    def _tell_about_old_version(self, version: str | None) -> None:
        issue = f"old_fpp_{self.config_entry.entry_id}"
        numbers = re.match(r"v?(\d+)\.(\d+)", version or "")
        if numbers and (int(numbers[1]), int(numbers[2])) < OLDEST_FPP:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="old_fpp",
                translation_placeholders={
                    "name": self.config_entry.title,
                    "version": version or "",
                    "oldest": ".".join(map(str, OLDEST_FPP)),
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue)

    def _update_device_version(self, version: str | None) -> None:
        base = self.config_entry.unique_id or self.config_entry.entry_id
        if device := find_device(self.hass, self.config_entry, base):
            dr.async_get(self.hass).async_update_device(device.id, sw_version=version)


class FppHardwareCoordinator(FppCoordinator[FppHardwareData]):
    """Polls port monitoring, the brightness plugin and model overlays."""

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
        self.testing = False

    @callback
    def async_set_testing(self, testing: bool) -> None:
        """Look more often during a light test."""
        if testing is not self.testing:
            self.testing = testing
            if self.data.ports:
                self.config_entry.async_create_task(
                    self.hass, self.async_request_refresh()
                )

    async def _async_read(self) -> FppHardwareData:
        ports, listening = await self.client.get_ports()
        data = FppHardwareData(
            ports={port.name: port for port in ports},
            listening=listening,
            brightness=await self.client.get_brightness(),
            models=(await self.client.get_models())[1] if self._model_lights else {},
        )
        if data == FppHardwareData():
            # Look only now and then at a controller that has none of this.
            self.update_interval = SYSTEM_SCAN_INTERVAL
        elif self.testing and data.ports:
            # Someone wants to see what a prop draws.
            self.update_interval = min(self._fast, TEST_SCAN_INTERVAL)
        else:
            self.update_interval = self._fast
        return data
