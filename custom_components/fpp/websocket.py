"""What the dashboard card asks for: the commands, and a form for each."""

from __future__ import annotations

import asyncio
from base64 import b64encode
from dataclasses import asdict
from typing import Any

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
    ConfigEntryState,
)
from homeassistant.const import STATE_UNKNOWN, Platform
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util
from homeassistant.util.uuid import random_uuid_hex
import voluptuous as vol

from .api import FppClient, FppError, default_argument
from .autoplay import (
    DATA_AUTOPLAYS,
    MOMENTS,
    TURNS,
    VOICE_MOMENTS,
    VOICE_TURNS,
    async_save_plan,
    async_save_voice_plan,
)
from .bitrate import DATA_BITRATES
from .boards import (
    Board as OtherBoard,
    FppBoards,
    async_board_receivers,
    async_boards as async_others,
    async_change_board,
    async_name,
    async_remove_board,
    board_identifier,
    board_receiver_outlets,
    maker_of,
)
from .changes import DATA_CHANGES
from .check import DATA_CHECKS
from .const import (
    CONF_ALERT_NOT_READY,
    CONF_ALERT_PROBLEMS,
    CONF_ALERT_READY,
    CONF_ALERT_UPDATES,
    CONF_ALWAYS_POWERED,
    CONF_BOARD_RECEIVERS,
    CONF_BOARDS,
    CONF_CHECK_MINUTES,
    CONF_DARK,
    CONF_DARK_BRIGHTNESS,
    CONF_DAYLIGHT,
    CONF_DAYLIGHT_SENSOR,
    CONF_LIGHT,
    CONF_LIGHT_BRIGHTNESS,
    CONF_LINK_BRIGHTNESS,
    CONF_LINK_VOLUME,
    CONF_NOTIFY,
    CONF_POWER_SWITCH,
    CONF_RECEIVER_POWER,
    CONF_THINGS,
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
    CONF_WLED,
    DAYLIGHT_OFF,
    DAYLIGHT_SENSOR,
    DAYLIGHT_SUN,
    DEFAULT_CHECK_MINUTES,
    DOMAIN,
    LINKS,
    LOGGER,
    MAX_BRIGHTNESS,
    MAX_CHECK_MINUTES,
    PLUGIN_ANNOUNCEMENTS,
    PLUGIN_PULSEMESH,
    PLUGIN_REMOTE_FALCON,
    PLUGIN_TAILSCALE,
)
from .coordinator import FppConfigEntry, find_device
from .daylight import DATA_DAYLIGHT
from .effects import async_choose_outlet, effects_of
from .entity import device_id
from .favorites import DATA_FAVORITES
from .history import DATA_HISTORIES
from .journal import BEFORE, DATA_JOURNALS, Happening, Journal
from .levels import DATA_LEVELS, DATA_VOLUMES
from .offers import BOARD, UNKNOWN, async_leave_out, async_offers
from .outlook import DATA_OUTLOOKS
from .pixels import DATA_PIXELS
from .plugins import (
    name_item,
    name_request,
    next_request,
    wants_tags,
)
from .power import (
    ALWAYS,
    DATA_POWER_UPS,
    POWER_DOMAINS,
    PowerUps,
    async_receivers,
    async_things,
    outlet_of,
)
from .psa import (
    AFTER_SONG,
    DATA_ANNOUNCERS,
    MOST as MOST_PSAS,
    NOW,
    async_save_psas,
)
from .relay import DATA_RELAY
from .report import DATA_REPORTS
from .setups import DATA_SETUPS
from .shutdown import DATA_SHUTDOWNS, controllers_on
from .skip import DATA_SKIPS
from .testing import PATTERNS
from .times import DATA_TIMES, MAX_MINUTES
from .usual import DATA_USUAL
from .versions import DATA_VERSIONS
from .voice import DATA_VOICES
from .wiring import DATA_WIRING
from .wled import WLED, Board, async_boards, async_enable_signal, is_wled

# Lists of other commands or conditions. FPP's own page is the place for those.
NESTED_TYPES = frozenset({"commandlist", "conditionlist"})
NUMBER_TYPES = frozenset({"int", "float", "range"})
PLAIN_TYPES = frozenset({"bool", "color", "date", "time"})


WITH_ICON = {
    "announcement_assistant": PLUGIN_ANNOUNCEMENTS,
    "pulsemesh": PLUGIN_PULSEMESH,
    "remote_falcon": PLUGIN_REMOTE_FALCON,
    "tailscale": PLUGIN_TAILSCALE,
}


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    """Register the commands."""
    websocket_api.async_register_command(hass, ws_commands)
    websocket_api.async_register_command(hass, ws_command_fields)
    websocket_api.async_register_command(hass, ws_queue)
    websocket_api.async_register_command(hass, ws_library)
    websocket_api.async_register_command(hass, ws_plugin_icon)
    websocket_api.async_register_command(hass, ws_logs)
    websocket_api.async_register_command(hass, ws_history)
    websocket_api.async_register_command(hass, ws_history_show)
    websocket_api.async_register_command(hass, ws_start_season)
    websocket_api.async_register_command(hass, ws_ports)
    websocket_api.async_register_command(hass, ws_ignore_warning)
    websocket_api.async_register_command(hass, ws_times)
    websocket_api.async_register_command(hass, ws_extend)
    websocket_api.async_register_command(hass, ws_skip)
    websocket_api.async_register_command(hass, ws_show_check)
    websocket_api.async_register_command(hass, ws_check_options)
    websocket_api.async_register_command(hass, ws_power)
    websocket_api.async_register_command(hass, ws_wled)
    websocket_api.async_register_command(hass, ws_board)
    websocket_api.async_register_command(hass, ws_pass_on)
    websocket_api.async_register_command(hass, ws_leave_song)
    websocket_api.async_register_command(hass, ws_test_group)
    websocket_api.async_register_command(hass, ws_accept)
    websocket_api.async_register_command(hass, ws_leave_out)
    websocket_api.async_register_command(hass, ws_choose_power)
    websocket_api.async_register_command(hass, ws_change_thing)
    websocket_api.async_register_command(hass, ws_shut_down)
    websocket_api.async_register_command(hass, ws_daylight)
    websocket_api.async_register_command(hass, ws_choose_daylight)
    websocket_api.async_register_command(hass, ws_link)
    websocket_api.async_register_command(hass, ws_weather)
    websocket_api.async_register_command(hass, ws_choose_weather)
    websocket_api.async_register_command(hass, ws_send_weather)
    websocket_api.async_register_command(hass, ws_wiring)
    websocket_api.async_register_command(hass, ws_turn)
    websocket_api.async_register_command(hass, ws_test)
    websocket_api.async_register_command(hass, ws_stop_tests)
    websocket_api.async_register_command(hass, ws_count)
    websocket_api.async_register_command(hass, ws_normal)
    websocket_api.async_register_command(hass, ws_usual)
    websocket_api.async_register_command(hass, ws_psa)
    websocket_api.async_register_command(hass, ws_psa_choose)
    websocket_api.async_register_command(hass, ws_psa_plan)
    websocket_api.async_register_command(hass, ws_psa_play)
    websocket_api.async_register_command(hass, ws_psa_cancel)
    websocket_api.async_register_command(hass, ws_announcement_plan)
    websocket_api.async_register_command(hass, ws_announcement_play)
    websocket_api.async_register_command(hass, ws_announcement_stop)
    websocket_api.async_register_command(hass, ws_report)


