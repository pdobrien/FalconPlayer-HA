"""Diagnostics."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_MQTT_TOPIC
from .coordinator import FppConfigEntry

TO_REDACT = {
    CONF_MQTT_TOPIC,
    CONF_PASSWORD,
    CONF_URL,
    CONF_USERNAME,
    "host_name",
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
        "mqtt": {
            "subscribed": data.push.topic is not None,
            "messages": data.push.messages,
        },
    }
