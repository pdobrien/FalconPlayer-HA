"""Diagnostics."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .bitrate import DATA_BITRATES
from .check import DATA_CHECKS
from .const import (
    CONF_BOARD_RECEIVERS,
    CONF_BOARDS,
    CONF_LEFT_OUT,
    CONF_MQTT_TOPIC,
    CONF_NOTIFY,
    CONF_POWER_SWITCH,
    CONF_PSA_MOMENTS,
    CONF_PSA_TURNS,
    CONF_PSAS,
    CONF_PSAS_LEFT_OUT,
    CONF_RECEIVER_POWER,
    CONF_REMOTE_FALCON_NOTIFY,
    CONF_REMOTE_FALCON_SECRET,
    CONF_REMOTE_FALCON_TOKEN,
    CONF_THINGS,
    CONF_VOICE_MOMENTS,
    CONF_VOICE_TURNS,
    CONF_WEATHER_NOTIFY,
    CONF_WEATHER_SOURCES,
    CONF_WLED,
)
from .coordinator import FppConfigEntry
from .favorites import DATA_FAVORITES
from .history import DATA_HISTORIES
from .journal import DATA_JOURNALS
from .usual import DATA_USUAL
from .versions import DATA_VERSIONS

TO_REDACT = {
    CONF_BOARDS,
    CONF_BOARD_RECEIVERS,
    CONF_LEFT_OUT,
    CONF_MQTT_TOPIC,
    CONF_NOTIFY,
    CONF_PASSWORD,
    CONF_POWER_SWITCH,
    CONF_RECEIVER_POWER,
    CONF_REMOTE_FALCON_NOTIFY,
    CONF_REMOTE_FALCON_SECRET,
    CONF_REMOTE_FALCON_TOKEN,
    CONF_THINGS,
    CONF_PSAS,
    CONF_PSAS_LEFT_OUT,
    CONF_PSA_MOMENTS,
    CONF_PSA_TURNS,
    CONF_VOICE_MOMENTS,
    CONF_VOICE_TURNS,
    CONF_URL,
    CONF_USERNAME,
    CONF_WEATHER_NOTIFY,
    CONF_WEATHER_SOURCES,
    CONF_WLED,
    "dns_name",
    "host_name",
    "ip",
    "outlet",
    "presence",
    "uuid",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: FppConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = entry.runtime_data
    system = asdict(data.system.data)
    system["commands"] = sorted(system["commands"])
    return {
        "entry": async_redact_data(
            {"data": dict(entry.data), "options": dict(entry.options)}, TO_REDACT
        ),
        "status": asdict(data.status.data),
        "status_updates_ok": data.status.last_update_success,
        "system": async_redact_data(system, TO_REDACT),
        "hardware": asdict(data.hardware.data),
        "boards": data.boards.describe(),
        "sent_to": data.boards.sent.describe(),
        "plugins": async_redact_data(asdict(data.plugins.data), TO_REDACT)
        | {"installed": sorted(data.plugins.data.installed)},
        "remote_falcon_api": data.show and data.show.last_update_success,
        "show_check": hass.data[DATA_CHECKS].get(entry).as_dict(),
        "favorites": hass.data[DATA_FAVORITES].get(entry).as_dict(),
        "logs": len(hass.data[DATA_JOURNALS].get(entry).happenings),
        "shows": len(hass.data[DATA_HISTORIES].get(entry).shows),
        "bitrates": hass.data[DATA_BITRATES].describe(entry),
        "versions": hass.data[DATA_VERSIONS].diagnose(entry),
        "usual_currents": hass.data[DATA_USUAL].describe(entry),
        "mqtt": {
            "subscribed": data.push.topic is not None,
            "messages": data.push.messages,
        },
    }