@callback
def _async_get_entry(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    loaded: bool = True,
) -> FppConfigEntry | None:
    """Return the controller of an entity, or answer that there is none."""
    entity_id = msg["entity_id"]
    if not connection.user.permissions.check_entity(entity_id, POLICY_CONTROL):
        raise Unauthorized(entity_id=entity_id)
    entity = er.async_get(hass).async_get(entity_id)
    if (
        entity
        and entity.platform == DOMAIN
        and entity.config_entry_id
        and (entry := hass.config_entries.async_get_entry(entity.config_entry_id))
        and (entry.state is ConfigEntryState.LOADED or not loaded)
    ):
        return entry
    connection.send_error(
        msg["id"], websocket_api.ERR_NOT_FOUND, "This controller is not loaded"
    )
    return None


def _no_file_twice(psas: list[dict[str, str]]) -> list[dict[str, str]]:
    if len({psa["file"] for psa in psas}) != len(psas):
        raise vol.Invalid("Each one only once")
    return psas


def _arguments(description: dict[str, Any]) -> list[dict[str, Any]]:
    return [arg for arg in description.get("args") or [] if isinstance(arg, dict)]


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/commands", vol.Required("entity_id"): cv.entity_id}
)
@callback
def ws_commands(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """List the commands that a form can cover."""
    if entry := _async_get_entry(hass, connection, msg):
        connection.send_result(
            msg["id"],
            [
                {"name": name, "description": command.get("description") or None}
                for name, command in sorted(
                    entry.runtime_data.system.data.commands.items(),
                    key=lambda item: item[0].casefold(),
                )
                if not any(
                    arg.get("type") in NESTED_TYPES for arg in _arguments(command)
                )
            ],
        )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/command_fields",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("command"): str,
        # What was chosen in a field that brings fields of its own
        vol.Optional("choice"): str,
    }
)
@websocket_api.async_response
async def ws_command_fields(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Describe the fields of a command, or those that a choice adds to it."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    data = entry.runtime_data
    if (command := data.system.data.commands.get(msg["command"])) is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "There is no such command"
        )
        return
    arguments = _arguments(command)
    if (choice := msg.get("choice")) is not None:
        parent = next((a for a in arguments if a.get("type") == "subcommand"), {})
        try:
            arguments = await data.client.get_choice_arguments(
                str(parent.get("contentListUrl") or ""), choice
            )
        except FppError as err:
            connection.send_error(
                msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err)
            )
            return
        # These are mostly looks, so take the first option like FPP's own page.
        # On or off for a GPIO pin, on the other hand, is for a person to say.
        for arg in arguments:
            if isinstance(arg.get("contents"), list) and "default" not in arg:
                arg["default"] = default_argument(arg)
    connection.send_result(msg["id"], await _async_fields(data.client, arguments))


