"""Sensors."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from functools import partial
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    MAX_LENGTH_STATE_STATE,
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    Platform,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfFrequency,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util, slugify

from .api import FppInfo, FppSensor, FppStatus
from .boards import Board, FppBoardEntity, Reading, async_follow_boards
from .check import DATA_CHECKS, RESULTS, ShowChecks
from .const import MODES, PLUGIN_REMOTE_FALCON, STATE_TESTING, STATES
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
    is_port_used,
    is_remote,
)
from .favorites import DATA_FAVORITES, FavoritesStore
from .plugins import (
    FppPluginCoordinator,
    RemoteFalconCoordinator,
    SongName,
    name_item,
    name_request,
    name_song,
    next_request,
)

PARALLEL_UPDATES = 0

TOP_SONGS = 10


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
# A voltage or temperature has to change by this much to be told again
STEPS: dict[str | None, float] = {
    UnitOfElectricPotential.VOLT: 0.1,
    UnitOfElectricPotential.MILLIVOLT: 100,
    UnitOfTemperature.CELSIUS: 0.5,
}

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
            + ["next_item", "show_check"],
        )
    else:
        async_add_entities(
            [FppNextItemSensor(entry), FppShowCheck(entry, hass.data[DATA_CHECKS])]
        )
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
    async_add_as_found(
        entry,
        data.system,
        async_add_entities,
        lambda: ["wifi"] if data.system.data.wifi else [],
        lambda _: [FppWifiSensor(entry)],
    )
    if data.show:
        async_add_entities([FppRequestsSensor(entry, data.show)])
    async_add_as_found(
        entry,
        data.plugins,
        async_add_entities,
        lambda: data.plugins.data.installed & {PLUGIN_REMOTE_FALCON},
        lambda _: [
            FppRequestsTodaySensor(entry),
            FppMostRequested(entry, hass.data[DATA_FAVORITES]),
        ],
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

    async_follow_boards(
        entry,
        async_add_entities,
        partial(_board_sensors, entry, base_id(entry)),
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


class Steady:
    """Leaves out what a measurement only flickers.

    Otherwise, each look at a controller is another value in the history, and a
    show has thousands of looks.
    """

    def __init__(self, unit: str | None) -> None:
        """Initialize."""
        self._step = STEPS.get(unit, 0)
        self._last: float | None = None

    def __call__(self, value: float | None) -> float | None:
        """Return a new value once it is different enough, else the one before."""
        if (
            value is None
            or self._last is None
            or abs(value - self._last) > self._step - 0.001
        ):
            self._last = value
        return self._last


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


class FppBoardSensor(FppBoardEntity, SensorEntity):
    """A value of a controller of another maker."""

    def __init__(
        self,
        entry: FppConfigEntry,
        base: str,
        board: Board,
        description: SensorEntityDescription,
        value: Callable[[Reading], float | datetime | None],
        placeholders: dict[str, str] | None = None,
    ) -> None:
        """Initialize."""
        super().__init__(entry, base, board, description.key)
        self.entity_description = description
        self._value = value
        self._steady = Steady(description.native_unit_of_measurement)
        if placeholders:
            self._attr_translation_placeholders = placeholders

    @property
    def native_value(self) -> float | datetime | None:
        """Return the value."""
        value = self._value(self.reading)
        return value if isinstance(value, datetime) else self._steady(value)


def _nth(values: tuple[float, ...], index: int) -> float | None:
    return values[index] if index < len(values) else None


def _port_current(reading: Reading, name: str) -> int | None:
    return next((port.milliamps for port in reading.ports if port.name == name), None)


def _board_sensors(
    entry: FppConfigEntry, base: str, board: Board, reading: Reading
) -> dict[str, Callable[[], Entity]]:
    """Return a way to make each sensor that a board has something for."""
    found: dict[str, Callable[[], Entity]] = {}

    def add(
        key: str,
        value: Callable[[Reading], float | datetime | None],
        placeholders: dict[str, str] | None = None,
        **description: Any,
    ) -> None:
        about = SensorEntityDescription(
            key=key, entity_category=EntityCategory.DIAGNOSTIC, **description
        )
        found[key] = partial(
            FppBoardSensor, entry, base, board, about, value, placeholders
        )

    for index in range(len(reading.temperatures)):
        add(
            f"temperature_{index + 1}",
            lambda now, index=index: _nth(now.temperatures, index),
            {"number": str(index + 1)},
            translation_key="board_temperature",
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            state_class=SensorStateClass.MEASUREMENT,
        )
    if reading.processor is not None:
        add(
            "processor_temperature",
            lambda now: now.processor,
            translation_key="board_processor",
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            state_class=SensorStateClass.MEASUREMENT,
        )
    for index in range(len(reading.voltages)):
        add(
            f"voltage_{index + 1}",
            lambda now, index=index: _nth(now.voltages, index),
            {"number": str(index + 1)},
            translation_key="board_voltage",
            device_class=SensorDeviceClass.VOLTAGE,
            native_unit_of_measurement=UnitOfElectricPotential.VOLT,
            state_class=SensorStateClass.MEASUREMENT,
        )
    if reading.started:
        add(
            "started",
            lambda now: now.started,
            translation_key="board_started",
            device_class=SensorDeviceClass.TIMESTAMP,
        )
    if reading.frame_rate is not None:
        add(
            "frame_rate",
            lambda now: now.frame_rate,
            translation_key="board_frame_rate",
            native_unit_of_measurement=UnitOfFrequency.HERTZ,
            state_class=SensorStateClass.MEASUREMENT,
        )
    current = {
        "device_class": SensorDeviceClass.CURRENT,
        "native_unit_of_measurement": UnitOfElectricCurrent.MILLIAMPERE,
        "suggested_unit_of_measurement": UnitOfElectricCurrent.AMPERE,
        "suggested_display_precision": 2,
        "state_class": SensorStateClass.MEASUREMENT,
    }
    # A receiver that does not answer now may do so later.
    measured = [p for p in reading.ports if p.milliamps is not None or p.there is False]
    if measured:
        add(
            "total_current",
            lambda now: now.milliamps,
            translation_key="board_current",
            **current,
        )
    for port in measured:
        add(
            f"port_{port.name.lower()}_current",
            lambda now, name=port.name: _port_current(now, name),
            {"port": port.name},
            translation_key="board_port_current",
            **current,
        )
    return found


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
        self._entry = entry

    @property
    def native_value(self) -> str | None:
        """Return the title. A request goes before the playlist."""
        name = self._name
        return name.title[:MAX_LENGTH_STATE_STATE] if name else None

    @property
    def _name(self) -> SongName | None:
        if request := next_request(self._entry):
            return name_request(self._entry, request)
        return name_item(self._entry, self.coordinator.data.next_item)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return who plays it, and whether a visitor asked for it."""
        request, name = next_request(self._entry), self._name
        return {
            "artist": name.artist if name else None,
            "requested": request is not None and not request.by_owner,
        }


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


