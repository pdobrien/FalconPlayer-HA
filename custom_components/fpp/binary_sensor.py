"""Binary sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import PurePosixPath
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .api import FppStatus
from .const import (
    ACTIVE_STATES,
    DOMAIN,
    PLUGIN_PULSEMESH,
    PLUGIN_REMOTE_FALCON,
    PLUGIN_TAILSCALE,
    STATE_PLAYING,
)
from .coordinator import (
    FppConfigEntry,
    FppHardwareCoordinator,
    FppStatusCoordinator,
    FppSystemCoordinator,
)
from .entity import FppEntity, async_add_as_found, async_remove_entities, is_remote
from .pixels import DATA_PIXELS, PixelCounts
from .plugins import FppPluginCoordinator

PARALLEL_UPDATES = 0

STEP_CHECK_INTERVAL = timedelta(seconds=10)
# How long a remote has to differ from its player
MIN_OUT_OF_STEP = timedelta(seconds=30)
# With longer update intervals, both may have moved on to another song.
MAX_STEP_INTERVAL = timedelta(seconds=30)


@dataclass(frozen=True, kw_only=True)
class FppBinarySensorDescription(BinarySensorEntityDescription):
    """Describes a binary sensor fed by the player status."""

    is_on_fn: Callable[[FppStatus], bool | None]
    attributes_fn: Callable[[FppStatus], dict[str, Any]] | None = None
    # Means nothing on a remote, which has no playlists or schedule.
    player_only: bool = False


BINARY_SENSORS = (
    FppBinarySensorDescription(
        key="playing",
        translation_key="playing",
        is_on_fn=lambda status: status.state in ACTIVE_STATES,
    ),
    FppBinarySensorDescription(
        key="fppd",
        translation_key="fppd",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda status: status.running,
    ),
    FppBinarySensorDescription(
        key="warnings",
        translation_key="warnings",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda status: bool(status.warnings) if status.running else None,
        attributes_fn=lambda status: {
            "warnings": list(status.warnings),
            "ignored": list(status.ignored_warnings),
        },
    ),
    FppBinarySensorDescription(
        key="power",
        translation_key="power",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda status: status.power_bad,
    ),
    FppBinarySensorDescription(
        key="scheduler",
        translation_key="scheduler",
        player_only=True,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda status: status.scheduler_enabled,
    ),
    FppBinarySensorDescription(
        key="mqtt",
        translation_key="mqtt",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        # Unknown, not disconnected, while FPP is not set up to use MQTT
        is_on_fn=lambda status: (
            status.mqtt_connected if status.mqtt_configured else None
        ),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    remote = is_remote(entry)
    if remote:
        async_remove_entities(
            hass,
            entry,
            Platform.BINARY_SENSOR,
            [
                description.key
                for description in BINARY_SENSORS
                if description.player_only
            ],
        )
    async_add_entities(
        [
            FppBinarySensor(entry, description)
            for description in BINARY_SENSORS
            if not (remote and description.player_only)
        ]
    )
    if remote:
        async_add_entities([FppOutOfStep(entry)])
    else:
        async_remove_entities(hass, entry, Platform.BINARY_SENSOR, ["out_of_step"])
    async_add_entities([FppRestartNeeded(entry), FppUpdateAvailable(entry)])

    plugins = entry.runtime_data.plugins
    async_add_as_found(
        entry,
        plugins,
        async_add_entities,
        lambda: plugins.data.installed & PLUGIN_SENSORS.keys(),
        lambda name: [PLUGIN_SENSORS[name](entry)],
    )

    hardware = entry.runtime_data.hardware
    async_add_as_found(
        entry,
        hardware,
        async_add_entities,
        lambda: (
            ["fuses"]
            if any(p.fuse_ok is not None for p in hardware.data.ports.values())
            else []
        ),
        lambda _: [FppPortFuses(entry)],
    )
    pixels = hass.data[DATA_PIXELS]
    async_add_as_found(
        entry,
        hardware,
        async_add_entities,
        lambda: ["pixels"] if pixels.async_countable(entry) else [],
        lambda _: [FppPixels(entry, pixels)],
    )


class FppBinarySensor(FppEntity[FppStatusCoordinator], BinarySensorEntity):
    """A binary sensor fed by the player status."""

    entity_description: FppBinarySensorDescription

    def __init__(
        self, entry: FppConfigEntry, description: FppBinarySensorDescription
    ) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.status, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.entity_description.is_on_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the attributes."""
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.coordinator.data)