async def _async_fields(
    client: FppClient, arguments: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Turn FPP's description of arguments into fields, in the same order."""
    urls = {url for arg in arguments if (url := arg.get("contentListUrl"))}

    async def choices(url: str) -> list[tuple[str, str]] | None:
        try:
            return await client.get_choices(url)
        except FppError as err:
            LOGGER.debug("Could not read the choices from %s: %s", url, err)
            return None

    found = dict(
        zip(urls, await asyncio.gather(*(choices(url) for url in urls)), strict=True)
    )
    return [_field(arg, found.get(arg.get("contentListUrl"))) for arg in arguments]


def _field(arg: dict[str, Any], listed: list[tuple[str, str]] | None) -> dict[str, Any]:
    kind = str(arg.get("type"))
    contents = arg.get("contents")
    options: list[tuple[str, str]] | None = None
    if isinstance(contents, dict):
        options = [(str(value), str(label)) for label, value in contents.items()]
    elif isinstance(contents, list):
        options = [(str(value), str(value)) for value in contents]
    if listed is not None:
        options = [*(options or []), *listed]

    if kind == "subcommand":
        shown = "choice"
    elif kind == "datalist" or (options is None and kind not in PLAIN_TYPES):
        shown = "number" if kind in NUMBER_TYPES else "text"
    elif options is not None:
        shown = "multiple" if kind == "multistring" else "select"
    else:
        shown = kind

    default = arg.get("default")
    if default is None and shown not in ("select", "multiple", "choice"):
        default = default_argument(arg)
    field = {
        "name": arg.get("name"),
        "label": arg.get("description") or arg.get("name"),
        "help": arg.get("help"),
        "type": shown,
        "default": default,
        "options": options,
        # FPP marks nearly everything as needed, so only this is reliable.
        "blank": bool(arg.get("optional") or arg.get("allowBlanks")),
        "min": arg.get("min"),
        "max": arg.get("max"),
        "step": "any" if kind == "float" else None,
        # Other fields that only count for some of the options
        "children": arg.get("children"),
    }
    return {key: value for key, value in field.items() if value is not None}


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/queue", vol.Required("entity_id"): cv.entity_id}
)
@callback
def ws_queue(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the running playlist, in the order it plays."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    songs = entry.runtime_data.songs
    status = entry.runtime_data.status.data
    if (queue := status.queue) is None:
        connection.send_result(msg["id"], None)
        return
    coming = set(queue.upcoming(status.repeat))
    request = next_request(entry)
    following = (
        name_request(entry, request) if request else name_item(entry, status.next_item)
    )
    names = [name_item(entry, item) for item in queue.items]
    connection.send_result(
        msg["id"],
        {
            "items": [
                {
                    "title": name.title,
                    "artist": name.artist,
                    "duration": item.duration,
                    "current": index == queue.position,
                    "coming": index in coming,
                }
                for index, (item, name) in enumerate(
                    zip(queue.items, names, strict=True)
                )
                if item.is_show and (not item.skipped or index == queue.position)
            ],
            "next": following.title if following else None,
            "next_artist": following.artist if following else None,
            "requested": request is not None and not request.by_owner,
            # Why there may be no next item
            "ending": status.ending,
            "shuffles": queue.shuffles and status.repeat and not queue.last_loop,
            "resumes": status.resumes,
            # Whether titles are still being looked up
            "pending": any(
                wants_tags(entry, item) and not songs.is_known(item.song)
                for item in queue.items
            ),
        },
    )


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/library", vol.Required("entity_id"): cv.entity_id}
)
@websocket_api.async_response
async def ws_library(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """List what can be started, with sizes and lengths as far as known."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    data = entry.runtime_data
    try:
        sizes = await data.client.get_playlist_sizes()
    except FppError as err:
        LOGGER.debug("Could not read the sizes of the playlists: %s", err)
        sizes = {}
    system = data.system.data
    connection.send_result(
        msg["id"],
        {
            "playlists": [
                {"name": name, "items": sizes.get(name)} for name in system.playlists
            ],
            "sequences": [
                {"name": name, "length": data.lengths.get(name)}
                for name in system.sequences
            ],
            "pending": not all(map(data.lengths.is_known, system.sequences)),
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/plugin_icon",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("plugin"): vol.In(WITH_ICON),
    }
)
@websocket_api.async_response
async def ws_plugin_icon(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the picture that a plugin on the controller brings along."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    try:
        icon = await entry.runtime_data.client.get_plugin_icon(WITH_ICON[msg["plugin"]])
    except FppError as err:
        connection.send_error(msg["id"], websocket_api.ERR_UNKNOWN_ERROR, str(err))
        return
    if icon is None:
        connection.send_result(msg["id"], None)
        return
    data, kind = icon
    connection.send_result(
        msg["id"], f"data:{kind};base64,{b64encode(data).decode('ascii')}"
    )


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/logs", vol.Required("entity_id"): cv.entity_id}
)
@callback
def ws_logs(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send what happened during the shows, and then what is new.

    This also works while the controllers are off.
    """
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    journals = hass.data[DATA_JOURNALS]

    @callback
    def send(
        journal: Journal, happenings: list[Happening], everything: bool = False
    ) -> None:
        connection.send_event(
            msg["id"],
            {
                "all": everything,
                # From here on, it belongs to the current or last show.
                "since": journal.started and journal.started - BEFORE,
                "events": [asdict(item) for item in happenings],
            },
        )

    connection.subscriptions[msg["id"]] = journals.async_listen(entry, send)
    connection.send_result(msg["id"])
    journal = journals.get(entry)
    send(journal, journal.happenings, True)


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/history", vol.Required("entity_id"): cv.entity_id}
)
@callback
def ws_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the shows of a player, and again when one changes.

    This also works while the controllers are off.
    """
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    hass.data[DATA_JOURNALS].async_settle(entry)
    histories = hass.data[DATA_HISTORIES]

    @callback
    def send() -> None:
        now = dt_util.utcnow().timestamp()
        connection.send_event(msg["id"], histories.get(entry).describe(now))

    connection.subscriptions[msg["id"]] = histories.async_listen(entry, send)
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/history/show",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("start"): vol.Coerce(float),
    }
)
@callback
def ws_history_show(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the songs and problems of one show."""
    if entry := _async_get_entry(hass, connection, msg, loaded=False):
        found = hass.data[DATA_HISTORIES].get(entry).details(msg["start"])
        connection.send_result(msg["id"], found)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/history/start_season",
        vol.Required("entity_id"): cv.entity_id,
    }
)
@websocket_api.require_admin
@callback
def ws_start_season(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Begin to count and to learn anew. Past shows stay in the list."""
    if entry := _async_get_entry(hass, connection, msg, loaded=False):
        hass.data[DATA_JOURNALS].async_settle(entry)
        histories = hass.data[DATA_HISTORIES]
        histories.get(entry).start_season(dt_util.utcnow().timestamp())
        histories.async_changed(entry)
        hass.data[DATA_FAVORITES].async_start_season(entry)
        hass.data[DATA_USUAL].async_start_season(entry)
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/ports", vol.Required("entity_id"): cv.entity_id}
)
@callback
def ws_ports(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """List the ports with what is plugged in there."""
    if entry := _async_get_entry(hass, connection, msg):
        connection.send_result(
            msg["id"],
            [
                {"name": port.name, "props": port.props, "pixels": port.pixels}
                for port in entry.runtime_data.system.data.test_ports
            ],
        )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/ignore_warning",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("warning"): str,
        vol.Required("ignore"): bool,
    }
)
@callback
def ws_ignore_warning(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Choose whether a warning of FPP counts as a problem."""
    if entry := _async_get_entry(hass, connection, msg):
        entry.runtime_data.status.async_ignore(msg["warning"], msg["ignore"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/times",
        vol.Required("entity_id"): cv.entity_id,
        # One that is left out stays as it is now.
        vol.Optional("start"): vol.All(vol.Coerce(float), vol.Range(0)),
        vol.Optional("end"): vol.All(vol.Coerce(float), vol.Range(0)),
        # Those on the card, which move if they run around the show.
        vol.Optional("automations", default=[]): [cv.entity_domain("automation")],
        # For all shows from now on. The card changes the automations itself, and
        # tells which of them have to run now.
        vol.Optional("lasting", default=False): bool,
        vol.Optional("catch_up", default=[]): [cv.entity_domain("automation")],
        # Without it, this only tells what would happen.
        vol.Optional("do", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_times(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change when the running or the next show starts and ends.

    This also works while the controllers are off.
    """
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    if msg["lasting"] and not connection.user.is_admin:
        raise Unauthorized
    for entity_id in (*msg["automations"], *msg["catch_up"]):
        if not connection.user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise Unauthorized(entity_id=entity_id)
    times = hass.data[DATA_TIMES]
    wanted = msg.get("start"), msg.get("end"), msg["automations"]
    if msg["do"]:
        await times.async_change(
            entry, *wanted, lasting=msg["lasting"], catch_up=msg["catch_up"]
        )
        connection.send_result(msg["id"])
    else:
        plan = await times.async_preview(entry, *wanted, msg["lasting"])
        connection.send_result(msg["id"], plan)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/extend",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("minutes"): vol.All(int, vol.Range(min=1, max=MAX_MINUTES)),
        vol.Optional("automations", default=[]): [cv.entity_domain("automation")],
    }
)
@websocket_api.async_response
async def ws_extend(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Let the running or the next show end later than now planned."""
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    for entity_id in msg["automations"]:
        if not connection.user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise Unauthorized(entity_id=entity_id)
    times = hass.data[DATA_TIMES]
    await times.async_extend(entry, msg["minutes"], msg["automations"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/skip",
        vol.Required("entity_id"): cv.entity_id,
        # Which show this is about, by its usual start
        vol.Optional("start"): vol.All(vol.Coerce(float), vol.Range(0)),
        # Those on the card, which do not run if they are for the show.
        vol.Optional("automations", default=[]): [cv.entity_domain("automation")],
        # Without it, this only tells what would not happen. False takes it back.
        vol.Optional("skip"): bool,
    }
)
@websocket_api.async_response
async def ws_skip(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Skip the next show, with everything that belongs to it.

    This also works while the controllers are off.
    """
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    automations = msg["automations"]
    for entity_id in automations:
        if not connection.user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise Unauthorized(entity_id=entity_id)
    skips = hass.data[DATA_SKIPS]
    if "skip" not in msg:
        connection.send_result(msg["id"], await skips.async_preview(entry, automations))
        return
    if msg["skip"]:
        await skips.async_skip(entry, automations, msg.get("start"))
    else:
        await skips.async_play_after_all(entry, msg.get("start"))
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/show_check", vol.Required("entity_id"): cv.entity_id}
)
@callback
def ws_show_check(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send what the sensor of the show check has.

    When Home Assistant starts while the controllers are off, there is no such
    sensor until they are on.
    """
    if entry := _async_get_entry(hass, connection, msg, loaded=False):
        checks = hass.data[DATA_CHECKS]
        connection.send_result(
            msg["id"],
            {
                "state": checks.get(entry).result or STATE_UNKNOWN,
                "attributes": checks.async_describe(entry),
            },
        )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/check_options",
        vol.Required("entity_id"): cv.entity_id,
        # Without it, this only tells how it is.
        vol.Optional("options"): {
            # 0 is for no check.
            vol.Required(CONF_CHECK_MINUTES): vol.All(
                int, vol.Range(min=0, max=MAX_CHECK_MINUTES)
            ),
            vol.Required(CONF_NOTIFY): [cv.entity_domain("notify")],
            vol.Required(CONF_ALERT_READY): bool,
            vol.Required(CONF_ALERT_NOT_READY): bool,
            vol.Optional(CONF_ALERT_PROBLEMS): bool,
            vol.Optional(CONF_ALERT_UPDATES): bool,
        },
    }
)
@callback
def ws_check_options(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tell or choose when to check before a show, and the messages to phones.

    This also works while the controllers are off.
    """
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    if options := msg.get("options"):
        if not connection.user.is_admin:
            raise Unauthorized
        hass.data[DATA_CHECKS].async_choose(entry, options)
    usual = {
        CONF_CHECK_MINUTES: DEFAULT_CHECK_MINUTES,
        CONF_NOTIFY: [],
        CONF_ALERT_READY: True,
        CONF_ALERT_NOT_READY: True,
        CONF_ALERT_PROBLEMS: True,
        CONF_ALERT_UPDATES: True,
    }
    connection.send_result(
        msg["id"],
        {key: entry.options.get(key, value) for key, value in usual.items()},
    )


def _controllers(hass: HomeAssistant) -> dict[str, FppConfigEntry]:
    """Return all controllers by their device."""
    return {
        device: entry
        for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False)
        if (device := device_id(hass, entry))
    }


def _describe_others(
    hass: HomeAssistant, entry: FppConfigEntry, power_ups: PowerUps
) -> list[dict[str, Any]]:
    """Return the boards of other makers, with what they told last."""
    loaded = entry.state is ConfigEntryState.LOADED
    boards = entry.runtime_data.boards if loaded else None
    known = boards.data if boards and boards.last_update_success else {}
    base = entry.unique_id or entry.entry_id
    registry = er.async_get(hass)
    found = []

    def entity(platform: Platform, board: OtherBoard, what: str) -> str | None:
        return registry.async_get_entity_id(
            platform, DOMAIN, f"{base}_board_{board.key}_{what}"
        )

    for board in async_others(entry):
        device = find_device(hass, entry, board_identifier(base, board.key))
        outlets = board_receiver_outlets(entry, board.key)
        about: dict[str, Any] = {
            **asdict(board),
            "device_id": device.id if device else None,
            "reset": entity(Platform.BUTTON, board, "reset_fuses"),
            "total": entity(Platform.SENSOR, board, "total_current"),
            "name": async_name(hass, entry, board),
            "on_since": (since := power_ups.since(board.outlet)) and since.isoformat(),
            "maker": (maker := maker_of(board.type_id)) and maker.name,
            "receivers": [
                {
                    "key": name,
                    "name": name,
                    "props": props,
                    "outlet": outlets.get(name),
                }
                for name, props in async_board_receivers(hass, entry, board).items()
            ],
            # What is plugged in where, also while it is off
            "groups": hass.data[DATA_SETUPS].async_groups(entry, board.key),
            "changes": hass.data[DATA_CHANGES].async_describe(entry, board.key),
            "now": None,
        }
        if reading := known.get(board.key):
            about["now"] = asdict(reading) | {
                "started": reading.started and reading.started.isoformat(),
                "too_hot": reading.too_hot,
                "milliamps": reading.milliamps,
                "ports": [
                    asdict(port)
                    | {
                        "name": port.name,
                        "group": port.group,
                        "entity": port.milliamps is not None
                        and entity(
                            Platform.SENSOR, board, f"port_{port.name.lower()}_current"
                        )
                        or None,
                    }
                    for port in reading.ports
                ],
            }
        found.append(about)
    return found


@websocket_api.websocket_command({vol.Required("type"): "fpp/power"})
@callback
def ws_power(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send what powers the controllers and what belongs to them.

    Also what the others know about one that is out of reach. And again after
    changes. This also works while the controllers are off.
    """
    shutdowns = hass.data[DATA_SHUTDOWNS]
    power_ups = hass.data[DATA_POWER_UPS]
    relay = hass.data[DATA_RELAY]
    versions = hass.data[DATA_VERSIONS]
    bitrates = hass.data[DATA_BITRATES]
    sent: dict[str, Any] | None = None

    @callback
    def send() -> None:
        nonlocal sent
        now = {
            device: {
                "outlet": outlet_of(entry),
                "on_since": (since := power_ups.since(outlet_of(entry)))
                and since.isoformat(),
                "shutdown": (progress := shutdowns.get(outlet_of(entry)))
                and asdict(progress),
                "receivers": [
                    {
                        "key": receiver.key,
                        "name": receiver.name,
                        "props": receiver.props,
                        "outlet": outlet_of(entry, receiver.key),
                    }
                    for receiver in async_receivers(hass, entry)
                ],
                "things": [asdict(thing) for thing in async_things(entry)],
                "effects": [
                    {
                        "key": effect.key,
                        "name": effect.name,
                        "kind": effect.kind,
                        "outlet": effect.outlet,
                    }
                    for effect in effects_of(entry)
                ],
                "boards": [
                    {
                        **asdict(board),
                        "on_since": (since := power_ups.since(board.outlet))
                        and since.isoformat(),
                    }
                    for board in async_boards(hass, entry)
                ],
                "others": _describe_others(hass, entry, power_ups),
                "updates": versions.async_describe(entry),
                # Whose MP3 files have a variable bitrate
                "songs": bitrates.async_variable(entry),
                "heard": (heard := relay.get(entry)) and heard.as_dict(),
                # So that every card shows new settings
                "changed": entry.modified_at.isoformat(),
            }
            for device, entry in _controllers(hass).items()
        }
        for device, entry in _controllers(hass).items():
            offers = async_offers(hass, entry)
            now[device] |= {
                "found": [
                    offer.as_dict()
                    for offer in offers
                    if offer.kind in (BOARD, UNKNOWN)
                ],
                # What gets the show, so ask whether to add it
                "waiting": [offer.as_dict() for offer in offers if offer.wanted],
            }
        if now != sent:
            sent = now
            connection.send_event(msg["id"], now)

    # The boards of each player that is loaded now
    boards: dict[str, tuple[FppBoards, CALLBACK_TYPE]] = {}

    @callback
    def follow_boards() -> None:
        now = {
            entry.entry_id: entry.runtime_data.boards
            for entry in _controllers(hass).values()
            if entry.state is ConfigEntryState.LOADED
        }
        for key, (old, stop) in list(boards.items()):
            if now.get(key) is not old:
                stop()
                del boards[key]
        for key, new in now.items():
            if key not in boards:
                boards[key] = (new, new.async_add_listener(send))

    @callback
    def changed(_: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == DOMAIN:
            follow_boards()
            send()
        elif entry.domain == WLED:
            send()  # A new one may be waiting to be added.

    stops = [
        async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, changed),
        hass.data[DATA_WIRING].async_listen(send),
        shutdowns.async_listen(send),
        power_ups.async_listen(send),
        relay.async_listen(send),
        versions.async_listen(send),
        bitrates.async_listen(send),
    ]

    @callback
    def stop() -> None:
        for each in (*stops, *(stop for _, stop in boards.values())):
            each()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    follow_boards()
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/power/choose",
        vol.Required("device_id"): str,
        # One of its receivers. Without it, this is about the controller itself.
        vol.Optional("receiver"): str,
        # A WLED board or one of another maker in the show of this player. With a
        # receiver as well, this is about that receiver of the board.
        vol.Exclusive("board", "what"): str,
        # A device such as a snow machine
        vol.Exclusive("effect", "what"): str,
        # None when nobody has to know
        vol.Required("outlet"): vol.Any(None, ALWAYS, cv.entity_domain(POWER_DOMAINS)),
    }
)
@websocket_api.require_admin
@callback
def ws_choose_power(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Choose the outlet of a controller, a receiver, a board or an effect."""
    entry = _controllers(hass).get(msg["device_id"])
    if entry and any(one.key == msg.get("effect") for one in effects_of(entry)):
        async_choose_outlet(hass, entry, msg["effect"], msg["outlet"])
        connection.send_result(msg["id"])
        return
    receiver, board = msg.get("receiver"), msg.get("board")
    boards = {item.device: item for item in async_boards(hass, entry)} if entry else {}
    others = {item.key: asdict(item) for item in async_others(entry)} if entry else {}
    known: set[str] = set()
    if entry and board is None:
        known = {item.key for item in async_receivers(hass, entry)}
    elif entry and board in others:
        known = set(async_board_receivers(hass, entry, OtherBoard(**others[board])))
    if (
        entry is None
        or "effect" in msg
        or (receiver is not None and receiver not in known)
        or (board is not None and board not in boards | others)
    ):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This is not there any more"
        )
        return
    outlet = msg["outlet"]
    new: dict[str, Any]
    if board in others and receiver is not None:
        chosen = board_receiver_outlets(entry, board) | {receiver: outlet}
        every = entry.options.get(CONF_BOARD_RECEIVERS, {}) | {
            board: {key: item for key, item in chosen.items() if item}
        }
        new = {CONF_BOARD_RECEIVERS: {key: item for key, item in every.items() if item}}
    elif board in others:
        others[board]["outlet"] = outlet
        new = {CONF_BOARDS: list(others.values())}
    elif board is not None:
        boards[board] = Board(board, outlet)
        new = {CONF_WLED: [asdict(item) for item in boards.values()]}
    elif receiver is None:
        new = {
            CONF_ALWAYS_POWERED: outlet == ALWAYS,
            CONF_POWER_SWITCH: None if outlet == ALWAYS else outlet,
        }
    else:
        receivers = entry.options.get(CONF_RECEIVER_POWER, {}) | {receiver: outlet}
        new = {
            CONF_RECEIVER_POWER: {key: item for key, item in receivers.items() if item}
        }
    options = {key: item for key, item in entry.options.items() if key not in new}
    options |= {key: item for key, item in new.items() if item}
    hass.config_entries.async_update_entry(entry, options=options)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/power/thing",
        vol.Required("device_id"): str,
        # Without it, this is a new one.
        vol.Optional("key"): str,
        # None takes it out.
        vol.Required("thing"): vol.Any(
            None,
            {
                vol.Required("name"): vol.All(str, vol.Strip, vol.Length(1, 60)),
                vol.Required("outlet"): vol.Any(None, cv.entity_domain(POWER_DOMAINS)),
                vol.Required("needed"): bool,
            },
        ),
    }
)
@websocket_api.require_admin
@callback
def ws_change_thing(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Add, change or remove something that only has an outlet."""
    entry = _controllers(hass).get(msg["device_id"])
    key, new = msg.get("key"), msg["thing"]
    things = (
        {thing.key: asdict(thing) for thing in async_things(entry)} if entry else {}
    )
    if entry is None or (key is not None and key not in things):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This is not there any more"
        )
        return
    if new is not None:
        key = key or random_uuid_hex()
        things[key] = {"key": key, **new}
    elif key:
        del things[key]
    options = {
        name: item for name, item in entry.options.items() if name != CONF_THINGS
    }
    if things:
        options[CONF_THINGS] = list(things.values())
    hass.config_entries.async_update_entry(entry, options=options)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/wled",
        vol.Required("device_id"): str,
        # The device of the board in Home Assistant's own integration
        vol.Required("board"): str,
        vol.Required("part_of_show"): bool,
    }
)
@websocket_api.require_admin
@callback
def ws_wled(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Add a WLED board to the show of a player, or take it out."""
    entry = _controllers(hass).get(msg["device_id"])
    device, wanted = msg["board"], msg["part_of_show"]
    if entry is None or (wanted and not is_wled(hass, device)):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This is not there any more"
        )
        return
    boards = {board.device: board for board in async_boards(hass, entry)}
    if wanted:
        boards.setdefault(device, Board(device))
        async_enable_signal(hass, device)
    else:
        boards.pop(device, None)
    options = {name: item for name, item in entry.options.items() if name != CONF_WLED}
    if boards:
        options[CONF_WLED] = [asdict(board) for board in boards.values()]
    options = async_leave_out(options, [device], not wanted)
    hass.config_entries.async_update_entry(entry, options=options)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/board",
        vol.Required("device_id"): str,
        # Where FPP found a new one, or the key of one in the show to take it out
        vol.Exclusive("address", "which"): str,
        vol.Exclusive("board", "which"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_board(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Add a controller of another maker to the show, or take it out."""
    entry = _controllers(hass).get(msg["device_id"])
    loaded = entry is not None and entry.state is ConfigEntryState.LOADED
    boards = {item.key: asdict(item) for item in async_others(entry)} if entry else {}
    offers = (
        {
            offer.address: offer
            for offer in async_offers(hass, entry)
            if offer.kind in (BOARD, UNKNOWN)
        }
        if entry
        else {}
    )
    new, old = offers.get(msg.get("address", "")), msg.get("board")
    if entry is None or not loaded or not (new or old in boards):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This is not there any more"
        )
        return
    if new and new.address:
        names, left_out = set(new.names), False
        boards[new.key] = asdict(
            OtherBoard(new.key, new.address, new.type_id, new.name, new.model)
        )
    else:
        # Do not ask about it again right away.
        gone = boards.pop(old)
        names, left_out = {gone["key"], gone["address"]}, True
        async_remove_board(hass, entry, gone["key"])
    options = async_leave_out(dict(entry.options), names, left_out)
    if gone_key := None if new else old:
        outlets = dict(options.pop(CONF_BOARD_RECEIVERS, {}))
        outlets.pop(gone_key, None)
        if outlets:
            options[CONF_BOARD_RECEIVERS] = outlets
    hass.config_entries.async_update_entry(entry, options=options)
    await async_change_board(hass, entry, list(boards.values()))
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/board/pass_on",
        vol.Required("device_id"): str,
        vol.Required("board"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_pass_on(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Have FPP pass on the questions to a controller of another maker."""
    entry = _controllers(hass).get(msg["device_id"])
    if (
        entry is None
        or entry.state is not ConfigEntryState.LOADED
        or msg["board"] not in {board.key for board in async_others(entry)}
    ):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This is not there any more"
        )
        return
    await entry.runtime_data.boards.async_pass_on(msg["board"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/song/leave",
        vol.Required("device_id"): str,
        vol.Required("name"): str,
    }
)
@websocket_api.require_admin
@callback
def ws_leave_song(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Do not tell again that a song has a variable bitrate."""
    if (entry := _controllers(hass).get(msg["device_id"])) is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This is not there any more"
        )
        return
    hass.data[DATA_BITRATES].async_leave(entry, msg["name"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/leave_out",
        vol.Required("device_id"): str,
        # One that is waiting for an answer
        vol.Required("key"): str,
    }
)
@websocket_api.require_admin
@callback
def ws_leave_out(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Do not ask again about a controller that is not part of the show."""
    entry = _controllers(hass).get(msg["device_id"])
    offers = async_offers(hass, entry) if entry else []
    offer = next((offer for offer in offers if offer.key == msg["key"]), None)
    if entry is None or offer is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This is not there any more"
        )
        return
    options = async_leave_out(dict(entry.options), offer.names, True)
    hass.config_entries.async_update_entry(entry, options=options)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/power/shut_down",
        vol.Required("outlet"): cv.entity_domain(POWER_DOMAINS),
        # Only forget why it did not work the last time.
        vol.Optional("dismiss", default=False): bool,
    }
)
@callback
def ws_shut_down(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Shut down the controllers on an outlet, and then turn it off.

    This takes a minute or so, and goes on when the card is closed.
    """
    outlet = msg["outlet"]
    entries = controllers_on(hass, outlet)
    registry = er.async_get(hass)
    players = [
        entity.entity_id
        for entry in entries
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if entity.domain == Platform.MEDIA_PLAYER
    ]
    for entity_id in (outlet, *players):
        if not connection.user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise Unauthorized(entity_id=entity_id)
    if not entries:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "No controller is on this outlet"
        )
        return
    shutdowns = hass.data[DATA_SHUTDOWNS]
    if msg["dismiss"]:
        shutdowns.async_dismiss(outlet)
    else:
        shutdowns.async_start(outlet, entries, connection.context(msg))
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/daylight", vol.Required("entity_id"): cv.entity_id}
)
@callback
def ws_daylight(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send how the brightness follows the daylight, and again after changes.

    This also works while the controllers are off.
    """
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    store = hass.data[DATA_DAYLIGHT]
    sent: dict[str, Any] | None = None

    @callback
    def send() -> None:
        nonlocal sent
        if (now := store.describe(entry)) != sent:
            sent = now
            connection.send_event(msg["id"], now)

    connection.subscriptions[msg["id"]] = store.async_listen(entry, send)
    connection.send_result(msg["id"])
    send()


_NUMBER = vol.Any(int, float)
_BRIGHTNESS = vol.All(int, vol.Range(min=1, max=MAX_BRIGHTNESS))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/daylight/choose",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("options"): vol.Any(
            {vol.Required(CONF_DAYLIGHT): DAYLIGHT_OFF},
            {
                vol.Required(CONF_DAYLIGHT): vol.In((DAYLIGHT_SUN, DAYLIGHT_SENSOR)),
                vol.Optional(CONF_DAYLIGHT_SENSOR): cv.entity_id,
                vol.Required(CONF_DARK): _NUMBER,
                vol.Required(CONF_DARK_BRIGHTNESS): _BRIGHTNESS,
                vol.Required(CONF_LIGHT): _NUMBER,
                vol.Required(CONF_LIGHT_BRIGHTNESS): _BRIGHTNESS,
            },
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_choose_daylight(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change the options from the card."""
    if entry := _async_get_entry(hass, connection, msg, loaded=False):
        await hass.data[DATA_DAYLIGHT].async_choose(entry, msg["options"])
        connection.send_result(msg["id"])


# Kept as text, like the options do
_TIME = vol.All(cv.time, vol.Coerce(str))
_LINK = vol.In(LINKS)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/link",
        vol.Required("entity_id"): cv.entity_id,
        # Without it, this only tells how it is.
        vol.Optional("options"): {
            vol.Optional(CONF_LINK_BRIGHTNESS): _LINK,
            vol.Optional(CONF_LINK_VOLUME): _LINK,
        },
    }
)
@callback
def ws_link(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tell or choose how the levels of all controllers go together."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    if options := msg.get("options"):
        if not connection.user.is_admin:
            raise Unauthorized
        hass.config_entries.async_update_entry(entry, options=entry.options | options)
        # The levels of all are entities, which come and go with this.
        hass.config_entries.async_schedule_reload(entry.entry_id)
    connection.send_result(
        msg["id"],
        {
            store.quantity.option: {
                "mode": store.mode(entry),
                "count": store.count(entry),
            }
            for store in (hass.data[DATA_LEVELS], hass.data[DATA_VOLUMES])
        },
    )


_CHANCE = vol.All(int, vol.Range(min=1, max=100))


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/weather", vol.Required("entity_id"): cv.entity_id}
)
@websocket_api.async_response
async def ws_weather(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the weather alerts and what is coming, and again after changes.

    This also works while the controllers are off.
    """
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    outlooks = hass.data[DATA_OUTLOOKS]
    sent: dict[str, Any] | None = None

    @callback
    def send() -> None:
        nonlocal sent
        if (now := outlooks.describe(entry)) != sent:
            sent = now
            connection.send_event(msg["id"], now)

    connection.subscriptions[msg["id"]] = outlooks.async_listen(entry, send)
    connection.send_result(msg["id"])
    send()
    await outlooks.async_refresh()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/weather/choose",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("options"): vol.Any(
            {vol.Required(CONF_WEATHER): False},
            {
                vol.Required(CONF_WEATHER): True,
                vol.Required(CONF_WEATHER_SOURCES): [cv.entity_id],
                vol.Required(CONF_WEATHER_NOTIFY): [cv.entity_id],
                vol.Required(CONF_WEATHER_RAIN): bool,
                vol.Required(CONF_WEATHER_RAIN_CHANCE): _CHANCE,
                vol.Required(CONF_WEATHER_SNOW): bool,
                vol.Required(CONF_WEATHER_SNOW_CHANCE): _CHANCE,
                vol.Required(CONF_WEATHER_WIND): bool,
                vol.Required(CONF_WEATHER_WIND_SPEED): vol.All(
                    _NUMBER, vol.Range(min=1, max=500)
                ),
                vol.Required(CONF_WEATHER_QUIET): bool,
                vol.Required(CONF_WEATHER_QUIET_FROM): _TIME,
                vol.Required(CONF_WEATHER_QUIET_UNTIL): _TIME,
            },
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_choose_weather(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change the weather alerts from the card."""
    if entry := _async_get_entry(hass, connection, msg, loaded=False):
        await hass.data[DATA_OUTLOOKS].async_choose(entry, msg["options"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/weather/send", vol.Required("entity_id"): cv.entity_id}
)
@websocket_api.require_admin
@callback
def ws_send_weather(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send what is coming to the phones now."""
    if entry := _async_get_entry(hass, connection, msg, loaded=False):
        hass.data[DATA_OUTLOOKS].async_send_now(entry)
        connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "fpp/wiring"})
@callback
def ws_wiring(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send what is plugged in where on all controllers, and again when it changes.

    Controllers that are off are part of it, as they were the last time.
    """
    store = hass.data[DATA_WIRING]
    pixels = hass.data[DATA_PIXELS]
    usual = hass.data[DATA_USUAL]
    registry = er.async_get(hass)

    def describe(entry: FppConfigEntry) -> dict[str, Any]:
        loaded = entry.state is ConfigEntryState.LOADED
        return store.async_describe(entry) | {
            "count": pixels.async_describe(entry, loaded),
            # How many percent less than usual ports draw
            "low": usual.low(entry),
        }

    def may_see(entry: FppConfigEntry) -> bool:
        return any(
            connection.user.permissions.check_entity(entity.entity_id, POLICY_READ)
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        )

    @callback
    def send() -> None:
        connection.send_event(
            msg["id"],
            [
                describe(entry)
                for entry in hass.config_entries.async_entries(
                    DOMAIN, include_ignore=False, include_disabled=False
                )
                if may_see(entry)
            ],
        )

    connection.subscriptions[msg["id"]] = store.async_listen(send)
    connection.send_result(msg["id"])
    send()


@callback
def _async_get_controller(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> FppConfigEntry | None:
    """Return a controller that this person may control, or answer why not."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
    ):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This controller is not loaded"
        )
        return None
    _check_control(hass, connection, entry)
    return entry


@callback
def _check_control(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    entry: FppConfigEntry,
) -> None:
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if not connection.user.permissions.check_entity(
            entity.entity_id, POLICY_CONTROL
        ):
            raise Unauthorized(entity_id=entity.entity_id)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/wiring/turn",
        vol.Required("entry_id"): str,
        vol.Required("port"): str,
        # Its position on the port. Without it, this is about the whole port.
        vol.Optional("prop"): vol.Any(None, cv.positive_int),
        vol.Required("on"): bool,
    }
)
@websocket_api.async_response
async def ws_turn(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Turn a port or prop off, or on again."""
    if entry := _async_get_controller(hass, connection, msg):
        await hass.data[DATA_WIRING].async_turn(
            entry, msg["port"], msg.get("prop"), msg["on"]
        )
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/wiring/test",
        vol.Required("entry_id"): str,
        # None are all lights of the controller.
        vol.Required("ports"): [str],
        vol.Optional("prop"): vol.Any(None, cv.positive_int),
        vol.Required("pattern"): vol.In(list(PATTERNS)),
        vol.Required("brightness"): vol.All(int, vol.Range(min=1, max=100)),
    }
)
@websocket_api.async_response
async def ws_test(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Test ports, one prop, or a whole controller."""
    if entry := _async_get_controller(hass, connection, msg):
        await hass.data[DATA_WIRING].async_test(
            entry, msg["ports"], msg.get("prop"), msg["pattern"], msg["brightness"]
        )
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/wiring/test_group",
        vol.Required("group"): str,
        vol.Required("pattern"): vol.In(list(PATTERNS)),
        vol.Required("brightness"): vol.All(int, vol.Range(min=1, max=100)),
    }
)
@websocket_api.async_response
async def ws_test_group(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Test a group of props from xLights, wherever they are plugged in."""
    entries = [
        entry
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
        if entry.runtime_data.status.answers and entry.runtime_data.status.data.running
    ]
    for entry in entries:
        _check_control(hass, connection, entry)
    await hass.data[DATA_WIRING].async_test_group(
        entries, msg["group"], msg["pattern"], msg["brightness"]
    )
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/wiring/accept",
        vol.Required("device_id"): str,
        # A controller of another maker, or else the one with FPP itself
        vol.Optional("board", default=""): str,
    }
)
@callback
def ws_accept(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Take a changed setup of the ports for done."""
    if (entry := _controllers(hass).get(msg["device_id"])) is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This is not there any more"
        )
        return
    _check_control(hass, connection, entry)
    hass.data[DATA_CHANGES].async_accept(entry, msg["board"])
    hass.data[DATA_WIRING].async_tell()
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "fpp/wiring/stop"})
@websocket_api.async_response
async def ws_stop_tests(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Stop the tests on all controllers."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        _check_control(hass, connection, entry)
    await hass.data[DATA_WIRING].async_stop_tests()
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/wiring/count", vol.Required("entry_id"): str}
)
@websocket_api.async_response
async def ws_count(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Start to count the pixels that respond."""
    if entry := _async_get_controller(hass, connection, msg):
        await hass.data[DATA_PIXELS].async_count(entry)
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/wiring/normal",
        vol.Required("entry_id"): str,
        vol.Required("port"): str,
        vol.Required("normal"): bool,
    }
)
@callback
def ws_normal(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Take the last count of a port as normal, or no longer."""
    if entry := _async_get_controller(hass, connection, msg):
        hass.data[DATA_PIXELS].async_set_normal(entry, msg["port"], msg["normal"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/wiring/usual",
        vol.Required("entry_id"): str,
        vol.Required("port"): str,
    }
)
@callback
def ws_usual(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Take what a port draws from now on for the usual."""
    if entry := _async_get_controller(hass, connection, msg):
        hass.data[DATA_USUAL].async_reset(entry, msg["port"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "fpp/psa", vol.Required("entity_id"): cv.entity_id}
)
@callback
def ws_psa(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the PSAs of a player and what they do, and again when that changes.

    This also works while the controllers are off.
    """
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    announcers, voices = hass.data[DATA_ANNOUNCERS], hass.data[DATA_VOICES]
    autoplay = hass.data[DATA_AUTOPLAYS].get(entry)
    sent: dict[str, Any] | None = None
    stop_player: CALLBACK_TYPE | None = None

    @callback
    def send() -> None:
        nonlocal sent
        new = announcers.async_describe(entry)
        new["voice"] = voices.async_describe(entry)
        new["plan"] = autoplay.async_describe(entry)
        if new != sent:
            sent = new
            connection.send_event(msg["id"], new)

    @callback
    def follow() -> None:
        nonlocal stop_player
        if stop_player:
            stop_player()
        stop_player = None
        if entry.state is ConfigEntryState.LOADED:
            data = entry.runtime_data
            stop_status = data.status.async_add_listener(send)
            stop_system = data.system.async_add_listener(send)
            stop_plugins = data.plugins.async_add_listener(send)

            @callback
            def stop_all() -> None:
                stop_status()
                stop_system()
                stop_plugins()

            stop_player = stop_all

    @callback
    def changed(_: ConfigEntryChange, other: ConfigEntry) -> None:
        if other.entry_id == entry.entry_id:
            follow()
            send()

    stops = [
        async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, changed),
        announcers.get(entry).async_listen(send),
        voices.get(entry).async_listen(send),
    ]

    @callback
    def stop() -> None:
        for each in stops:
            each()
        if stop_player:
            stop_player()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    follow()
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/psa/choose",
        vol.Required("entity_id"): cv.entity_id,
        # All of them, in the order of the card
        vol.Required("psas"): vol.All(
            [
                {
                    vol.Required("file"): vol.All(str, vol.Length(1, 255)),
                    vol.Required("name"): vol.All(str, vol.Strip, vol.Length(1, 100)),
                }
            ],
            vol.Length(max=MOST_PSAS),
            _no_file_twice,
        ),
    }
)
@websocket_api.require_admin
@callback
def ws_psa_choose(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Choose which sequences and playlists are PSAs, and what to call them."""
    if not (entry := _async_get_entry(hass, connection, msg, loaded=False)):
        return
    async_save_psas(hass, entry, msg["psas"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/psa/plan",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("turns"): vol.Any(None, TURNS),
        vol.Required("moments"): MOMENTS,
    }
)
@websocket_api.require_admin
@callback
def ws_psa_plan(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Choose which PSAs play by themselves, and when."""
    if entry := _async_get_entry(hass, connection, msg, loaded=False):
        async_save_plan(hass, entry, msg["turns"], msg["moments"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/psa/play",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("file"): str,
        vol.Required("when"): vol.In([AFTER_SONG, NOW]),
    }
)
@websocket_api.async_response
async def ws_psa_play(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Play a PSA after the current song, or right now."""
    if entry := _async_get_entry(hass, connection, msg):
        await hass.data[DATA_ANNOUNCERS].get(entry).async_play(msg["file"], msg["when"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/psa/cancel",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("file"): str,
    }
)
@callback
def ws_psa_cancel(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Take a PSA back that waits."""
    if entry := _async_get_entry(hass, connection, msg, loaded=False):
        done = hass.data[DATA_ANNOUNCERS].get(entry).async_cancel(msg["file"])
        connection.send_result(msg["id"], {"done": done})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/announcement/plan",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("turns"): vol.Any(None, VOICE_TURNS),
        vol.Required("moments"): VOICE_MOMENTS,
    }
)
@websocket_api.require_admin
@callback
def ws_announcement_plan(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Choose which announcements play over the music by themselves, and when."""
    if entry := _async_get_entry(hass, connection, msg, loaded=False):
        async_save_voice_plan(hass, entry, msg["turns"], msg["moments"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/announcement/play",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("slot"): vol.All(int, vol.Range(min=0)),
    }
)
@websocket_api.async_response
async def ws_announcement_play(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Play an announcement over the music."""
    if entry := _async_get_entry(hass, connection, msg):
        await hass.data[DATA_VOICES].get(entry).async_play_slot(msg["slot"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/announcement/stop",
        vol.Required("entity_id"): cv.entity_id,
    }
)
@websocket_api.async_response
async def ws_announcement_stop(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Stop the announcement that plays over the music."""
    if entry := _async_get_entry(hass, connection, msg):
        await hass.data[DATA_VOICES].get(entry).async_stop()
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/report",
        vol.Optional("told", default=""): vol.All(str, vol.Length(max=5000)),
        # What the card knows: its version, its blocks, and what went wrong in it
        vol.Optional("card", default={}): vol.Schema(
            {
                vol.Optional("version"): str,
                vol.Optional("browser"): vol.All(str, vol.Length(max=300)),
                vol.Optional("width"): vol.Coerce(int),
                vol.Optional("blocks"): vol.All([str], vol.Length(max=50)),
                vol.Optional("errors"): vol.All([str], vol.Length(max=20)),
            }
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_report(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Make a file for a problem report."""
    made = await hass.data[DATA_REPORTS].async_make(hass, msg["told"], msg["card"])
    connection.send_result(msg["id"], made)
