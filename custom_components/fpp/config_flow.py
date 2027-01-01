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
    ATTR_UNIT_OF_MEASUREMENT,
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_URL,
    CONF_USERNAME,
    STATE_UNKNOWN,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
import voluptuous as vol
from yarl import URL

from .alerts import falcon_alerts, falcon_targets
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
    CONF_ALERT_NOT_READY,
    CONF_ALERT_PROBLEMS,
    CONF_ALERT_READY,
    CONF_ALERT_REMOTE_FALCON,
    CONF_ALERT_REQUEST_PLAYS,
    CONF_ALERT_REQUESTS,
    CONF_ALERT_UPDATES,
    CONF_ALWAYS_POWERED,
    CONF_CHECK_MINUTES,
    CONF_DARK,
    CONF_DARK_BRIGHTNESS,
    CONF_DAYLIGHT,
    CONF_DAYLIGHT_SENSOR,
    CONF_IGNORED_WARNINGS,
    CONF_LATER_AUTOMATIONS,
    CONF_LIGHT,
    CONF_LIGHT_BRIGHTNESS,
    CONF_MODEL_LIGHTS,
    CONF_MQTT_TOPIC,
    CONF_NOTIFY,
    CONF_POWER_SWITCH,
    CONF_REMOTE_FALCON_NOTIFY,
    CONF_REMOTE_FALCON_SECRET,
    CONF_REMOTE_FALCON_TOKEN,
    CONF_REQUEST_PAUSE,
    CONF_SONG_NAMES,
    CONF_USE_MQTT,
    CONF_WEATHER,
    CONF_WEATHER_NOTIFY,
    CONF_WEATHER_QUIET,
    CONF_WEATHER_QUIET_FROM,
    CONF_WEATHER_QUIET_UNTIL,
    CONF_WEATHER_RAIN,
    CONF_WEATHER_RAIN_CHANCE,
    CONF_WEATHER_SNOW,
    CONF_WEATHER_SNOW_CHANCE,
    CONF_WEATHER_SOURCES,
    CONF_WEATHER_WIND,
    CONF_WEATHER_WIND_SPEED,
    DAYLIGHT_OFF,
    DAYLIGHT_SENSOR,
    DAYLIGHT_SUN,
    DEFAULT_CHECK_MINUTES,
    DEFAULT_REQUEST_PAUSE,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USERNAME,
    DOMAIN,
    LINKS,
    MAX_BRIGHTNESS,
    MAX_CHECK_MINUTES,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    NAMES_FILE,
    NAMES_REMOTE_FALCON,
    NAMES_TAGS,
)
from .coordinator import FppConfigEntry
from .daylight import is_lux, levels_problem, source_problem, sun_height
from .levels import BRIGHTNESS, DATA_LEVELS, VOLUME, Quantity
from .moves import async_without_time
from .outlook import usual_options, weather_problem, wind_unit
from .plugins import async_check_account, has_remote_falcon
from .power import POWER_DOMAINS

HOST_SCHEMA = vol.Schema({vol.Required(CONF_HOST): TextSelector()})
REMOTE_FALCON_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_REMOTE_FALCON_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="off")
        ),
        vol.Optional(CONF_REMOTE_FALCON_SECRET): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="off")
        ),
    }
)


def _minutes(maximum: int) -> vol.All:
    return vol.All(
        NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=maximum,
                unit_of_measurement="min",
                mode=NumberSelectorMode.BOX,
            )
        ),
        vol.Coerce(int),
    )