class FppWifiSensor(FppEntity[FppSystemCoordinator], SensorEntity):
    """How well the controller receives its Wi-Fi."""

    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "wifi_signal"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, "wifi_signal")

    @property
    def native_value(self) -> int | None:
        """Return the signal."""
        wifi = self.coordinator.data.wifi
        return wifi.signal if wifi else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what to think of it."""
        wifi = self.coordinator.data.wifi
        return {"quality": wifi.quality if wifi else None}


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
        self._steady = Steady(self._attr_native_unit_of_measurement)

    @property
    def available(self) -> bool:
        """Return whether FPP still reports this sensor."""
        return super().available and self._label in self.coordinator.data.sensors

    @property
    def native_value(self) -> float | None:
        """Return the value."""
        sensor = self.coordinator.data.sensors.get(self._label)
        return self._steady(None if sensor is None else round(sensor.value, 2))


class FppRequestsSensor(FppEntity[RemoteFalconCoordinator], SensorEntity):
    """How many requests wait for their turn."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "requests"

    def __init__(self, entry: FppConfigEntry, show: RemoteFalconCoordinator) -> None:
        """Initialize."""
        super().__init__(entry, show, "requests")

    @property
    def native_value(self) -> int:
        """Return the number."""
        return len(self.coordinator.data.requests)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the songs, in the order they play, or with their votes."""
        show = self.coordinator.data
        return {
            "songs": [
                {"title": song.title, "artist": song.artist, "image": song.image}
                for song in show.requests
            ],
            "votes": [
                {
                    "title": song.title,
                    "artist": song.artist,
                    "image": song.image,
                    "votes": song.votes,
                }
                for song in show.votes
            ],
            "limit": show.limit,
            "full": show.full,
            "songs_offered": show.offered,
            "songs_resting": list(show.resting),
        }


class FppMostRequested(FppEntity[FppPluginCoordinator], SensorEntity):
    """The song that visitors chose most often this season."""

    _attr_translation_key = "most_requested"
    _unrecorded_attributes = frozenset({"season", "today"})

    def __init__(self, entry: FppConfigEntry, favorites: FavoritesStore) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.plugins, "most_requested")
        self._entry = entry
        self._favorites = favorites

    async def async_added_to_hass(self) -> None:
        """Follow the counts, and start a new day at midnight."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._favorites.async_add_listener(self._entry, self.async_write_ha_state)
        )
        if show := self._entry.runtime_data.show:
            # Names and artwork can change there. The same again is no news.
            self.async_on_remove(show.async_add_listener(self.async_write_ha_state))

        @callback
        def new_day(_: datetime) -> None:
            self.async_write_ha_state()

        self.async_on_remove(
            async_track_time_change(self.hass, new_day, hour=0, minute=0, second=0)
        )

    def _top(self, counts: Counter[str]) -> list[dict[str, Any]]:
        names = self._favorites.get(self._entry).names
        return [
            asdict(name_song(self._entry, sequence, None, names.get(sequence, ())))
            | {"count": count}
            for sequence, count in counts.most_common(TOP_SONGS)
        ]

    @property
    def native_value(self) -> str | None:
        """Return the title."""
        top = self._top(self._favorites.get(self._entry).season)
        return str(top[0]["title"])[:255] if top else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the most chosen songs, with how often."""
        found = self._favorites.get(self._entry)
        return {
            "today": self._top(found.today),
            "season": self._top(found.season),
            "season_total": found.season.total(),
            "since": found.since and found.since.isoformat(),
        }


class FppRequestsTodaySensor(FppEntity[FppPluginCoordinator], RestoreSensor):
    """How many songs that visitors chose went to FPP today."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_translation_key = "requests_today"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.plugins, "requests_today")
        self._attr_native_value = 0
        self._last: datetime | None = None
        self._day = dt_util.now().date()

    async def async_added_to_hass(self) -> None:
        """Go on counting after a restart."""
        await super().async_added_to_hass()
        state = await self.async_get_last_state()
        data = await self.async_get_last_sensor_data()
        if state and data and isinstance(data.native_value, (int, float)):
            last = state.attributes.get("last_request")
            self._last = last and dt_util.parse_datetime(str(last))
            if dt_util.as_local(state.last_updated).date() == self._day:
                self._attr_native_value = int(data.native_value)
        else:
            # What was queued before this existed does not count.
            self._last = self._queued
        self._count()
        self.async_on_remove(
            async_track_time_change(
                self.hass, self._new_day, hour=0, minute=0, second=0
            )
        )

    @property
    def _queued(self) -> datetime | None:
        report = self.coordinator.data.remote_falcon
        return report.queued.at if report and report.queued else None

    @callback
    def _new_day(self, now: datetime) -> None:
        self._attr_native_value = 0
        self.async_write_ha_state()

    @callback
    def _count(self) -> None:
        if (at := self._queued) and (self._last is None or at > self._last):
            self._last = at
            if dt_util.as_local(at).date() == dt_util.now().date():
                self._attr_native_value = int(self._attr_native_value or 0) + 1  # type: ignore[arg-type]

    @callback
    def _handle_coordinator_update(self) -> None:
        self._count()
        super()._handle_coordinator_update()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the last one."""
        report = self.coordinator.data.remote_falcon
        song = report.queued if report else None
        return {
            "last_request": self._last.isoformat() if self._last else None,
            "sequence": song.sequence if song else None,
            "voted": song.voted if song else None,
        }


class FppShowCheck(FppEntity[FppSystemCoordinator], SensorEntity):
    """The result of the check before the show."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = RESULTS
    _attr_translation_key = "show_check"

    def __init__(self, entry: FppConfigEntry, checks: ShowChecks) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, "show_check")
        self._entry = entry
        self._checks = checks

    async def async_added_to_hass(self) -> None:
        """Follow the checks."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._checks.async_add_listener(self._entry, self.async_write_ha_state)
        )

    @property
    def available(self) -> bool:
        """Return True: that a controller is off is just what this can tell."""
        return True

    @property
    def native_value(self) -> str | None:
        """Return the result."""
        return self._checks.get(self._entry).result

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what is wrong, and which show this is about."""
        return self._checks.async_describe(self._entry)