class FppRestartNeeded(FppEntity[FppSystemCoordinator], BinarySensorEntity):
    """On when FPP wants a restart to apply changed settings."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "restart_needed"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, "restart_needed")

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        info = self.coordinator.data.info
        if info.restart_needed is None and info.reboot_needed is None:
            return None
        return bool(info.restart_needed or info.reboot_needed)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return which kind of restart."""
        info = self.coordinator.data.info
        return {"fppd_restart": info.restart_needed, "reboot": info.reboot_needed}


class FppUpdateAvailable(FppEntity[FppSystemCoordinator], BinarySensorEntity):
    """On when FPP can be updated on its own page."""

    _attr_device_class = BinarySensorDeviceClass.UPDATE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "update_available"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, "update_available")

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.coordinator.data.info.update_available


class FppPortFuses(FppEntity[FppHardwareCoordinator], BinarySensorEntity):
    """On when the electronic fuse of any port has tripped."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "port_fuses"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.hardware, "port_fuses")

    @property
    def _tripped(self) -> list[str]:
        ports = self.coordinator.data.ports.values()
        return [port.name for port in ports if port.fuse_ok is False]

    @property
    def is_on(self) -> bool:
        """Return the state."""
        return bool(self._tripped)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return which ports."""
        return {"tripped_ports": self._tripped}


class FppPixels(FppEntity[FppHardwareCoordinator], BinarySensorEntity):
    """On when the last count found ports where pixels do not respond."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "pixels"

    def __init__(self, entry: FppConfigEntry, counts: PixelCounts) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.hardware, "pixels")
        self._entry = entry
        self._counts = counts

    async def async_added_to_hass(self) -> None:
        """Follow the counts."""
        await super().async_added_to_hass()
        self.async_on_remove(self._counts.async_listen(self.async_write_ha_state))

    @property
    def is_on(self) -> bool | None:
        """Return whether there is a problem, if anyone ever looked."""
        if self._counts.async_counted(self._entry) is None:
            return None
        return bool(self._counts.async_problems(self._entry))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return which ports, and how old this is."""
        return {
            "problems": self._counts.async_problems(self._entry),
            "counted": self._counts.async_counted(self._entry),
        }


def _file(name: str | None) -> str | None:
    """Return a sequence without folder or extension. A pause is not one."""
    if not name or not name.endswith(".fseq"):
        return None
    return PurePosixPath(name).stem


