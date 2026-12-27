"""Base entity for the Falcon Player integration."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

from .const import DOMAIN, MODE_REMOTE
from .coordinator import FppConfigEntry


@callback
def is_remote(entry: FppConfigEntry) -> bool:
    """Return whether this controller follows a player instead of playing itself."""
    data = entry.runtime_data
    # The web server knows the mode too, for while fppd is down.
    return (data.status.data.mode or data.system.data.info.mode) == MODE_REMOTE


@callback
def async_remove_entities(
    hass: HomeAssistant, entry: FppConfigEntry, platform: Platform, keys: Iterable[str]
) -> None:
    """Forget entities that do not apply (any more).

    The registry restores a person's changes if they come back later.
    """
    registry = er.async_get(hass)
    for key in keys:
        if entity_id := registry.async_get_entity_id(
            platform, DOMAIN, f"{base_id(entry)}_{key}"
        ):
            registry.async_remove(entity_id)


@callback
def base_id(entry: FppConfigEntry) -> str:
    """Return what the unique IDs of this controller start with."""
    return entry.unique_id or entry.entry_id


@callback
def device_id(hass: HomeAssistant, entry: FppConfigEntry) -> str | None:
    """Return the ID of the device, for events."""
    identifier = (DOMAIN, base_id(entry))
    return next(
        (
            device.id
            for device in dr.async_entries_for_config_entry(
                dr.async_get(hass), entry.entry_id
            )
            if identifier in device.identifiers
        ),
        None,
    )


@callback
def is_port_used(entry: FppConfigEntry, port: str) -> bool:
    """Return whether pixels are set up on a monitored port.

    Boards monitor every port they have. When in doubt, a port counts as used.
    """
    used = {item.name for item in entry.runtime_data.system.data.test_ports}
    number = port.removeprefix("Port ")
    if not used or not number.rstrip("ABCDEF").isdecimal():
        return True
    # With a single smart receiver, FPP's string setup leaves out the letter.
    return number in used or number.removesuffix("A") in used


class FppEntity[CoordinatorT: DataUpdateCoordinator[Any]](
    CoordinatorEntity[CoordinatorT]
):
    """An entity on the controller's device."""

    _attr_has_entity_name = True

    def __init__(
        self, entry: FppConfigEntry, coordinator: CoordinatorT, key: str
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        base = base_id(entry)
        info = entry.runtime_data.system.data.info
        self._attr_unique_id = f"{base}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, base)},
            name=entry.title,
            manufacturer="Falcon Player",
            model=info.model,
            sw_version=info.version,
            configuration_url=entry.runtime_data.client.url,
        )


@callback
def async_add_as_found[KeyT](
    entry: FppConfigEntry,
    coordinator: DataUpdateCoordinator[Any],
    async_add_entities: AddConfigEntryEntitiesCallback,
    find: Callable[[], Iterable[KeyT]],
    create: Callable[[KeyT], Iterable[Entity]],
) -> None:
    """Add entities for things as they show up on the controller."""
    known: set[KeyT] = set()

    @callback
    def add_new() -> None:
        new = [key for key in find() if key not in known]
        known.update(new)
        if new:
            async_add_entities([entity for key in new for entity in create(key)])

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
