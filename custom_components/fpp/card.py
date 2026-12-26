"""Serves the dashboard card, so that it needs no separate download."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_integration
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

URL = f"/{DOMAIN}_static"
DATA_CARD: HassKey[str] = HassKey(f"{DOMAIN}_card")


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the files. Once per run, because this cannot be undone."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(URL, str(Path(__file__).parent / "www"), False)]
    )


async def async_load_card(hass: HomeAssistant) -> None:
    """Have the frontend load the card."""
    if DATA_CARD in hass.data:
        return
    # The version makes browsers fetch it again after an update.
    integration = await async_get_integration(hass, DOMAIN)
    hass.data[DATA_CARD] = url = f"{URL}/fpp-card.js?v={integration.version}"
    add_extra_js_url(hass, url)


@callback
def async_unload_card(hass: HomeAssistant) -> None:
    """Stop loading the card."""
    if url := hass.data.pop(DATA_CARD, None):
        remove_extra_js_url(hass, url)
