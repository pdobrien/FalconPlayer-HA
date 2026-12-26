"""Sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    MAX_LENGTH_STATE_STATE,
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    Platform,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from .api import FppInfo, FppSensor, FppStatus
from .const import MODES, STATE_TESTING, STATES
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
    is_port_used,
    is_remote,
)

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class FppStatusSensorDescription(SensorEntityDescription):
    """Describes a sensor fed by the player status."""

    value_fn: Callable[[FppStatus], str | int | datetime | None]
    # Means nothing on a remote, which has no playlists or schedule.
    player_only: bool = False


@dataclass(frozen=True, kw_only=True)
class FppSystemSensorDescription(SensorEntityDescription):
    """Describes a sensor fed by the system information."""

    value_fn: Callable[[FppInfo], float | None]


STATUS_SENSORS = (
    FppStatusSensorDescription(
        key="status",
        translation_key="status",
        device_class=SensorDeviceClass.ENUM,
        options=STATES,
        value_fn=lambda status: STATE_TESTING if status.testing else status.state,
    ),
    FppStatusSensorDescription(
        key="playlist",
        translation_key="playlist",
        player_only=True,
        value_fn=lambda status: status.playlist,
    ),
    FppStatusSensorDescription(
        key="sequence",
        translation_key="sequence",
        value_fn=lambda status: status.sequence,
    ),
    FppStatusSensorDescription(
        key="song",
        translation_key="song",
        value_fn=lambda status: status.song,
    ),
    FppStatusSensorDescription(
        key="next_playlist",
        translation_key="next_playlist",
        player_only=True,
        value_fn=lambda status: status.next_playlist,
    ),
    FppStatusSensorDescription(
        key="next_start",
        translation_key="next_start",
        player_only=True,
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda status: status.next_start,
    ),
    FppStatusSensorDescription(
        key="show_end",
        translation_key="show_end",
        player_only=True,
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda status: status.show_end,
    ),
    FppStatusSensorDescription(
        key="mode",
        translation_key="mode",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=MODES,
        value_fn=lambda status: status.mode if status.mode in MODES else None,
    ),
)

SYSTEM_SENSORS = (
    FppSystemSensorDescription(
        key="cpu",
        translation_key="cpu",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda info: info.cpu,
    ),
    FppSystemSensorDescription(
        key="memory",
        translation_key="memory",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda info: info.memory,
    ),
    FppSystemSensorDescription(
        key="disk_used",
        translation_key="disk_used",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda info: (
            None if info.disk_used is None else round(info.disk_used, 1)
        ),
    ),
)

# FPP names the kind of its built-in sensors, and only the unit of a cape's.
UNITS: dict[str, tuple[SensorDeviceClass | None, str]] = {
    "c": (SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    "°c": (SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    "v": (SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.VOLT),
    "mv": (SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.MILLIVOLT),
    "a": (SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE),
    "ma": (SensorDeviceClass.CURRENT, UnitOfElectricCurrent.MILLIAMPERE),
    "rpm": (None, REVOLUTIONS_PER_MINUTE),
    "%": (None, PERCENTAGE),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    data = entry.runtime_data
    remote = is_remote(entry)
    if remote:
        async_remove_entities(
            hass,
            entry,
            Platform.SENSOR,
            [
                description.key
                for description in STATUS_SENSORS
                if description.player_only
            ]
            + ["next_item"],
        )
    else:
        async_add_entities([FppNextItemSensor(entry)])
    async_add_entities(
        [
            FppStatusSensor(entry, description)
            for description in STATUS_SENSORS
            if not (remote and description.player_only)
        ]
    )
    async_add_entities(
        [FppSystemSensor(entry, description) for description in SYSTEM_SENSORS]
    )

    # The first one also brings the total.
    async_add_as_found(
        entry,
        data.hardware,
        async_add_entities,
        lambda: (
            [None, *names]
            if (
                names := [
                    p.name
                    for p in data.hardware.data.ports.values()
                    if p.milliamps is not None
                ]
            )
            else []
        ),
        lambda port: [FppCurrentSensor(entry, port)],
    )

    known: set[str] = set()

    @callback
    def add_hardware_sensors() -> None:
        """Add what the board or cape measures, whenever it shows up."""
        new = [
            sensor
            for label, sensor in data.status.data.sensors.items()
            if label not in known
        ]
        known.update(sensor.label for sensor in new)
        if new:
            async_add_entities(FppHardwareSensor(entry, sensor) for sensor in new)

    add_hardware_sensors()
    entry.async_on_unload(data.status.async_add_listener(add_hardware_sensors))


class FppCurrentSensor(FppEntity[FppHardwareCoordinator], SensorEntity):
    """The current of one port, or of all together."""

    _attr_device_class = SensorDeviceClass.CURRENT
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.MILLIAMPERE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_suggested_unit_of_measurement = UnitOfElectricCurrent.AMPERE

    def __init__(self, entry: FppConfigEntry, port: str | None) -> None:
        """Initialize."""
        key = f"port_{slugify(port)}_current" if port else "total_current"
        super().__init__(entry, entry.runtime_data.hardware, key)
        self._port = port
        if port:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
            self._attr_entity_registry_enabled_default = is_port_used(entry, port)
            self._attr_translation_key = "port_current"
            self._attr_translation_placeholders = {"port": port}
            self._attr_extra_state_attributes = {"port": port}
        else:
            self._attr_translation_key = "total_current"

    @property
    def native_value(self) -> int | None:
        """Return the current."""
        ports = self.coordinator.data.ports
        if self._port:
            port = ports.get(self._port)
            return port.milliamps if port else None
        values = [p.milliamps for p in ports.values() if p.milliamps is not None]
        return sum(values) if values else None


class FppStatusSensor(FppEntity[FppStatusCoordinator], SensorEntity):
    """A sensor fed by the player status."""

    entity_description: FppStatusSensorDescription

    def __init__(
        self, entry: FppConfigEntry, description: FppStatusSensorDescription
    ) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.status, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | int | datetime | None:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.data)


class FppNextItemSensor(FppEntity[FppStatusCoordinator], SensorEntity):
    """What plays next. Unknown when FPP still has to shuffle, or stops."""

    _attr_translation_key = "next_item"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.status, "next_item")
        self._songs = entry.runtime_data.songs

    @property
    def native_value(self) -> str | None:
        """Return the title."""
        item = self.coordinator.data.next_item
        return self._songs.title(item)[:MAX_LENGTH_STATE_STATE] if item else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return who plays it."""
        item = self.coordinator.data.next_item
        return {"artist": self._songs.get(item.song).artist if item else None}


