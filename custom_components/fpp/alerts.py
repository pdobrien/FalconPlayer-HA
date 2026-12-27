"""Messages to the phones that someone chose in the options."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
import voluptuous as vol

from .const import (
    CONF_ALERT_NOT_READY,
    CONF_ALERT_READY,
    CONF_ALERT_REQUESTS,
    CONF_NOTIFY,
    CONF_REQUEST_PAUSE,
    DEFAULT_REQUEST_PAUSE,
    DOMAIN,
    LOGGER,
)

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry

# A message with more lines than this is no fun on a phone.
MAX_LINES = 8

# When each player last told about a request. Kept when an entry reloads.
DATA_LAST_REQUEST: HassKey[dict[str, datetime]] = HassKey(f"{DOMAIN}_last_request")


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
    hass: HomeAssistant, targets: Sequence[str], title: str, lines: Sequence[str]
) -> None:
    """Send a message."""
    if (more := len(lines) - MAX_LINES) > 0:
        lines = [*lines[:MAX_LINES], f"And {more} more"]
    message = "\n".join(lines)
    for target in targets:
        hass.async_create_task(
            _async_send(hass, target, title, message), f"fpp message to {target}"
        )


async def _async_send(
    hass: HomeAssistant, target: str, title: str, message: str
) -> None:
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


@callback
def async_send_request(
    hass: HomeAssistant, entry: FppConfigEntry, song: dict[str, Any], playing: bool
) -> None:
    """Tell which song visitors chose, but not too often."""
    if not wants(entry, CONF_ALERT_REQUESTS):
        return
    last = hass.data.setdefault(DATA_LAST_REQUEST, {})
    now = dt_util.utcnow()
    pause = timedelta(
        minutes=entry.options.get(CONF_REQUEST_PAUSE, DEFAULT_REQUEST_PAUSE)
    )
    if (before := last.get(entry.entry_id)) and now - before < pause:
        return
    last[entry.entry_id] = now
    text = song["title"]
    if song["artist"]:
        text += f" by {song['artist']}"
    if playing:
        text += " is about to play"
    title = "Voted for by visitors" if song["voted"] else "Song request"
    async_send(hass, entry, CONF_ALERT_REQUESTS, title, [text])