SHOW_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CHECK_MINUTES, default=DEFAULT_CHECK_MINUTES): _minutes(
            MAX_CHECK_MINUTES
        ),
        vol.Optional(CONF_NOTIFY): EntitySelector(
            EntitySelectorConfig(domain="notify", multiple=True)
        ),
        vol.Required(CONF_ALERT_READY, default=True): BooleanSelector(),
        vol.Required(CONF_ALERT_NOT_READY, default=True): BooleanSelector(),
        vol.Required(CONF_ALERT_PROBLEMS, default=True): BooleanSelector(),
        vol.Required(CONF_ALERT_UPDATES, default=True): BooleanSelector(),
    }
)
FALCON_ALERTS_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_REMOTE_FALCON_NOTIFY): EntitySelector(
            EntitySelectorConfig(domain="notify", multiple=True)
        ),
        vol.Required(CONF_ALERT_REQUESTS): BooleanSelector(),
        vol.Required(CONF_ALERT_REQUEST_PLAYS): BooleanSelector(),
        vol.Required(CONF_ALERT_REMOTE_FALCON): BooleanSelector(),
        vol.Required(CONF_REQUEST_PAUSE, default=DEFAULT_REQUEST_PAUSE): _minutes(
            MAX_CHECK_MINUTES
        ),
    }
)
AFTER_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_LATER_AUTOMATIONS): EntitySelector(
            EntitySelectorConfig(domain="automation", multiple=True)
        ),
    }
)
DAYLIGHT_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_DAYLIGHT, default=DAYLIGHT_OFF): SelectSelector(
            SelectSelectorConfig(
                options=[DAYLIGHT_OFF, DAYLIGHT_SUN, DAYLIGHT_SENSOR],
                translation_key=CONF_DAYLIGHT,
            )
        ),
        vol.Optional(CONF_DAYLIGHT_SENSOR): EntitySelector(
            EntitySelectorConfig(domain=["sensor", "number", "input_number"])
        ),
    }
)


def _daylight_levels(unit: str | None) -> vol.Schema:
    light = NumberSelectorConfig(step="any", mode=NumberSelectorMode.BOX)
    if unit:
        light["unit_of_measurement"] = unit
    brightness = vol.All(
        NumberSelector(
            NumberSelectorConfig(
                min=1,
                max=MAX_BRIGHTNESS,
                unit_of_measurement="%",
                mode=NumberSelectorMode.BOX,
            )
        ),
        vol.Coerce(int),
    )
    return vol.Schema(
        {
            vol.Required(CONF_DARK): NumberSelector(light),
            vol.Required(CONF_DARK_BRIGHTNESS, default=40): brightness,
            vol.Required(CONF_LIGHT): NumberSelector(light),
            vol.Required(CONF_LIGHT_BRIGHTNESS, default=100): brightness,
        }
    )


def _weather(unit: str) -> vol.Schema:
    chance = vol.All(
        NumberSelector(
            NumberSelectorConfig(
                min=1, max=100, unit_of_measurement="%", mode=NumberSelectorMode.BOX
            )
        ),
        vol.Coerce(int),
    )
    speed = NumberSelectorConfig(
        min=1,
        max=500,
        step="any",
        unit_of_measurement=unit,
        mode=NumberSelectorMode.BOX,
    )
    return vol.Schema(
        {
            vol.Required(CONF_WEATHER, default=False): BooleanSelector(),
            vol.Optional(CONF_WEATHER_SOURCES): EntitySelector(
                EntitySelectorConfig(domain="weather", multiple=True)
            ),
            vol.Optional(CONF_WEATHER_NOTIFY): EntitySelector(
                EntitySelectorConfig(domain="notify", multiple=True)
            ),
            vol.Required(CONF_WEATHER_RAIN): BooleanSelector(),
            vol.Required(CONF_WEATHER_RAIN_CHANCE): chance,
            vol.Required(CONF_WEATHER_SNOW): BooleanSelector(),
            vol.Required(CONF_WEATHER_SNOW_CHANCE): chance,
            vol.Required(CONF_WEATHER_WIND): BooleanSelector(),
            vol.Required(CONF_WEATHER_WIND_SPEED): NumberSelector(speed),
            vol.Required(CONF_WEATHER_QUIET): BooleanSelector(),
            vol.Required(CONF_WEATHER_QUIET_FROM): TimeSelector(),
            vol.Required(CONF_WEATHER_QUIET_UNTIL): TimeSelector(),
        }
    )


AUTH_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME, default=DEFAULT_USERNAME): TextSelector(),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)
GENERAL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ALWAYS_POWERED, default=False): BooleanSelector(),
        vol.Optional(CONF_POWER_SWITCH): EntitySelector(
            EntitySelectorConfig(domain=list(POWER_DOMAINS))
        ),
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


def _links(*quantities: Quantity) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(quantity.option, default=quantity.usual): SelectSelector(
                SelectSelectorConfig(options=LINKS, translation_key="link")
            )
            for quantity in quantities
        }
    )


