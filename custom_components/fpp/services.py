"""Actions of the Falcon Player integration.

They target the media player entity, so one call can address several
controllers, a whole area, or a label.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER_DOMAIN
from homeassistant.core import HomeAssistant, SupportsResponse, callback
from homeassistant.helpers import config_validation as cv, service
import voluptuous as vol

from .const import DOMAIN
from .effects import LONGEST
from .psa import AFTER_SONG, NOW
from .testing import DEFAULT_PATTERN, DEFAULT_SPEED, MAX_SPEED, MIN_SPEED, PATTERNS
from .times import MAX_MINUTES

ARGUMENT = vol.Any(str, bool, int, float, None)


def names(value: object) -> list[str]:
    """Accept a list, or text with commas: 1, 2, 45B."""
    if isinstance(value, str):
        value = value.split(",")
    return [name for item in cv.ensure_list(value) if (name := str(item).strip())]


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "start_playlist",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={
            vol.Required("playlist"): cv.string,
            vol.Optional("repeat", default=False): cv.boolean,
            vol.Optional("start_item"): vol.All(vol.Coerce(int), vol.Range(min=1)),
            vol.Optional("if_not_running", default=False): cv.boolean,
            vol.Optional("schedule_protected", default=False): cv.boolean,
        },
        func="async_start_playlist",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "stop_playlist",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={
            vol.Optional("when", default="now"): vol.In(
                ["now", "after_item", "after_loop"]
            )
        },
        func="async_stop_playlist",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "run_command",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={
            vol.Required("command"): cv.string,
            vol.Optional("arguments"): vol.Any(
                {cv.string: ARGUMENT}, vol.All(cv.ensure_list, [ARGUMENT])
            ),
        },
        func="async_run_command",
        supports_response=SupportsResponse.OPTIONAL,
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "get_commands",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema=None,
        func="async_get_commands",
        supports_response=SupportsResponse.ONLY,
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "test_lights",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={
            vol.Optional("ports"): names,
            # Model names can contain commas, so these are only split as a list.
            vol.Optional("models"): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional("pattern", default=DEFAULT_PATTERN): vol.In(list(PATTERNS)),
            vol.Optional("color"): vol.All(
                vol.Coerce(tuple), vol.ExactSequence((cv.byte,) * 3)
            ),
            vol.Optional("brightness", default=100): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=100)
            ),
            vol.Optional("speed", default=DEFAULT_SPEED): vol.All(
                vol.Coerce(int), vol.Range(min=MIN_SPEED, max=MAX_SPEED)
            ),
            vol.Optional("duration"): cv.positive_time_period,
        },
        func="async_test_lights",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "play_psa",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={
            vol.Required("name"): cv.string,
            vol.Optional("when", default=AFTER_SONG): vol.In([AFTER_SONG, NOW]),
        },
        func="async_play_psa",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "play_announcement",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={vol.Required("name"): cv.string},
        func="async_play_announcement",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "stop_announcement",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema=None,
        func="async_stop_announcement",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "run_effect",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={
            vol.Required("name"): cv.string,
            vol.Required("duration"): vol.All(
                cv.positive_time_period,
                vol.Range(min=timedelta(seconds=1), max=timedelta(seconds=LONGEST)),
            ),
            vol.Optional("amount"): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
        },
        func="async_run_effect",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "stop_effect",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={vol.Required("name"): cv.string},
        func="async_stop_effect",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "extend_show",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={
            vol.Required("minutes"): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=MAX_MINUTES)
            )
        },
        func="async_extend_show",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "end_show_early",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={vol.Optional("time"): cv.time},
        func="async_end_show_early",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "skip_next_show",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={
            vol.Optional("skip", default=True): cv.boolean,
            vol.Optional("automations", default=[]): cv.entities_domain("automation"),
        },
        func="async_skip_next_show",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "stop_test",
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema=None,
        func="async_stop_test",
    )
