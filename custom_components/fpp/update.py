"""Tells about newer versions of FPP and its plugins. They are installed in FPP."""

from __future__ import annotations

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import FppConfigEntry, FppSystemCoordinator
from .entity import FppEntity, async_remove_entities
from .versions import DATA_VERSIONS, FPP, Software, unique_key

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Have one for FPP, and one for each plugin as long as it is installed."""
    versions = hass.data[DATA_VERSIONS]
    async_add_entities([FppUpdate(entry, versions.async_fpp(entry))])
    known: set[str] = set()

    @callback
    def follow() -> None:
        plugins = versions.async_plugins(entry)
        async_remove_entities(
            hass, entry, Platform.UPDATE, map(unique_key, known - plugins.keys())
        )
        async_add_entities(
            FppUpdate(entry, plugin)
            for key, plugin in plugins.items()
            if key not in known
        )
        known.clear()
        known.update(plugins)

    follow()
    entry.async_on_unload(versions.async_listen(follow))


class FppUpdate(FppEntity[FppSystemCoordinator], UpdateEntity):
    """Whether there is a newer version. Also known while the controller is off."""

    def __init__(self, entry: FppConfigEntry, software: Software) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.system, unique_key(software.key))
        self._entry = entry
        self._key = software.key
        if software.key == FPP:
            self._attr_translation_key = FPP
            self._attr_title = "Falcon Player (FPP)"
        else:
            self._attr_name = self._attr_title = software.name
        self._software = software

    @property
    def available(self) -> bool:
        """Return that this stays known."""
        return True

    async def async_added_to_hass(self) -> None:
        """Follow what is known."""
        await super().async_added_to_hass()
        versions = self.hass.data[DATA_VERSIONS]
        self.async_on_remove(versions.async_listen(self._handle_coordinator_update))

    @callback
    def _handle_coordinator_update(self) -> None:
        versions = self.hass.data[DATA_VERSIONS]
        if self._key == FPP:
            self._software = versions.async_fpp(self._entry)
        elif found := versions.async_plugins(self._entry).get(self._key):
            self._software = found
        self.async_write_ha_state()

    @property
    def supported_features(self) -> UpdateEntityFeature:
        """Return whether there is something to read."""
        if self._software.notes:
            return UpdateEntityFeature.RELEASE_NOTES
        return UpdateEntityFeature(0)

    @property
    def installed_version(self) -> str | None:
        """Return the version that is installed."""
        return self._software.installed

    @property
    def latest_version(self) -> str | None:
        """Return the newest one."""
        return self._software.latest

    @property
    def release_url(self) -> str | None:
        """Return where to read about it."""
        return self._software.url if self._software.waiting else None

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Return what FPP said. These are not always numbers."""
        return latest_version != installed_version

    async def async_release_notes(self) -> str | None:
        """Return what is new."""
        return self._software.notes