SONG_NAMES_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SONG_NAMES, default=NAMES_REMOTE_FALCON): SelectSelector(
            SelectSelectorConfig(
                options=[NAMES_REMOTE_FALCON, NAMES_TAGS, NAMES_FILE],
                translation_key=CONF_SONG_NAMES,
            )
        ),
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
            or not entry.runtime_data.status.answers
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
    """The options, by subject."""

    _daylight: dict[str, Any]

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose a subject. A remote only has general options."""
        if self.hass.data[DATA_CHECKS].get(self.config_entry).remote:
            return await self.async_step_general()
        menu = [
            "show",
            "link",
            "daylight",
            "after_show",
            "weather",
            "song_names",
            "general",
        ]
        if has_remote_falcon(self.config_entry):
            menu[6:6] = ["remote_falcon", "remote_falcon_alerts"]
        return self.async_show_menu(step_id="init", menu_options=menu)

    @callback
    def _async_save(self, schema: vol.Schema, new: dict[str, Any]) -> ConfigFlowResult:
        """Change the options of one form. A field left empty is not in there."""
        shown = {str(key) for key in schema.schema}
        kept = {
            key: value
            for key, value in self.config_entry.options.items()
            if key not in shown
        }
        return self.async_create_entry(data=kept | new)

    @callback
    def _async_form(
        self,
        step_id: str,
        schema: vol.Schema,
        user_input: dict[str, Any] | None = None,
        errors: dict[str, str] | None = None,
        **placeholders: str,
    ) -> ConfigFlowResult:
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self.config_entry.options
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Polling, MQTT and lights."""
        errors: dict[str, str] = {}
        schema = GENERAL_SCHEMA
        if warnings := self._warnings:
            schema = schema.extend(
                {
                    vol.Optional(CONF_IGNORED_WARNINGS): SelectSelector(
                        SelectSelectorConfig(options=warnings, multiple=True)
                    )
                }
            )
        if user_input is not None:
            if user_input[CONF_ALWAYS_POWERED]:
                user_input.pop(CONF_POWER_SWITCH, None)
            topic = user_input.pop(CONF_MQTT_TOPIC, "").strip().strip("/")
            if topic:
                user_input[CONF_MQTT_TOPIC] = topic
            if "#" not in topic and "+" not in topic:
                return self._async_save(schema, user_input)
            errors[CONF_MQTT_TOPIC] = "invalid_topic"
        return self._async_form("general", schema, user_input, errors)

    async def async_step_show(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The check before the show, and messages."""
        if user_input is not None:
            return self._async_save(SHOW_SCHEMA, user_input)
        return self._async_form("show", SHOW_SCHEMA)

    async def async_step_remote_falcon_alerts(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Messages about requests and problems."""
        entry = self.config_entry
        if user_input is not None:
            # An empty field is a choice too: nobody hears about it.
            new = {CONF_REMOTE_FALCON_NOTIFY: []} | user_input
            return self._async_save(FALCON_ALERTS_SCHEMA, new)
        now = {
            **entry.options,
            **falcon_alerts(entry),
            CONF_REMOTE_FALCON_NOTIFY: falcon_targets(entry),
        }
        return self._async_form("remote_falcon_alerts", FALCON_ALERTS_SCHEMA, now)

    async def async_step_link(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """How the brightness and volume of all controllers go together."""
        # Only the fpp-brightness plugin has a brightness, and not all have that.
        entry: FppConfigEntry = self.config_entry
        without = entry.state is ConfigEntryState.LOADED and not self.hass.data[
            DATA_LEVELS
        ].count(entry)
        schema = _links(VOLUME) if without else _links(BRIGHTNESS, VOLUME)
        if user_input is not None:
            return self._async_save(schema, user_input)
        return self._async_form("link", schema)

    async def async_step_song_names(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Where the titles and artists of songs come from."""
        if user_input is not None:
            return self._async_save(SONG_NAMES_SCHEMA, user_input)
        return self._async_form("song_names", SONG_NAMES_SCHEMA)

    async def async_step_after_show(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """What has to wait when someone makes a show longer."""
        errors: dict[str, str] = {}
        names = ""
        if user_input is not None:
            chosen = user_input.get(CONF_LATER_AUTOMATIONS, [])
            if not (wrong := async_without_time(self.hass, chosen)):
                return self._async_save(AFTER_SCHEMA, user_input)
            errors[CONF_LATER_AUTOMATIONS] = "no_fixed_time"
            names = ", ".join(
                state.name if (state := self.hass.states.get(item)) else item
                for item in wrong
            )
        return self._async_form(
            "after_show", AFTER_SCHEMA, user_input, errors, names=names
        )

    async def async_step_daylight(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """What tells how light it is outside."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if problem := source_problem(self.hass, user_input):
                errors = dict([problem])
            elif user_input[CONF_DAYLIGHT] == DAYLIGHT_OFF:
                return self._async_save(DAYLIGHT_SCHEMA, user_input)
            else:
                self._daylight = user_input
                if user_input[CONF_DAYLIGHT] == DAYLIGHT_SUN:
                    return await self.async_step_daylight_sun()
                return await self.async_step_daylight_sensor()
        return self._async_form("daylight", DAYLIGHT_SCHEMA, user_input, errors)

    async def async_step_daylight_sun(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """How bright the lights are at which height of the sun."""
        return self._async_daylight_levels(
            "daylight_sun",
            user_input,
            "°",
            {CONF_DARK: -6, CONF_LIGHT: 5},
            f"{sun_height(self.hass):.1f}°",
        )

    async def async_step_daylight_sensor(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """How bright the lights are at which reading of the sensor."""
        entity_id = self._daylight[CONF_DAYLIGHT_SENSOR]
        state = self.hass.states.get(entity_id)
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) if state else None
        return self._async_daylight_levels(
            "daylight_sensor",
            user_input,
            unit,
            {CONF_DARK: 5, CONF_LIGHT: 1000} if is_lux(state) else {},
            f"{state.state} {unit or ''}".strip() if state else STATE_UNKNOWN,
            name=state.name if state else entity_id,
        )

    @callback
    def _async_daylight_levels(
        self,
        step_id: str,
        user_input: dict[str, Any] | None,
        unit: str | None,
        usual: dict[str, Any],
        reading: str,
        **placeholders: str,
    ) -> ConfigFlowResult:
        schema = _daylight_levels(unit)
        errors: dict[str, str] = {}
        if user_input is not None:
            chosen = self._daylight | user_input
            if not (problem := levels_problem(chosen)):
                return self._async_save(DAYLIGHT_SCHEMA.extend(schema.schema), chosen)
            errors = dict([problem])
        options = dict(self.config_entry.options)
        if any(
            options.get(key) != self._daylight.get(key)
            for key in (CONF_DAYLIGHT, CONF_DAYLIGHT_SENSOR)
        ):
            # What was there is about something else.
            for key in (CONF_DARK, CONF_LIGHT):
                options.pop(key, None)
        return self._async_form(
            step_id,
            schema,
            user_input or usual | options,
            errors,
            reading=reading,
            **placeholders,
        )

    async def async_step_weather(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Messages about rain, snow and wind in the forecast."""
        errors: dict[str, str] = {}
        schema = _weather(wind_unit(self.hass))
        if user_input is not None:
            if not (problem := weather_problem(self.hass, user_input)):
                return self._async_save(schema, user_input)
            errors = dict([problem])
        return self._async_form(
            "weather",
            schema,
            user_input or usual_options(self.hass) | dict(self.config_entry.options),
            errors,
        )

    async def async_step_remote_falcon(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The token for requests as they come in."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (error := await self._async_check_remote_falcon(user_input)):
                return self._async_save(REMOTE_FALCON_SCHEMA, user_input)
            errors[CONF_REMOTE_FALCON_TOKEN] = error
        return self._async_form(
            "remote_falcon",
            REMOTE_FALCON_SCHEMA,
            user_input,
            errors,
            account_url="https://remotefalcon.com/control-panel",
        )

    @property
    def _warnings(self) -> list[str]:
        """Return the warnings that are ignored, or can be."""
        entry: FppConfigEntry = self.config_entry
        warnings = list(entry.options.get(CONF_IGNORED_WARNINGS, []))
        if entry.state is ConfigEntryState.LOADED:
            warnings += entry.runtime_data.status.data.warnings
        return warnings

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
        return await async_check_account(
            self.hass, self.config_entry.options, token, secret
        )
