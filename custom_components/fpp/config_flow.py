"""Config flow for the Falcon Player integration."""

from __future__ import annotations

from collections.abc import Mapping
from ipaddress import ip_address
from typing import Any

from homeassistant.config_entries import (
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_URL,
    CONF_USERNAME,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
import voluptuous as vol
from yarl import URL

from .api import (
    FppAuthError,
    FppClient,
    FppConnectionError,
    FppError,
    FppInfo,
    parse_url,
)
from .check import DATA_CHECKS
from .const import (
    CONF_CHECK_MINUTES,
    CONF_MODEL_LIGHTS,
    CONF_MQTT_TOPIC,
    CONF_REMOTE_FALCON_SECRET,
    CONF_REMOTE_FALCON_TOKEN,
    CONF_USE_MQTT,
    DEFAULT_CHECK_MINUTES,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USERNAME,
    DOMAIN,
    MAX_CHECK_MINUTES,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    PLUGIN_REMOTE_FALCON,
)
from .coordinator import FppConfigEntry
from .plugins import (
    RemoteFalconAuthError,
    RemoteFalconBlockedError,
    RemoteFalconError,
    async_get_show,
)

HOST_SCHEMA = vol.Schema({vol.Required(CONF_HOST): TextSelector()})
REMOTE_FALCON_SCHEMA = {
    vol.Optional(CONF_REMOTE_FALCON_TOKEN): TextSelector(
        TextSelectorConfig(autocomplete="off")
    ),
    vol.Optional(CONF_REMOTE_FALCON_SECRET): TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="off")
    ),
}
CHECK_SCHEMA = {
    vol.Required(CONF_CHECK_MINUTES, default=DEFAULT_CHECK_MINUTES): vol.All(
        NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=MAX_CHECK_MINUTES,
                unit_of_measurement="min",
                mode=NumberSelectorMode.BOX,
            )
        ),
        vol.Coerce(int),
    )
}
AUTH_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME, default=DEFAULT_USERNAME): TextSelector(),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)
OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
            NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Coerce(int),
        ),
        vol.Required(CONF_USE_MQTT, default=True): BooleanSelector(),
        vol.Optional(CONF_MQTT_TOPIC): TextSelector(),
        vol.Required(CONF_MODEL_LIGHTS, default=False): BooleanSelector(),
    }
)


class FppConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a controller."""

    VERSION = 1
    MINOR_VERSION = 2

    def __init__(self) -> None:
        """Initialize."""
        self._data: dict[str, Any] = {}
        self._name = ""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: FppConfigEntry) -> FppOptionsFlow:
        """Return the options flow."""
        return FppOptionsFlow()

    async def _async_identify(self) -> tuple[FppInfo | None, str | None]:
        """Ask the address in self._data who it is. Returns info or an error."""
        client = FppClient(
            async_get_clientsession(self.hass),
            self._data[CONF_URL],
            self._data.get(CONF_USERNAME),
            self._data.get(CONF_PASSWORD),
        )
        try:
            return await client.get_info(), None
        except FppAuthError:
            return None, "invalid_auth"
        except FppConnectionError:
            return None, "cannot_connect"
        except FppError:
            return None, "not_fpp"

    async def _async_use(self, info: FppInfo) -> None:
        """Claim this controller for the flow."""
        self._name = info.host_name
        if info.uuid:
            await self.async_set_unique_id(info.uuid, raise_on_progress=False)
            self._abort_if_unique_id_configured()
        else:
            self._async_abort_entries_match({CONF_URL: self._data[CONF_URL]})

    def _async_create(self) -> ConfigFlowResult:
        return self.async_create_entry(title=self._name, data=self._data)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                self._data = {CONF_URL: parse_url(user_input[CONF_HOST])}
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                info, error = await self._async_identify()
                if error == "invalid_auth":
                    return await self.async_step_auth()
                if info:
                    await self._async_use(info)
                    return self._async_create()
                errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(HOST_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the web UI password, when one is set."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data.update(user_input)
            info, error = await self._async_identify()
            if info:
                await self._async_use(info)
                return self._async_create()
            errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id="auth",
            data_schema=AUTH_SCHEMA,
            description_placeholders={"url": self._data[CONF_URL]},
            errors=errors,
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a controller announcing itself."""
        # The announced port is MultiSync's; the web server is on 80.
        url = URL.build(scheme="http", host=str(discovery_info.ip_address))
        name = discovery_info.hostname.removesuffix(".").removesuffix(".local")
        return await self._async_discovered(str(url), name)

    async def async_step_integration_discovery(
        self, discovery_info: dict[str, Any]
    ) -> ConfigFlowResult:
        """Handle a controller another one knows about."""
        return await self._async_discovered(
            discovery_info[CONF_URL], discovery_info[CONF_NAME]
        )

    async def _async_discovered(self, url: str, name: str) -> ConfigFlowResult:
        self._data = {CONF_URL: parse_url(url)}
        self._async_abort_entries_match({CONF_URL: self._data[CONF_URL]})
        info, error = await self._async_identify()
        if error == "invalid_auth":
            # Its identity is behind the password, so the address must do.
            await self.async_set_unique_id(self._data[CONF_URL])
            self._abort_if_unique_id_configured()
            self._name = name
        elif info is None:
            return self.async_abort(reason=error or "unknown")
        elif info.uuid is None:
            return self.async_abort(reason="no_identity")
        else:
            entry = await self.async_set_unique_id(info.uuid)
            if entry and self._async_moved(entry):
                self._abort_if_unique_id_configured(updates=self._data)
            self._abort_if_unique_id_configured()
            self._name = info.host_name
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_confirm()

    @callback
    def _async_moved(self, entry: FppConfigEntry) -> bool:
        """Return whether a known controller seems to have a new address.

        A controller on both Ethernet and Wi-Fi is found under each address, so
        only follow it when the one in use has stopped answering.
        """
        try:
            ip_address(URL(entry.data.get(CONF_URL, "")).host or "")
        except ValueError:
            return False  # A host name keeps working by itself.
        return (
            entry.state is not ConfigEntryState.LOADED
            or not entry.runtime_data.status.last_update_success
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a discovered controller."""
        if user_input is not None:
            info, error = await self._async_identify()
            if error == "invalid_auth":
                return await self.async_step_auth()
            if info is None:
                return self.async_abort(reason=error or "unknown")
            await self._async_use(info)
            return self._async_create()
        self._set_confirm_only()
        return self.async_show_form(
            step_id="confirm",
            description_placeholders={"name": self._name, "url": self._data[CONF_URL]},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle a password that stopped working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new password."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data = {**entry.data, **user_input}
            info, error = await self._async_identify()
            if info:
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
            errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=AUTH_SCHEMA,
            description_placeholders={"name": entry.title},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                url = parse_url(user_input[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                self._data = {**entry.data, CONF_URL: url}
                info, error = await self._async_identify()
                if info:
                    if info.uuid:
                        await self.async_set_unique_id(info.uuid)
                        self._abort_if_unique_id_mismatch(reason="wrong_device")
                    return self.async_update_reload_and_abort(
                        entry, data_updates={CONF_URL: url}
                    )
                errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                HOST_SCHEMA, user_input or {CONF_HOST: entry.data[CONF_URL]}
            ),
            description_placeholders={"name": entry.title},
            errors=errors,
        )


class FppOptionsFlow(OptionsFlowWithReload):
    """Polling and MQTT options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            topic = user_input.get(CONF_MQTT_TOPIC, "").strip().strip("/")
            if "#" in topic or "+" in topic:
                errors[CONF_MQTT_TOPIC] = "invalid_topic"
            elif error := await self._async_check_remote_falcon(user_input):
                errors[CONF_REMOTE_FALCON_TOKEN] = error
            else:
                user_input.pop(CONF_MQTT_TOPIC, None)
                if topic:
                    user_input[CONF_MQTT_TOPIC] = topic
                return self.async_create_entry(data=user_input)
        # A remote has no shows of its own.
        remote = self.hass.data[DATA_CHECKS].get(self.config_entry).remote
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA.extend({} if remote else CHECK_SCHEMA).extend(
                    REMOTE_FALCON_SCHEMA if self._has_remote_falcon else {}
                ),
                user_input or self.config_entry.options,
            ),
            errors=errors,
            description_placeholders={
                "account_url": "https://remotefalcon.com/control-panel"
            },
        )

    @property
    def _has_remote_falcon(self) -> bool:
        """Return whether the fields for Remote Falcon make sense here."""
        entry: FppConfigEntry = self.config_entry
        return CONF_REMOTE_FALCON_TOKEN in entry.options or (
            entry.state is ConfigEntryState.LOADED
            and PLUGIN_REMOTE_FALCON in entry.runtime_data.plugins.data.installed
        )

    async def _async_check_remote_falcon(
        self, user_input: dict[str, Any]
    ) -> str | None:
        """Try the token and the secret, and return what is wrong with them."""
        new = [
            str(user_input.pop(key, "")).strip()
            for key in (CONF_REMOTE_FALCON_TOKEN, CONF_REMOTE_FALCON_SECRET)
        ]
        if not any(new):
            return None
        token, secret = new
        user_input |= {
            CONF_REMOTE_FALCON_TOKEN: token,
            CONF_REMOTE_FALCON_SECRET: secret,
        }
        if not all(new):
            return "remote_falcon_both"
        options = self.config_entry.options
        if (token, secret) == (
            options.get(CONF_REMOTE_FALCON_TOKEN),
            options.get(CONF_REMOTE_FALCON_SECRET),
        ):
            return None
        try:
            await async_get_show(async_get_clientsession(self.hass), token, secret)
        except RemoteFalconAuthError:
            return "remote_falcon_auth"
        except RemoteFalconBlockedError:
            return "remote_falcon_blocked"
        except RemoteFalconError:
            return "remote_falcon_connect"
        return None