class FppSystemSensor(FppEntity[FppSystemCoordinator], SensorEntity):
    """A sensor fed by the system information."""

    entity_description: FppSystemSensorDescription

    def __init__(
        self, entry: FppConfigEntry, description: FppSystemSensorDescription
    ) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.data.info)


class FppHardwareSensor(FppEntity[FppStatusCoordinator], SensorEntity):
    """A temperature, voltage, fan or other sensor of the board or cape."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, entry: FppConfigEntry, sensor: FppSensor) -> None:
        """Initialize."""
        super().__init__(
            entry, entry.runtime_data.status, f"sensor_{slugify(sensor.label)}"
        )
        self._label = sensor.label
        self._attr_name = sensor.label
        if sensor.value_type == "Temperature":
            # FPP always reports Celsius here, whatever its own UI shows.
            unit = "c"
            if "temp" not in sensor.label.lower():
                self._attr_name = f"{sensor.label} temperature"
        elif sensor.value_type == "FanSpeed":
            unit = "rpm"
            self._attr_suggested_display_precision = 0
        else:
            unit = sensor.unit.lower()
        self._attr_device_class, self._attr_native_unit_of_measurement = UNITS.get(
            unit, (None, sensor.unit or None)
        )

    @property
    def available(self) -> bool:
        """Return whether FPP still reports this sensor."""
        return super().available and self._label in self.coordinator.data.sensors

    @property
    def native_value(self) -> float | None:
        """Return the value."""
        sensor = self.coordinator.data.sensors.get(self._label)
        return None if sensor is None else round(sensor.value, 2)
