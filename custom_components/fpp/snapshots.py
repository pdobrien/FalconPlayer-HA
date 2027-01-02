"""Pictures of cameras for messages, taken when something happened.

The apps of Home Assistant get a picture from here when the message arrives, signed in
like with everything else. So it shows what the camera saw at that moment, and not
what it sees when someone looks. The last ones are kept in memory, and nowhere else.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from secrets import token_urlsafe

from aiohttp import web
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components.http import KEY_HASS, KEY_HASS_USER, HomeAssistantView
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, LOGGER

ADDRESS = "/api/fpp/snapshot/{key}.jpg"
# A message must not wait for a slow camera for longer.
PATIENCE = 6
WIDTH, HEIGHT = 1280, 720
# How many are kept, and for how long
MOST = 20
KEPT = timedelta(hours=12)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """What a camera saw."""

    camera: str
    at: datetime
    content: bytes
    content_type: str


DATA_SNAPSHOTS: HassKey[dict[str, Snapshot]] = HassKey(f"{DOMAIN}_snapshots")


@callback
def async_setup_snapshots(hass: HomeAssistant) -> None:
    """Prepare the place for the pictures."""
    hass.data[DATA_SNAPSHOTS] = {}
    hass.http.register_view(SnapshotView())


async def async_take(hass: HomeAssistant, camera: str) -> str | None:
    """Take a picture, and return its address for the apps of Home Assistant."""
    state = hass.states.get(camera)
    if state is None or state.state == STATE_UNAVAILABLE:
        LOGGER.warning("A message has no picture: the camera is not available")
        return None
    # It is loaded when there is a camera, and some installations have none.
    from homeassistant.components.camera import async_get_image

    try:
        async with asyncio.timeout(PATIENCE):
            image = await async_get_image(
                hass, camera, timeout=PATIENCE, width=WIDTH, height=HEIGHT
            )
    except (HomeAssistantError, TimeoutError) as err:
        LOGGER.warning("A message has no picture: %s", err or "it took too long")
        return None
    known, now = hass.data[DATA_SNAPSHOTS], dt_util.utcnow()
    for key in list(known):
        if len(known) >= MOST or now - known[key].at > KEPT:
            del known[key]
    key = token_urlsafe(16)
    known[key] = Snapshot(camera, now, image.content, image.content_type)
    return ADDRESS.format(key=key)


class SnapshotView(HomeAssistantView):
    """Gives a picture to people who may see the camera."""

    url = ADDRESS
    name = "api:fpp:snapshot"

    async def get(self, request: web.Request, key: str) -> web.Response:
        """Return one."""
        snapshot = request.app[KEY_HASS].data[DATA_SNAPSHOTS].get(key)
        if snapshot is None:
            raise web.HTTPNotFound
        user = request[KEY_HASS_USER]
        if not user.permissions.check_entity(snapshot.camera, POLICY_READ):
            raise web.HTTPForbidden
        return web.Response(
            body=snapshot.content,
            content_type=snapshot.content_type,
            headers={"Cache-Control": "private, max-age=3600"},
        )
