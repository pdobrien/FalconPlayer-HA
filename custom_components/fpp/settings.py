"""The options of a controller that people can change on the dashboard card.

They are the same as in the options of the integration.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from .alerts import async_send_to, falcon_alerts, falcon_targets
from .api import FppError
from .check import DATA_CHECKS
from .const import (
    CONF_ALERT_REMOTE_FALCON,
    CONF_ALERT_REQUEST_PLAYS,
    CONF_ALERT_REQUESTS,
    CONF_MODEL_LIGHTS,
    CONF_MQTT_TOPIC,
    CONF_REMOTE_FALCON_NOTIFY,
    CONF_REMOTE_FALCON_SECRET,
    CONF_REMOTE_FALCON_TOKEN,
    CONF_REQUEST_PAUSE,
    CONF_SONG_NAMES,
    CONF_USE_MQTT,
    DEFAULT_REQUEST_PAUSE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
    MAX_CHECK_MINUTES,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    NAMES_FILE,
    NAMES_REMOTE_FALCON,
    NAMES_TAGS,
)
from .coordinator import FppConfigEntry
from .entity import device_id
from .plugins import async_check_account, has_remote_falcon

USUAL = {
    CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
    CONF_USE_MQTT: True,
    CONF_MQTT_TOPIC: "",
    CONF_MODEL_LIGHTS: False,
}


@callback
def async_setup_settings(hass: HomeAssistant) -> None:
    """Register the commands of the card."""
    websocket_api.async_register_command(hass, ws_settings)
    websocket_api.async_register_command(hass, ws_account)
    websocket_api.async_register_command(hass, ws_falcon_alerts)
    websocket_api.async_register_command(hass, ws_falcon_test)


def _topic(value: str) -> str:
    """Return a topic as MQTT wants it."""
    topic = value.strip().strip("/")
    if "#" in topic or "+" in topic:
        raise vol.Invalid("A topic without wildcards")
    return topic


@callback
def _async_get_entry(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> FppConfigEntry | None:
    """Return a controller, or answer that there is none. It may be off."""
    for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False):
        if device_id(hass, entry) == msg["device_id"]:
            return entry
    connection.send_error(
        msg["id"], websocket_api.ERR_NOT_FOUND, "This controller is not there any more"
    )
    return None


@callback
def _async_describe(hass: HomeAssistant, entry: FppConfigEntry) -> dict[str, Any]:
    """Return the settings. The token is a secret, so only whether there is one."""
    found = {key: entry.options.get(key, value) for key, value in USUAL.items()}
    if hass.data[DATA_CHECKS].get(entry).remote:
        return found
    found[CONF_SONG_NAMES] = entry.options.get(CONF_SONG_NAMES, NAMES_REMOTE_FALCON)
    if has_remote_falcon(entry):
        found["account"] = CONF_REMOTE_FALCON_TOKEN in entry.options
    return found


@callback
def _async_save(
    hass: HomeAssistant, entry: FppConfigEntry, new: dict[str, Any]
) -> None:
    """Change options, and set up the controller again if that is needed."""
    options = {key: value for key, value in entry.options.items() if key not in new}
    # What is empty is not there, as in the options of the integration.
    options |= {key: value for key, value in new.items() if value not in ("", None)}
    if options == entry.options:
        return
    changed = {key for key in new if options.get(key) != entry.options.get(key)}
    hass.config_entries.async_update_entry(entry, options=options)
    # Everything that names a song looks at that itself.
    if changed != {CONF_SONG_NAMES}:
        hass.config_entries.async_schedule_reload(entry.entry_id)
    elif hasattr(entry, "runtime_data"):
        entry.runtime_data.status.async_update_listeners()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/settings",
        vol.Required("device_id"): str,
        # Without it, this only tells how it is.
        vol.Optional("options"): {
            vol.Optional(CONF_SCAN_INTERVAL): vol.All(
                int, vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)
            ),
            vol.Optional(CONF_USE_MQTT): bool,
            vol.Optional(CONF_MQTT_TOPIC): vol.All(str, _topic),
            vol.Optional(CONF_MODEL_LIGHTS): bool,
            vol.Optional(CONF_SONG_NAMES): vol.In(
                (NAMES_REMOTE_FALCON, NAMES_TAGS, NAMES_FILE)
            ),
        },
    }
)
@websocket_api.require_admin
@callback
def ws_settings(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tell or change how the integration treats a controller."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    if options := msg.get("options"):
        _async_save(hass, entry, options)
    connection.send_result(msg["id"], _async_describe(hass, entry))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/remote_falcon",
        vol.Required("device_id"): str,
        # Both empty to do without them again
        vol.Required("token"): vol.All(str, vol.Strip),
        vol.Required("secret"): vol.All(str, vol.Strip),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_account(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Try the token and secret of Remote Falcon, and keep them if they work."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    token, secret = msg["token"], msg["secret"]
    if (token or secret) and (
        problem := await async_check_account(hass, entry.options, token, secret)
    ):
        connection.send_error(msg["id"], problem, "Remote Falcon does not take these")
        return
    _async_save(
        hass,
        entry,
        {CONF_REMOTE_FALCON_TOKEN: token, CONF_REMOTE_FALCON_SECRET: secret},
    )
    connection.send_result(msg["id"], _async_describe(hass, entry))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/remote_falcon/alerts",
        vol.Required("device_id"): str,
        # Without either, this only tells how it is.
        vol.Exclusive("options", "what"): {
            # Nobody is a choice as well.
            vol.Required("notify"): [cv.entity_domain("notify")],
            vol.Required(CONF_ALERT_REQUESTS): bool,
            vol.Required(CONF_ALERT_REQUEST_PLAYS): bool,
            vol.Required(CONF_ALERT_REMOTE_FALCON): bool,
            vol.Required(CONF_REQUEST_PAUSE): vol.All(
                int, vol.Range(min=0, max=MAX_CHECK_MINUTES)
            ),
        },
        vol.Exclusive("test", "what"): True,
    }
)
@websocket_api.require_admin
@callback
def ws_falcon_alerts(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tell or choose who hears what about Remote Falcon, or try it."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    if options := msg.get("options"):
        new = {CONF_REMOTE_FALCON_NOTIFY: options.pop("notify"), **options}
        # Everything looks at these itself, so no need to set it up again.
        hass.config_entries.async_update_entry(entry, options={**entry.options, **new})
    if "test" in msg:
        async_send_to(
            hass,
            falcon_targets(entry),
            "Remote Falcon",
            ["This is a test. Messages about Remote Falcon arrive here."],
        )
    connection.send_result(
        msg["id"],
        {
            "notify": falcon_targets(entry),
            **falcon_alerts(entry),
            CONF_REQUEST_PAUSE: entry.options.get(
                CONF_REQUEST_PAUSE, DEFAULT_REQUEST_PAUSE
            ),
            # Without a token, requests are only known when they are about to play.
            "account": CONF_REMOTE_FALCON_TOKEN in entry.options,
        },
    )


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/remote_falcon/test", vol.Required("device_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_falcon_test(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Try both ways to Remote Falcon: that of FPP, and our own with the token."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    if entry.state is not ConfigEntryState.LOADED:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This controller is not loaded"
        )
        return
    data = entry.runtime_data
    try:
        answer = await data.client.test_remote_falcon()
    except FppError as err:
        LOGGER.debug("Could not test Remote Falcon: %s", err)
        answer = {"error": "fpp"}
    took = answer.get("latencyMs")
    own = None
    if data.show:
        await data.show.async_refresh()
        own = {"ok": data.show.last_update_success, "error": data.show.lost}
    connection.send_result(
        msg["id"],
        {
            "fpp": {
                "ok": answer.get("ok") is True,
                "error": str(answer.get("error") or "") or None,
                "took": took if isinstance(took, int) else None,
            },
            # Nothing without a token
            "token": own,
        },
    )
