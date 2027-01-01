"""Binary sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from pathlib import PurePosixPath
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import STATE_OFF, STATE_ON, EntityCategory, Platform
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util, slugify

from .api import FppStatus
from .boards import (
    Board,
    FppBoardEntity,
    Reading,
    async_follow_boards,
)
from .const import (
    ACTIVE_STATES,
    DOMAIN,
    PLUGIN_ANNOUNCEMENTS,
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
from .entity import (
    FppEntity,
    async_add_as_found,
    async_remove_entities,
    base_id,
    is_remote,
)
from .pixels import DATA_PIXELS, PixelCounts
from .plugins import AnnouncementAssistant, FppPluginCoordinator
from .power import ALWAYS, Receiver, async_receivers, outlet_of
from .versions import DATA_VERSIONS
from .wiring import DATA_WIRING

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


@dataclass(frozen=True, kw_only=True)
class FppBoardSensorDescription(BinarySensorEntityDescription):
    """Describes a binary sensor of a controller of another maker."""

    is_on_fn: Callable[[Reading], bool | None]
    attributes_fn: Callable[[Reading], dict[str, Any]] | None = None


BOARD_SENSORS = (
    FppBoardSensorDescription(
        key="connection",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda reading: reading.there,
    ),
    FppBoardSensorDescription(
        key="testing",
        translation_key="board_testing",
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda reading: reading.testing,
    ),
    FppBoardSensorDescription(
        key="hot",
        translation_key="board_hot",
        device_class=BinarySensorDeviceClass.HEAT,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda reading: reading.too_hot,
    ),
    FppBoardSensorDescription(
        key="blown",
        translation_key="board_blown",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda reading: bool(reading.blown) if reading.fused else None,
        attributes_fn=lambda reading: {"blown_ports": reading.blown},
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
        lambda: ["fuses"] if hardware.data.has_fuses else [],
        lambda _: [FppPortFuses(entry)],
    )
    _async_follow_receivers(hass, entry, async_add_entities)
    base = base_id(entry)

    def find(board: Board, reading: Reading) -> dict[str, Callable[[], Entity]]:
        found: dict[str, Callable[[], Entity]] = {
            description.key: partial(
                FppBoardBinarySensor, entry, base, board, description
            )
            for description in BOARD_SENSORS
            if description.is_on_fn(reading) is not None
        }
        for receiver in reading.receivers:
            found[f"receiver_{slugify(receiver)}"] = partial(
                FppBoardReceiver, entry, base, board, receiver
            )
        return found

    async_follow_boards(entry, async_add_entities, find)
    pixels = hass.data[DATA_PIXELS]
    async_add_as_found(
        entry,
        hardware,
        async_add_entities,
        lambda: ["pixels"] if pixels.async_countable(entry) else [],
        lambda _: [FppPixels(entry, pixels)],
    )


@callback
def _async_follow_receivers(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Have an entity for each receiver, as long as FPP has pixels on it."""
    prefix = f"{base_id(entry)}_receiver_"
    known: set[str] = set()

    @callback
    def update() -> None:
        found = {item.key: item for item in async_receivers(hass, entry)}
        if found.keys() == known:
            return
        registry = er.async_get(hass)
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if (
                entity.unique_id.startswith(prefix)
                and entity.unique_id.removeprefix(prefix) not in found
            ):
                registry.async_remove(entity.entity_id)
        async_add_entities(
            FppReceiver(entry, item) for key, item in found.items() if key not in known
        )
        known.clear()
        known.update(found)

    update()
    entry.async_on_unload(hass.data[DATA_WIRING].async_listen(update))


