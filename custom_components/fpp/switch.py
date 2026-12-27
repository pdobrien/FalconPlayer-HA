"""Switches: the light test, the daylight, and the power of single ports."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from .const import CMD_PORT, CMD_VIEWER_CONTROL_OFF, CMD_VIEWER_CONTROL_ON
from .coordinator import FppConfigEntry, FppHardwareCoordinator, FppStatusCoordinator
from .daylight import DATA_DAYLIGHT, Daylight, DaylightStore
from .entity import FppEntity, async_add_as_found, async_remove_entities, is_port_used
from .plugins import RemoteFalconCoordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches."""
    async_add_entities([FppTestSwitch(entry)])
    if show := entry.runtime_data.show:
        async_add_entities([FppViewerControl(entry, show)])
    hardware = entry.runtime_data.hardware
    store = hass.data[DATA_DAYLIGHT]
    daylight = store.get(entry)
    follows = False

    @callback
    def update_daylight() -> None:
        """Have a switch for as long as someone wants to follow the daylight."""
        nonlocal follows
        if daylight is None or not daylight.wanted:
            follows = False
            async_remove_entities(hass, entry, Platform.SWITCH, ["daylight"])
        elif not follows and hardware.data.brightness is not None:
            follows = True
            async_add_entities([FppDaylightSwitch(entry, daylight, store)])

    update_daylight()
    entry.async_on_unload(store.async_listen(entry, update_daylight))
    entry.async_on_unload(hardware.async_add_listener(update_daylight))
    async_add_as_found(
        entry,
        hardware,
        async_add_entities,
        lambda: [p.name for p in hardware.data.ports.values() if p.enabled is not None],
        lambda name: [FppPortSwitch(entry, name)],
    )


class FppTestSwitch(FppEntity[FppStatusCoordinator], SwitchEntity):
    """Runs the test that the select entities describe."""

    _attr_translation_key = "test"

    def __init__(self, entry: FppConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.status, "test")
        self._tester = entry.runtime_data.tester

    @property
    def available(self) -> bool:
        """Return whether testing can work."""
        return super().available and self.coordinator.data.running

    @property
    def is_on(self) -> bool:
        """Return whether a test runs, whoever started it."""
        return self.coordinator.data.testing

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start the test."""
        await self._tester.async_start_selected()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the test."""
        await self._tester.async_stop()


class FppDaylightSwitch(FppEntity[FppHardwareCoordinator], SwitchEntity):
    """Whether the brightness follows the daylight."""

    _attr_translation_key = "daylight"
    _unrecorded_attributes = frozenset({"goal"})

    def __init__(
        self, entry: FppConfigEntry, daylight: Daylight, store: DaylightStore
    ) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.hardware, "daylight")
        self._entry = entry
        self._store = store
        self._daylight = daylight

    async def async_added_to_hass(self) -> None:
        """Follow the changes."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._store.async_listen(self._entry, self.async_write_ha_state)
        )

    @property
    def available(self) -> bool:
        """Return whether the brightness can change."""
        return super().available and self.coordinator.data.brightness is not None

    @property
    def is_on(self) -> bool:
        """Return whether it follows. Off while someone chose a brightness."""
        return self._daylight.is_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what it follows, and the brightness for the light outside."""
        return self._daylight.attributes

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Follow the daylight from now on."""
        await self._daylight.async_switch(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Keep the brightness as it is."""
        await self._daylight.async_switch(False)


class FppPortSwitch(FppEntity[FppHardwareCoordinator], SwitchEntity):
    """The power of one port. Turning it on also resets a tripped fuse."""

    _attr_device_class = SwitchDeviceClass.OUTLET
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "port"

    def __init__(self, entry: FppConfigEntry, port: str) -> None:
        """Initialize."""
        super().__init__(
            entry, entry.runtime_data.hardware, f"port_{slugify(port)}_power"
        )
        self._status = entry.runtime_data.status
        self._port = port
        self._attr_translation_placeholders = {"port": port}
        self._attr_extra_state_attributes = {"port": port}
        self._attr_entity_registry_enabled_default = is_port_used(entry, port)

    @property
    def available(self) -> bool:
        """Return whether FPP reports this port."""
        return super().available and self._port in self.coordinator.data.ports

    @property
    def is_on(self) -> bool | None:
        """Return whether the port has power."""
        return self.coordinator.data.ports[self._port].enabled

    async def _async_set(self, on: bool) -> None:
        await self._status.async_command(CMD_PORT, self._port, on)
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the port on."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the port off."""
        await self._async_set(False)


class FppViewerControl(FppEntity[RemoteFalconCoordinator], SwitchEntity):
    """Whether visitors can choose songs with Remote Falcon."""

    _attr_translation_key = "viewer_control"

    def __init__(self, entry: FppConfigEntry, show: RemoteFalconCoordinator) -> None:
        """Initialize."""
        super().__init__(entry, show, "viewer_control")
        self._status = entry.runtime_data.status

    @property
    def is_on(self) -> bool:
        """Return the state."""
        return self.coordinator.data.viewer_control

    async def _async_set(self, command: str) -> None:
        # The API can only read this. The plugin has commands to change it.
        await self._status.async_command(command)
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let visitors choose."""
        await self._async_set(CMD_VIEWER_CONTROL_ON)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Only play the playlist."""
        await self._async_set(CMD_VIEWER_CONTROL_OFF)
