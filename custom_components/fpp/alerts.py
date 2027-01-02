"""Messages to the phones that someone chose in the options."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util, slugify
from homeassistant.util.hass_dict import HassKey
import voluptuous as vol

from .const import (
    CONF_ALERT_NOT_READY,
    CONF_ALERT_PROBLEMS,
    CONF_ALERT_READY,
    CONF_ALERT_REMOTE_FALCON,
    CONF_ALERT_REQUEST_PLAYS,
    CONF_ALERT_REQUESTS,
    CONF_NOTIFY,
    CONF_REMOTE_FALCON_NOTIFY,
    CONF_REQUEST_PAUSE,
    DEFAULT_REQUEST_PAUSE,
    DOMAIN,
    LOGGER,
)

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry

# A message with more lines than this is no fun on a phone.
MAX_LINES = 8
MOBILE_APP = "mobile_app"

# When each player last told about a song, for each kind of message. Kept when an
# entry reloads.
DATA_LAST_SONG: HassKey[dict[str, datetime]] = HassKey(f"{DOMAIN}_last_song")


@callback
def wants(entry: FppConfigEntry, alert: str) -> bool:
    """Return whether someone wants this kind of message."""
    return bool(entry.options.get(CONF_NOTIFY)) and entry.options.get(alert, True)


@callback
def async_send(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    alert: str,
    title: str,
    lines: Sequence[str],
) -> None:
    """Send a message, if wanted."""
    if wants(entry, alert):
        async_send_to(hass, entry.options[CONF_NOTIFY], title, lines)


@callback
def async_send_to(
    hass: HomeAssistant,
    targets: Sequence[str],
    title: str,
    lines: Sequence[str],
    picture: str | None = None,
) -> None:
    """Send a message, with a picture for the apps of Home Assistant."""
    if (more := len(lines) - MAX_LINES) > 0:
        lines = [*lines[:MAX_LINES], f"And {more} more"]
    message = "\n".join(lines)
    for target in targets:
        hass.async_create_task(
            _async_send(hass, target, title, message, picture),
            f"fpp message to {target}",
        )


def _action_with_pictures(hass: HomeAssistant, target: str) -> str | None:
    """Return the action of a phone that takes more than a text.

    The entities for messages cannot send pictures. The older actions of the app can.
    They go by the name of the phone, so two with the same name get only the text.
    """
    entity = er.async_get(hass).async_get(target)
    if entity is None or entity.platform != MOBILE_APP:
        return None
    names = {
        entry.entry_id: slugify(f"{MOBILE_APP}_{entry.data.get('device_name')}")
        for entry in hass.config_entries.async_entries(MOBILE_APP)
    }
    name = names.get(entity.config_entry_id or "")
    if name is None or list(names.values()).count(name) != 1:
        return None
    return name if hass.services.has_service("notify", name) else None


async def _async_send(
    hass: HomeAssistant, target: str, title: str, message: str, picture: str | None
) -> None:
    if picture and (action := _action_with_pictures(hass, target)):
        try:
            await hass.services.async_call(
                "notify",
                action,
                {"title": title, "message": message, "data": {"image": picture}},
                blocking=True,
            )
        except (HomeAssistantError, vol.Invalid) as err:
            LOGGER.warning("Could not send a picture to %s: %s", target, err)
        else:
            return
    try:
        await hass.services.async_call(
            "notify",
            "send_message",
            {"entity_id": target, "title": title, "message": message},
            blocking=True,
        )
    except (HomeAssistantError, vol.Invalid) as err:
        LOGGER.warning("Could not send a message to %s: %s", target, err)


def _until(start: datetime) -> str:
    """Return how long it takes, such as "15 minutes"."""
    minutes = max(1, round((start - dt_util.utcnow()).total_seconds() / 60))
    if minutes < 120:
        return f"{minutes} minute{'' if minutes == 1 else 's'}"
    hours = round(minutes / 60)
    return f"{hours} hours" if hours < 48 else f"{round(hours / 24)} days"


@callback
def async_send_check(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    ready: bool,
    problems: list[str],
    notes: list[str],
    show: tuple[str, datetime] | None,
) -> None:
    """Tell the result of the check before the show."""
    async_send(
        hass,
        entry,
        CONF_ALERT_READY if ready else CONF_ALERT_NOT_READY,
        "Ready for the show" if ready else "The show is not ready",
        [
            *problems,
            f"{show[0]} starts in {_until(show[1])}."
            if show
            else "Nothing is scheduled.",
            *(f"Good to know: {note}" for note in notes),
        ],
    )


def falcon_targets(entry: FppConfigEntry) -> list[str]:
    """Return who hears about Remote Falcon.

    Before someone chooses that, it is who hears about the show.
    """
    return entry.options.get(
        CONF_REMOTE_FALCON_NOTIFY, entry.options.get(CONF_NOTIFY, [])
    )


def falcon_alerts(entry: FppConfigEntry) -> dict[str, bool]:
    """Return which messages about Remote Falcon someone wants."""
    usual = {
        CONF_ALERT_REQUESTS: True,
        CONF_ALERT_REQUEST_PLAYS: False,
        # Until 0.34 these were a part of the problems of a show.
        CONF_ALERT_REMOTE_FALCON: entry.options.get(CONF_ALERT_PROBLEMS, True),
    }
    return {key: entry.options.get(key, value) for key, value in usual.items()}


@callback
def wants_falcon(entry: FppConfigEntry, alert: str) -> bool:
    """Return whether someone wants this kind of message about Remote Falcon."""
    return bool(falcon_targets(entry)) and falcon_alerts(entry)[alert]


@callback
def async_send_falcon(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    alert: str,
    title: str,
    lines: Sequence[str],
) -> None:
    """Send a message about Remote Falcon, if wanted."""
    if wants_falcon(entry, alert):
        async_send_to(hass, falcon_targets(entry), title, lines)


@callback
def async_send_song(
    hass: HomeAssistant, entry: FppConfigEntry, alert: str, title: str, text: str
) -> None:
    """Tell about a song that visitors chose, but not too often."""
    if not wants_falcon(entry, alert):
        return
    last = hass.data.setdefault(DATA_LAST_SONG, {})
    now, key = dt_util.utcnow(), f"{entry.entry_id} {alert}"
    pause = timedelta(
        minutes=entry.options.get(CONF_REQUEST_PAUSE, DEFAULT_REQUEST_PAUSE)
    )
    if (before := last.get(key)) and now - before < pause:
        return
    last[key] = now
    async_send_falcon(hass, entry, alert, title, [text])
