"""Instant updates through FPP's built-in MQTT publisher.

FPP can publish to an MQTT broker. When Home Assistant uses the same broker,
each message tells the status coordinator to look right away instead of at the
next poll. HTTP stays the single source of truth, so nothing breaks when MQTT
is not set up, is misconfigured, or stops.
"""

from __future__ import annotations

from collections.abc import Callable

from homeassistant.components import mqtt
from homeassistant.components.mqtt.models import ReceiveMessage
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .api import FppError
from .const import CONF_MQTT_TOPIC, CONF_USE_MQTT, LOGGER, MQTT_BASE
from .coordinator import FppConfigEntry, FppStatusCoordinator, FppSystemCoordinator

# Periodic dumps. They carry nothing that a state change has not announced.
IGNORED = frozenset(
    {"playlist_details", "fppd_status", "port_status", "version", "branch"}
)
MEDIA = "playlist/media/"


class FppPush:
    """Subscribes to one controller's topics."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FppConfigEntry,
        status: FppStatusCoordinator,
        system: FppSystemCoordinator,
    ) -> None:
        """Initialize."""
        self.hass = hass
        self.entry = entry
        self.status = status
        self.system = system
        self.topic: str | None = None
        self.messages = 0
        self._media: dict[str, str] = {}
        self._unsubscribe: Callable[[], None] | None = None
        self._starting = False

    @callback
    def async_start(self) -> None:
        """Subscribe if possible. Safe to call again and again."""
        if (
            self._unsubscribe
            or self._starting
            or not self.entry.options.get(CONF_USE_MQTT, True)
            or not mqtt.mqtt_config_entry_enabled(self.hass)
        ):
            return
        if not self.entry.options.get(CONF_MQTT_TOPIC) and not (
            self.status.data and self.status.data.mqtt_configured
        ):
            return
        self._starting = True
        self.entry.async_create_background_task(
            self.hass, self._async_subscribe(), f"fpp mqtt {self.entry.title}"
        )

    async def _async_subscribe(self) -> None:
        try:
            # In the background: this can wait for a slow broker.
            if not await mqtt.async_wait_for_mqtt_client(self.hass):
                return
            self.topic = await self._async_find_topic()
            self._unsubscribe = await mqtt.async_subscribe(
                self.hass, f"{self.topic}/#", self._async_message
            )
            LOGGER.debug("Listening on %s", self.topic)
        except (FppError, HomeAssistantError) as err:
            LOGGER.debug("MQTT updates are not available yet: %s", err)
        finally:
            self._starting = False

    async def _async_find_topic(self) -> str:
        if topic := self.entry.options.get(CONF_MQTT_TOPIC):
            return topic.strip("/")
        prefix = await self.status.client.get_setting("MQTTPrefix")
        base = f"{MQTT_BASE}/{self.system.data.info.host_name}"
        return f"{prefix}/{base}" if prefix else base

    @callback
    def async_stop(self) -> None:
        """Unsubscribe."""
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None

    @callback
    def _async_message(self, message: ReceiveMessage) -> None:
        assert self.topic is not None
        subtopic = message.topic[len(self.topic) + 1 :]
        self.messages += 1
        if subtopic.startswith(MEDIA):
            self._media[subtopic.removeprefix(MEDIA)] = str(message.payload)
        # The broker replays retained messages on subscribe; those are not news.
        if (
            message.retain
            or subtopic in IGNORED
            or subtopic.endswith("/set")
            or subtopic.startswith("set/")
        ):
            return
        self.entry.async_create_task(
            self.hass, self.status.async_request_refresh(), "fpp mqtt refresh"
        )

    def media_tag(self, name: str, song: str) -> str | None:
        """Return the title or artist tag, if it belongs to this song."""
        if self._media.get("status") != song:
            return None
        return self._media.get(name) or None
