"""The test helpers, from whichever package fits the Home Assistant version.

pytest-homeassistant covers 2026.11 and later, and
pytest-homeassistant-custom-component the versions before it.
"""

try:
    from pytest_homeassistant.common import (
        MockConfigEntry,
        async_fire_mqtt_message,
        async_fire_time_changed,
    )
except ImportError:
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_mqtt_message,
        async_fire_time_changed,
    )

__all__ = ["MockConfigEntry", "async_fire_mqtt_message", "async_fire_time_changed"]
