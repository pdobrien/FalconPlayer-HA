"""Lights: each model as an RGB light, when turned on in the options."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    EFFECT_OFF,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import FppError, default_argument
from .const import (
    CMD_MODEL_CLEAR,
    CMD_MODEL_EFFECT,
    CMD_MODEL_FILL,
    CMD_MODEL_STATE,
    CONF_MODEL_LIGHTS,
    DOMAIN,
    EFFECT_STOP,
    LOGGER,
)
from .coordinator import FppConfigEntry, FppHardwareCoordinator
from .entity import FppEntity, async_add_as_found

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the lights."""
    if not entry.options.get(CONF_MODEL_LIGHTS, False):
        registry = er.async_get(hass)
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if entity.domain == "light":
                registry.async_remove(entity.entity_id)
        return

    data = entry.runtime_data
    effects: list[str] = []
    try:
        effects = [e for e in await data.client.get_effects() if e != EFFECT_STOP]
    except FppError as err:
        LOGGER.debug("Could not read the effects: %s", err)
    async_add_as_found(
        entry,
        data.hardware,
        async_add_entities,
        # FPP splits names at commas in its commands, so it cannot address these.
        lambda: [name for name in data.hardware.data.models if "," not in name],
        lambda name: [FppModelLight(entry, name, effects)],
    )


class FppModelLight(FppEntity[FppHardwareCoordinator], LightEntity):
    """One model, drawn over whatever the show does."""

    _attr_brightness = 255
    _attr_color_mode = ColorMode.RGB
    _attr_rgb_color = (255, 255, 255)
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_translation_key = "model"

    def __init__(self, entry: FppConfigEntry, model: str, effects: list[str]) -> None:
        """Initialize."""
        super().__init__(entry, entry.runtime_data.hardware, f"model_{model}")
        self._data = entry.runtime_data
        self._model = model
        self._attr_name = model
        if effects:
            self._attr_effect_list = [EFFECT_OFF, *effects]
            self._attr_supported_features = LightEntityFeature.EFFECT
        self._update_attrs()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_attrs()
        super()._handle_coordinator_update()

    @callback
    def _update_attrs(self) -> None:
        # FPP does not report the color, so the last one set here is shown.
        state = self.coordinator.data.models.get(self._model)
        self._attr_is_on = state.active if state else None
        self._attr_effect = (state.effect if state else None) or EFFECT_OFF

    @property
    def available(self) -> bool:
        """Return whether the model exists."""
        return super().available and self._model in self.coordinator.data.models

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Fill the model with a color, or start an effect on it."""
        rgb = kwargs.get(ATTR_RGB_COLOR, self._attr_rgb_color)
        brightness = kwargs.get(ATTR_BRIGHTNESS, self._attr_brightness)
        effect = kwargs.get(ATTR_EFFECT, self._attr_effect)
        color = "#" + "".join(f"{round(c * brightness / 255):02X}" for c in rgb)
        if effect in (None, EFFECT_OFF):
            if self._attr_effect != EFFECT_OFF:
                await self._async_stop_effect()
            await self._async_run(CMD_MODEL_FILL, "Enabled", color)
        else:
            await self._async_run(
                CMD_MODEL_EFFECT,
                "Enabled",
                effect,
                *await self._async_effect_arguments(effect, color),
            )
        self._attr_is_on = True
        self._attr_rgb_color = rgb
        self._attr_brightness = brightness
        self._attr_effect = effect or EFFECT_OFF
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Give the model back to the show."""
        if self._attr_effect != EFFECT_OFF:
            await self._async_stop_effect()
        await self._async_run(CMD_MODEL_CLEAR)
        await self._async_run(CMD_MODEL_STATE, "Disabled")
        self._attr_is_on = False
        self._attr_effect = EFFECT_OFF
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    async def _async_run(self, command: str, *args: Any) -> None:
        await self._data.status.async_command(command, self._model, *args)

    async def _async_stop_effect(self) -> None:
        await self._async_run(CMD_MODEL_EFFECT, "Enabled", EFFECT_STOP)

    async def _async_effect_arguments(self, effect: str, color: str) -> list[Any]:
        """Use FPP's defaults, with the light's color for the first color."""
        try:
            arguments = await self._data.client.get_effect_arguments(effect)
        except FppError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        values: list[Any] = []
        colored = False
        for argument in arguments:
            if argument.get("type") == "color" and not colored:
                values.append(color)
                colored = True
            else:
                values.append(default_argument(argument))
        return values