class FppReceiver(FppEntity[FppSystemCoordinator], BinarySensorEntity):
    """Whether a receiver has power, as far as its outlet tells.

    It stays there while the controller is off: the outlet is another one.
    """

    _attr_device_class = BinarySensorDeviceClass.POWER
    _attr_translation_key = "receiver"

    def __init__(self, entry: FppConfigEntry, receiver: Receiver) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, f"receiver_{receiver.key}")
        self._entry = entry
        self._receiver = receiver
        self._attr_translation_placeholders = {"ports": receiver.name}
        self._stop_outlet: CALLBACK_TYPE | None = None
        self._outlet: str | None = None

    @property
    def available(self) -> bool:
        """Return that this does not depend on the controller."""
        return True

    async def async_added_to_hass(self) -> None:
        """Follow the outlet, also when someone chooses another one."""
        await super().async_added_to_hass()

        @callback
        def changed(_: ConfigEntryChange, entry: ConfigEntry) -> None:
            if entry.entry_id == self._entry.entry_id:
                self._follow_outlet()
                self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, changed)
        )
        self.async_on_remove(self._unfollow_outlet)
        self._follow_outlet()

    @callback
    def _unfollow_outlet(self) -> None:
        if self._stop_outlet:
            self._stop_outlet()
            self._stop_outlet = None

    @callback
    def _follow_outlet(self) -> None:
        outlet = outlet_of(self._entry, self._receiver.key)
        if outlet == self._outlet:
            return
        self._unfollow_outlet()
        self._outlet = outlet

        @callback
        def changed(_: Event[EventStateChangedData]) -> None:
            self.async_write_ha_state()

        if outlet and outlet != ALWAYS:
            self._stop_outlet = async_track_state_change_event(
                self.hass, outlet, changed
            )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Take over new props and ports."""
        for receiver in async_receivers(self.hass, self._entry):
            if receiver.key == self._receiver.key and receiver != self._receiver:
                self._receiver = receiver
                self.async_write_ha_state()

    @property
    def is_on(self) -> bool | None:
        """Return the state of the outlet, if there is one that answers."""
        if self._outlet == ALWAYS:
            return True
        state = self.hass.states.get(self._outlet) if self._outlet else None
        return {STATE_ON: True, STATE_OFF: False}.get(state.state) if state else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what is on it."""
        return {
            "outlet": self._outlet,
            "ports": list(self._receiver.ports),
            "props": list(self._receiver.props),
            "protocol": self._receiver.kind,
        }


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
        self._entry = entry

    @property
    def is_on(self) -> bool | None:
        """Return the state. FPP itself only compares within the same version."""
        software = self.hass.data[DATA_VERSIONS].async_fpp(self._entry)
        if software.latest is None:
            return None
        return software.waiting

    async def async_added_to_hass(self) -> None:
        """Follow what is known about newer versions."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.hass.data[DATA_VERSIONS].async_listen(self.async_write_ha_state)
        )


class FppBoardBinarySensor(FppBoardEntity, BinarySensorEntity):
    """Something that a controller of another maker tells."""

    entity_description: FppBoardSensorDescription

    def __init__(
        self,
        entry: FppConfigEntry,
        base: str,
        board: Board,
        description: FppBoardSensorDescription,
    ) -> None:
        """Initialize."""
        super().__init__(entry, base, board, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Return whether there is something to tell, also that it is gone."""
        if self.entity_description.key == "connection":
            return self.coordinator.last_update_success
        return super().available

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.entity_description.is_on_fn(self.reading)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the details."""
        more = self.entity_description.attributes_fn
        return more(self.reading) if more else None


class FppBoardReceiver(FppBoardEntity, BinarySensorEntity):
    """Whether a receiver answers the controller that it is on."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "board_receiver"

    def __init__(
        self, entry: FppConfigEntry, base: str, board: Board, receiver: str
    ) -> None:
        """Initialize."""
        super().__init__(entry, base, board, f"receiver_{slugify(receiver)}")
        self._receiver = receiver
        self._attr_translation_placeholders = {"receiver": receiver}

    @property
    def is_on(self) -> bool | None:
        """Return whether it answers."""
        return self.reading.receivers.get(self._receiver)


class FppPortFuses(FppEntity[FppHardwareCoordinator], BinarySensorEntity):
    """On when the electronic fuse of any port has tripped."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "port_fuses"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.hardware, "port_fuses")

    @property
    def is_on(self) -> bool:
        """Return the state."""
        return bool(self.coordinator.data.tripped_ports)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return which ports."""
        return {"tripped_ports": self.coordinator.data.tripped_ports}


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


class FppAnnouncementAssistant(FppEntity[FppPluginCoordinator], BinarySensorEntity):
    """On when there are announcements, and FPP has all recordings."""

    _attr_translation_key = "announcement_assistant"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.plugins, "announcement_assistant")

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        if (plugin := self.coordinator.data.announcements) is None:
            return None
        return bool(plugin.announcements) and not plugin.problems

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return how it is set up, and what it did today."""
        plugin = self.coordinator.data.announcements or AnnouncementAssistant()
        return {
            "problems": plugin.problems,
            "announcements": [one.name for one in plugin.announcements],
            "places": plugin.places,
            "music_level": list(plugin.music) if plugin.music else None,
            "played_today": plugin.played_today,
            "last_played": plugin.last_played,
            "last_announcement": plugin.last,
        }


PLUGIN_SENSORS: dict[
    str,
    Callable[
        [FppConfigEntry],
        FppAnnouncementAssistant | FppPulseMesh | FppRemoteFalcon | FppTailscale,
    ],
] = {
    PLUGIN_ANNOUNCEMENTS: FppAnnouncementAssistant,
    PLUGIN_PULSEMESH: FppPulseMesh,
    PLUGIN_REMOTE_FALCON: FppRemoteFalcon,
    PLUGIN_TAILSCALE: FppTailscale,
}
