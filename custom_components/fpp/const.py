"""Constants for the Falcon Player (FPP) integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "fpp"
LOGGER = logging.getLogger(__package__)

PLATFORMS: Final = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CALENDAR,
    Platform.EVENT,
    Platform.LIGHT,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.UPDATE,
]

DEFAULT_USERNAME: Final = "admin"

CONF_ALERT_NOT_READY: Final = "alert_not_ready"
CONF_ALERT_PROBLEMS: Final = "alert_problems"
CONF_ALERT_READY: Final = "alert_ready"
CONF_ALERT_REQUESTS: Final = "alert_requests"
CONF_ALERT_REQUEST_PLAYS: Final = "alert_request_plays"
CONF_ALERT_REMOTE_FALCON: Final = "alert_remote_falcon"
CONF_ALERT_UPDATES: Final = "alert_updates"
CONF_ALWAYS_POWERED: Final = "always_powered"
CONF_BOARDS: Final = "boards"
CONF_BOARD_RECEIVERS: Final = "board_receiver_power"
CONF_CHECK_MINUTES: Final = "check_minutes"
CONF_DARK: Final = "daylight_dark"
CONF_DARK_BRIGHTNESS: Final = "daylight_dark_brightness"
CONF_DAYLIGHT: Final = "daylight"
CONF_DAYLIGHT_SENSOR: Final = "daylight_sensor"
CONF_LEFT_OUT: Final = "left_out"
CONF_LATER_AUTOMATIONS: Final = "later_automations"
CONF_LIGHT: Final = "daylight_light"
CONF_LIGHT_BRIGHTNESS: Final = "daylight_light_brightness"
CONF_LINK_BRIGHTNESS: Final = "link_brightness"
CONF_LINK_VOLUME: Final = "link_volume"
CONF_NOTIFY: Final = "notify"
CONF_POWER_SWITCH: Final = "power_switch"
CONF_RECEIVER_POWER: Final = "receiver_power"
CONF_THINGS: Final = "things"
# How long a controller may take to start after its outlet went on
START_TIME: Final = timedelta(minutes=5)
STILL_STARTING: Final = " is still starting"
CONF_EFFECTS: Final = "effects"
# Models that look like a device, and that someone said no to
CONF_EFFECTS_LEFT_OUT: Final = "effects_left_out"
CONF_PSAS: Final = "psas"
# Those that someone took out, so that Remote Falcon does not bring them back
CONF_PSAS_LEFT_OUT: Final = "psas_left_out"
# Those that play by themselves: in turn, and at certain moments
CONF_PSA_MOMENTS: Final = "psa_moments"
CONF_PSA_TURNS: Final = "psa_turns"
# The same for what plays over the music
CONF_VOICE_MOMENTS: Final = "voice_moments"
CONF_VOICE_TURNS: Final = "voice_turns"
CONF_REQUEST_PAUSE: Final = "request_pause"
CONF_WEATHER: Final = "weather"
CONF_WLED: Final = "wled"
CONF_WEATHER_NOTIFY: Final = "weather_notify"
CONF_WEATHER_QUIET: Final = "weather_quiet"
CONF_WEATHER_QUIET_FROM: Final = "weather_quiet_from"
CONF_WEATHER_QUIET_UNTIL: Final = "weather_quiet_until"
CONF_WEATHER_RAIN: Final = "weather_rain"
CONF_WEATHER_RAIN_CHANCE: Final = "weather_rain_chance"
CONF_WEATHER_SNOW: Final = "weather_snow"
CONF_WEATHER_SNOW_CHANCE: Final = "weather_snow_chance"
CONF_WEATHER_SOURCES: Final = "weather_sources"
CONF_WEATHER_WIND: Final = "weather_wind"
CONF_WEATHER_WIND_SPEED: Final = "weather_wind_speed"
CONF_IGNORED_WARNINGS: Final = "ignored_warnings"
CONF_MODEL_LIGHTS: Final = "model_lights"
CONF_MQTT_TOPIC: Final = "mqtt_topic"
CONF_SONG_NAMES: Final = "song_names"
CONF_USE_MQTT: Final = "use_mqtt"
# Who hears about Remote Falcon. Until someone chooses, the same as for the show.
CONF_REMOTE_FALCON_NOTIFY: Final = "remote_falcon_notify"
CONF_REMOTE_FALCON_TOKEN: Final = "remote_falcon_token"
CONF_REMOTE_FALCON_SECRET: Final = "remote_falcon_secret"

DEFAULT_CHECK_MINUTES: Final = 30
MAX_CHECK_MINUTES: Final = 240
DEFAULT_REQUEST_PAUSE: Final = 10

DEFAULT_SCAN_INTERVAL: Final = 10
MIN_SCAN_INTERVAL: Final = 2
MAX_SCAN_INTERVAL: Final = 300

SYSTEM_SCAN_INTERVAL: Final = timedelta(seconds=60)
# How often to read the current of the ports during a light test
TEST_SCAN_INTERVAL: Final = timedelta(seconds=2)

# Fired with the result of a check before a show
EVENT_SHOW_CHECK: Final = f"{DOMAIN}_show_check"
# Fired when something goes wrong during a show, and when it is solved
EVENT_SHOW_PROBLEM: Final = f"{DOMAIN}_show_problem"
# Fired when rain, snow or wind is on its way
EVENT_WEATHER_ALERT: Final = f"{DOMAIN}_weather_alert"

# How well the Wi-Fi of a controller works, in the words that FPP uses
WIFI_EXCELLENT: Final = "excellent"
WIFI_GOOD: Final = "good"
WIFI_FAIR: Final = "fair"
WIFI_WEAK: Final = "weak"
WIFI_QUALITIES: Final = [WIFI_EXCELLENT, WIFI_GOOD, WIFI_FAIR, WIFI_WEAK]

# FPP publishes under <prefix>/falcon/player/<HostName>/...
MQTT_BASE: Final = "falcon/player"

# Older versions may work, but nobody looks at them any more.
OLDEST_FPP: Final = (9, 5)

# MultiSync type ids 0x01-0x7F are real FPP instances. Everything above is
# third-party hardware (Falcon, WLED, ESPixelStick, ...) without FPP's API.
FPP_TYPE_IDS: Final = range(0x01, 0x80)
# Boards that not every version of FPP has a name for
NEWER_BOARDS: Final = {
    0x88: "Falcon F16v4",
    0x89: "Falcon F48v4",
    0x8A: "Falcon F16v5",
    0x8B: "Falcon F48v5",
    0x8C: "Falcon F32v5",
    0xA0: "Genius Pixel 16",
    0xA1: "Genius Pixel 8",
    0xA2: "Genius Long Range",
    0xA3: "Genius PRO 16",
    0xA4: "Genius PRO 32",
    0xA5: "LOR AURORA CORE 16",
    0xA6: "YPS VIVID 8",
    0xA7: "Genius PIXEL LINK 4",
    0xAF: "Genius Controller",
    0xC4: "Baldrick",
    0xFA: "Twinkly",
}

MODE_REMOTE: Final = "remote"
MODES: Final = ["player", "remote", "bridge"]

STATE_IDLE: Final = "idle"
STATE_PLAYING: Final = "playing"
STATE_PAUSED: Final = "paused"
STATE_STOPPING: Final = "stopping_gracefully"
STATE_STOPPING_LOOP: Final = "stopping_after_loop"
STATE_STOPPING_NOW: Final = "stopping_now"
STATE_TESTING: Final = "testing"
STATE_PLAYING_MEDIA: Final = "playing_media"
STATE_PLAYING_BACKGROUND: Final = "playing_background"
STATE_NOT_RUNNING: Final = "not_running"

STATES: Final = [
    STATE_IDLE,
    STATE_PLAYING,
    STATE_PAUSED,
    STATE_STOPPING,
    STATE_STOPPING_LOOP,
    STATE_STOPPING_NOW,
    STATE_TESTING,
    STATE_PLAYING_MEDIA,
    STATE_PLAYING_BACKGROUND,
    STATE_NOT_RUNNING,
]

# Where the titles and artists of songs come from first
NAMES_REMOTE_FALCON: Final = "remote_falcon"
NAMES_TAGS: Final = "tags"
NAMES_FILE: Final = "file"

# How the levels of a player and its remotes go together
LINK_OFF: Final = "off"
LINK_RELATIVE: Final = "relative"  # the differences stay
LINK_ABSOLUTE: Final = "absolute"  # all the same
LINKS: Final = [LINK_OFF, LINK_RELATIVE, LINK_ABSOLUTE]

DAYLIGHT_OFF: Final = "off"
DAYLIGHT_SENSOR: Final = "sensor"
DAYLIGHT_SUN: Final = "sun"

ACTIVE_STATES: Final = frozenset(
    {
        STATE_PLAYING,
        STATE_STOPPING,
        STATE_STOPPING_LOOP,
        STATE_STOPPING_NOW,
        STATE_PLAYING_MEDIA,
        STATE_PLAYING_BACKGROUND,
    }
)

CMD_START: Final = "Start Playlist"
CMD_START_AT: Final = "Start Playlist At Item"
CMD_INSERT_NEXT: Final = "Insert Playlist After Current"
CMD_INSERT_NOW: Final = "Insert Playlist Immediate"
# Of the plugin Announcement Assistant
CMD_ANNOUNCE: Final = "Announcement Assistant - Play"
# Of FPP 10, for one of the things that make a sound
CMD_STOP_SLOT: Final = "Stop Media Slot"
CMD_STOP: Final = "Stop Now"
CMD_STOP_GRACEFULLY: Final = "Stop Gracefully"
CMD_PAUSE: Final = "Pause Playlist"
CMD_RESUME: Final = "Resume Playlist"
CMD_NEXT: Final = "Next Playlist Item"
CMD_PREV: Final = "Prev Playlist Item"
CMD_VOLUME: Final = "Volume Set"
CMD_REPEAT: Final = "Set Playlist Repeat"
CMD_PRESET: Final = "Trigger Command Preset"
# Our own command presets, which are for FPP and not for people
OUR_PRESET: Final = "Home Assistant: "
OUR_PRESET_ENDS: Final = (" stops", " follows the show")
CMD_PRESET_LATER: Final = "Trigger Command Preset In Future"
CMD_NEXT_SCHEDULED: Final = "Start Next Scheduled Item"
CMD_EXTEND: Final = "Extend Schedule"
CMD_TEST_START: Final = "Test Start"
CMD_TEST_STOP: Final = "Test Stop"
CMD_ALL_OFF: Final = "All Lights Off"
CMD_SHUTDOWN: Final = "Shutdown"
CMD_PORT: Final = "Set Port Status"
CMD_COUNT_PIXELS: Final = "Check Pixel Count"
CMD_BRIGHTNESS: Final = "Brightness"  # from the fpp-brightness plugin
MAX_BRIGHTNESS: Final = 200
# Its newer versions can leave channels alone, such as those that move a head.
CMD_DO_NOT_DIM: Final = "Brightness Exclude Add"
CMD_DIM: Final = "Brightness Exclude Remove"
CMD_MODEL_FILL: Final = "Overlay Model Fill"
CMD_MODEL_CLEAR: Final = "Overlay Model Clear"
CMD_MODEL_STATE: Final = "Overlay Model State"
CMD_MODEL_EFFECT: Final = "Overlay Model Effect"
CMD_VIEWER_CONTROL_ON: Final = "Remote Falcon - Turn Viewer Control On"
CMD_VIEWER_CONTROL_OFF: Final = "Remote Falcon - Turn Viewer Control Off"
EFFECT_STOP: Final = "Stop Effects"

# These turn a player into a remote and back, which takes a show apart.
MODE_COMMANDS: Final = frozenset({"Switch To Player Mode", "Switch To Remote Mode"})

# How FPP names the plugins
PLUGIN_REMOTE_FALCON: Final = "remote-falcon"
PLUGIN_PULSEMESH: Final = "fpp-PulseMesh"
PLUGIN_TAILSCALE: Final = "fpp-tailscale"
PLUGIN_ANNOUNCEMENTS: Final = "fpp-AnnouncementAssistant"
PULSEMESH_PORT: Final = 8089
REMOTE_FALCON_URL: Final = "https://remotefalcon.com/remote-falcon-external-api"