class FppOutOfStep(FppEntity[FppStatusCoordinator], BinarySensorEntity):
    """On when a remote does not play what its player plays.

    Each controller is asked at its own time, so around the change of a song
    they seem to differ. Only a difference that lasts counts.
    """

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "out_of_step"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.status, "out_of_step")
        self._expected: str | None = None
        self._since: datetime | None = None
        self._update()

    async def async_added_to_hass(self) -> None:
        """Look regularly: a remote that does nothing has no news to tell."""
        await super().async_added_to_hass()

        @callback
        def check(_: datetime) -> None:
            self._update()
            self.async_write_ha_state()

        self.async_on_remove(
            async_track_time_interval(self.hass, check, STEP_CHECK_INTERVAL)
        )

    def _players(self) -> list[FppStatusCoordinator]:
        entries: list[FppConfigEntry] = (
            self.coordinator.hass.config_entries.async_loaded_entries(DOMAIN)
        )
        return [
            entry.runtime_data.status
            for entry in entries
            if not is_remote(entry) and entry.runtime_data.status.data.multisync
        ]

    @callback
    def _update(self) -> None:
        status = self.coordinator.data
        players = self._players()
        if any(
            item.last_update_success and not item.answers
            for item in (self.coordinator, *players)
        ):
            return  # It may have moved on in the meantime. Wait for its answer.
        intervals = [
            item.update_interval or timedelta.max
            for item in (self.coordinator, *players)
        ]
        if not players or not status.running or max(intervals) > MAX_STEP_INTERVAL:
            # Nothing to compare with, or not often enough
            self._attr_is_on = self._expected = self._since = None
            return
        playing = {
            name
            for player in players
            if player.last_update_success
            and player.data.state == STATE_PLAYING
            and (name := _file(player.data.sequence))
        }
        if not playing or _file(status.sequence) in playing or status.testing:
            self._attr_is_on = False
            self._expected = self._since = None
            return
        expected = min(playing)
        now = dt_util.utcnow()
        if expected != self._expected or self._since is None:
            self._expected, self._since = expected, now
        if now - self._since >= max(MIN_OUT_OF_STEP, 2 * max(intervals)):
            # From here on it stays, also when the player goes to other songs.
            self._attr_is_on = True
        elif self._attr_is_on is None:
            self._attr_is_on = False

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update()
        super()._handle_coordinator_update()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what it should play and what it plays."""
        if not self.is_on:
            return {"expected": None, "actual": None}
        return {
            "expected": self._expected,
            "actual": _file(self.coordinator.data.sequence),
        }


class FppRemoteFalcon(FppEntity[FppPluginCoordinator], BinarySensorEntity):
    """On while the Remote Falcon plugin works and reaches Remote Falcon."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "remote_falcon"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.plugins, "remote_falcon")
        self._show = entry.runtime_data.show

    async def async_added_to_hass(self) -> None:
        """Also follow what visitors see."""
        await super().async_added_to_hass()
        if self._show:
            self.async_on_remove(
                self._show.async_add_listener(self.async_write_ha_state)
            )

    @property
    def _problems(self) -> list[str]:
        report = self.coordinator.data.remote_falcon
        return [
            *(report.problems if report else ()),
            *(self._show.problems if self._show else ()),
        ]

    @property
    def is_on(self) -> bool | None:
        """Return the state. Unknown with a plugin that does not report."""
        if self._problems:
            return False
        return None if self.coordinator.data.remote_falcon is None else True

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what is wrong, and how it is set up."""
        report = self.coordinator.data.remote_falcon
        return {
            "problems": self._problems,
            "mode": report.mode if report else None,
            "playlist": report.playlist if report else None,
            "version": report.version if report else None,
        }


class FppPulseMesh(FppEntity[FppPluginCoordinator], BinarySensorEntity):
    """On while the PulseMesh Connector works and reaches PulseMesh."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "pulsemesh"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.plugins, "pulsemesh")

    @property
    def is_on(self) -> bool | None:
        """Return the state. Unknown when the answer makes no sense."""
        report = self.coordinator.data.pulsemesh
        return None if report is None else not report.problems

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what is wrong, and whether the song files are ready."""
        report = self.coordinator.data.pulsemesh
        return {
            "problems": list(report.problems) if report else [],
            "files": report.files if report else None,
            "songs": report.songs if report else None,
            "songs_not_ready": list(report.songs_not_ready) if report else [],
            "version": report.version if report else None,
        }


class FppTailscale(FppEntity[FppPluginCoordinator], BinarySensorEntity):
    """On while the controller is connected through Tailscale."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "tailscale"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.plugins, "tailscale")

    @property
    def is_on(self) -> bool | None:
        """Return the state. Unknown when the plugin does not report."""
        report = self.coordinator.data.tailscale
        return None if report is None else report.state == "connected"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what is wrong, and where to find the controller."""
        report = self.coordinator.data.tailscale
        return {
            "problems": list(report.problems) if report else [],
            "status": report.state if report else None,
            "ip": report.ip if report else None,
            "dns_name": report.dns_name if report else None,
        }


PLUGIN_SENSORS: dict[
    str, Callable[[FppConfigEntry], FppPulseMesh | FppRemoteFalcon | FppTailscale]
] = {
    PLUGIN_PULSEMESH: FppPulseMesh,
    PLUGIN_REMOTE_FALCON: FppRemoteFalcon,
    PLUGIN_TAILSCALE: FppTailscale,
}
