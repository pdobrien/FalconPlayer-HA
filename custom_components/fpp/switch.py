"""Switches: the light test, and the power of single ports."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from .const import CMD_PORT, CMD_VIEWER_CONTROL_OFF, CMD_VIEWER_CONTROL_ON
from .coordinator import FppConfigEntry, FppHardwareCoordinator, FppStatusCoordinator
from .entity import FppEntity, async_add_as_found, is_port_used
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
