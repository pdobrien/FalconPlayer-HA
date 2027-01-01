"""PSAs that play by themselves: in turn after so many songs, or at certain moments.

This only decides when. Lining them up, and getting along with the songs of visitors,
is the same as after a tap. So each one shows on the card before it plays, and a tap
takes it back.

Everything goes by the songs that FPP really plays. A PSA that someone else starts
counts as well: then the next one takes as long as after one of ours.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.weather import (
    ATTR_WEATHER_WIND_GUST_SPEED,
    ATTR_WEATHER_WIND_SPEED,
    DOMAIN as WEATHER_DOMAIN,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_ON
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
import voluptuous as vol

from .api import FppStatus
from .const import (
    CONF_PSA_MOMENTS,
    CONF_PSA_TURNS,
    DOMAIN,
    LOGGER,
    STATE_PAUSED,
    STATE_PLAYING,
)
from .coordinator import FppConfigEntry
from .psa import (
    AFTER_SONG,
    BETWEEN,
    DATA_ANNOUNCERS,
    NOW,
    Announcer,
    playing_psa,
    psas_of,
)

SONGS, MINUTES = "songs", "minutes"
BEFORE_END, AT_TIME, WHEN = "end", "time", "entity"

MOST_MOMENTS = 20
ON_OR_OFF = ("binary_sensor", "input_boolean")
NUMBERS = ("sensor", "input_number", "number", WEATHER_DOMAIN)

TICK = timedelta(seconds=15)
# FPP is idle for a moment between two playlists.
OVER = 60
# So much too early is better than a song too late.
EARLY = 60
# A time that passed while nothing could play
LATE = 15 * 60
# The end of the show can move by some seconds without being another one.
SAME = 120
# After this long without a sign of it, a show is another one.
OTHER_SHOW = 30 * 60

_FILE = vol.All(str, vol.Length(1, 255))
TURNS = vol.Schema(
    {
        vol.Required("every"): vol.All(int, vol.Range(min=1, max=240)),
        vol.Required("unit"): vol.In([SONGS, MINUTES]),
        vol.Required("files"): vol.All(
            [_FILE], vol.Length(min=1, max=50), vol.Unique()
        ),
    }
)


def _complete(moment: dict[str, Any]) -> dict[str, Any]:
    """Check that a moment has what it goes by."""
    needed = {BEFORE_END: "minutes", AT_TIME: "time", WHEN: "entity"}[moment["when"]]
    if needed not in moment:
        raise vol.Invalid(f"{needed} is missing")
    if moment["when"] == WHEN:
        domain = moment["entity"].partition(".")[0]
        if (domain in NUMBERS) is not ("above" in moment):
            raise vol.Invalid("above is for numbers, and only for these")
    return moment


MOMENT = vol.All(
    {
        vol.Required("key"): vol.All(str, vol.Length(1, 40)),
        vol.Required("file"): _FILE,
        vol.Required("when"): vol.In([BEFORE_END, AT_TIME, WHEN]),
        vol.Optional("minutes"): vol.All(int, vol.Range(min=1, max=240)),
        vol.Optional("time"): vol.Match(r"^([01]\d|2[0-3]):[0-5]\d$"),
        vol.Optional("entity"): cv.entity_domain([*ON_OR_OFF, *NUMBERS]),
        vol.Optional("above"): vol.Coerce(float),
        # Not again for so many minutes, or 0 for once in a show
        vol.Optional("pause", default=15): vol.All(int, vol.Range(min=0, max=240)),
        # Interrupt the song
        vol.Optional("now", default=False): bool,
    },
    _complete,
)
MOMENTS = vol.All([MOMENT], vol.Length(max=MOST_MOMENTS))


def turns_of(entry: FppConfigEntry) -> dict[str, Any] | None:
    """Return what plays in turn, without what is no PSA any more."""
    turns, known = entry.options.get(CONF_PSA_TURNS), psas_of(entry)
    files = [file for file in turns["files"] if file in known] if turns else []
    return {**turns, "files": files} if turns and files else None


def moments_of(entry: FppConfigEntry) -> list[dict[str, Any]]:
    """Return what plays at a certain moment."""
    known = psas_of(entry)
    return [
        moment
        for moment in entry.options.get(CONF_PSA_MOMENTS, [])
        if moment["file"] in known
    ]


@callback
def async_save_plan(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    turns: dict[str, Any] | None,
    moments: list[dict[str, Any]],
) -> None:
    """Remember what plays by itself."""
    options = dict(entry.options) | {CONF_PSA_TURNS: turns, CONF_PSA_MOMENTS: moments}
    hass.config_entries.async_update_entry(
        entry,
        options={
            key: value
            for key, value in options.items()
            if value or key not in (CONF_PSA_TURNS, CONF_PSA_MOMENTS)
        },
    )
    if entry.state is ConfigEntryState.LOADED:
        entry.runtime_data.status.async_update_listeners()


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def is_so(state: State | None, above: float | None) -> bool:
    """Return whether an entity is on, or above a number."""
    if state is None:
        return False
    if above is None:
        return state.state == STATE_ON
    if state.domain == WEATHER_DOMAIN:
        # Gusts are what matters, but not every weather service has them.
        names = (ATTR_WEATHER_WIND_GUST_SPEED, ATTR_WEATHER_WIND_SPEED)
        values = [_number(state.attributes.get(name)) for name in names]
    else:
        values = [_number(state.state)]
    return any(value is not None and value > above for value in values)


def is_show(status: FppStatus) -> bool:
    """Return whether a show plays, and not just a sequence that someone tries."""
    if status.state != STATE_PLAYING or status.testing or status.ending:
        return False
    if status.resumes:
        return True  # Something that was put in between, such as a visitor's song
    several = (status.playlist_count or 0) > 1 or status.repeat
    return several and not (status.playlist or "").endswith(".fseq")


class Autoplay:
    """Plays the PSAs of one player by themselves."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._entry: FppConfigEntry | None = None
        # Since when the show goes on, and since when nothing plays
        self._since: float | None = None
        self._idle: float | None = None
        # The songs since the last PSA, and when that was
        self._songs = 0
        self._last: float | None = None
        self._item: str | None = None
        # Which one played last, to go on with the next one the next time
        self._file: str | None = None
        # When each moment was there, and since when its time is known
        self._done: dict[str, float] = {}
        self._known: dict[tuple[str, str], float] = {}
        # When the player last told something
        self._seen: float | None = None
        # Remote Falcon lines up PSAs by itself. Then ours do not take turns.
        self._falcon = False

    @property
    def _announcer(self) -> Announcer:
        assert self._entry is not None
        return self._hass.data[DATA_ANNOUNCERS].get(self._entry)

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Look at each change of the player, and now and then."""
        self._entry = entry
        watched: set[str] = set()
        stop_watching: CALLBACK_TYPE | None = None

        @callback
        def sensed(_: Event[Any]) -> None:
            self._look()

        @callback
        def watch() -> None:
            nonlocal watched, stop_watching
            moments, now = moments_of(entry), dt_util.utcnow().timestamp()
            self._known = {
                name: self._known.get(name, now)
                for name in ((one["key"], one.get("time", "")) for one in moments)
            }
            wanted = {one["entity"] for one in moments if one["when"] == WHEN}
            if wanted == watched:
                return
            watched = wanted
            if stop_watching:
                stop_watching()
            stop_watching = (
                async_track_state_change_event(self._hass, wanted, sensed)
                if wanted
                else None
            )

        @callback
        def look(_: datetime | None = None) -> None:
            watch()
            self._look()

        removers = [
            entry.runtime_data.status.async_add_listener(look),
            async_track_time_interval(self._hass, look, TICK),
        ]
        look()

        @callback
        def stop() -> None:
            for remove in removers:
                remove()
            if stop_watching:
                stop_watching()
            self._entry = None

        return stop

    @callback
    def _look(self) -> None:
        entry = self._entry
        if entry is None or not entry.runtime_data.status.answers:
            return
        status, now = entry.runtime_data.status.data, dt_util.utcnow().timestamp()
        # Many controllers lose their power after the show, and never tell its end.
        if self._seen is not None and now - self._seen > OTHER_SHOW:
            self._over()
        self._seen = now
        if status.state not in (STATE_PLAYING, STATE_PAUSED):
            self._idle = self._idle or now
            if self._since is not None and now - self._idle >= OVER:
                self._over()
            return
        self._idle = None
        self._count(entry, status, now)
        if not is_show(status):
            return
        if self._since is None:
            self._since = now
        moments, turns = moments_of(entry), turns_of(entry)
        due = [moment for moment in moments if self._is_due(moment, status, now)]
        for moment in due:
            self._play(moment["file"], NOW if moment["now"] else AFTER_SONG)
        if not due and turns and self._is_turn(turns, entry, status, now):
            self._play(self._next(turns), AFTER_SONG)
            # Also when someone takes it back. Then it is the turn of the next one.
            self._file = self._next(turns)
            self._songs, self._last = 0, now

    @callback
    def _over(self) -> None:
        """Begin anew with the next show."""
        self._since = self._idle = self._last = self._item = None
        self._songs, self._falcon = 0, False
        self._done.clear()
        self._tell()

    def _count(self, entry: FppConfigEntry, status: FppStatus, now: float) -> None:
        file = status.sequence or status.song
        if playing_psa(entry, status):
            if self._item is not None or self._last is None:
                # What it interrupted counts as the first song afterwards.
                self._item = None
                self._songs = 0
                self._tell()
            self._last = now
        elif file and file != BETWEEN and file != self._item:
            self._item = file
            self._songs += 1
            self._tell()
        show = entry.runtime_data.show
        if show and show.data and show.last_update_success and show.data.lines_up_psa:
            self._falcon = True

    def _next(self, turns: dict[str, Any]) -> str:
        files: list[str] = turns["files"]
        if self._file not in files:
            return files[0]
        return files[(files.index(self._file) + 1) % len(files)]

    def _ends_first(self, status: FppStatus, now: float) -> bool:
        """Return whether the show ends before the next song would begin."""
        return (
            status.show_end is not None
            and now + (status.remaining or 0) >= status.show_end.timestamp()
        )

    def _is_turn(
        self,
        turns: dict[str, Any],
        entry: FppConfigEntry,
        status: FppStatus,
        now: float,
    ) -> bool:
        if (
            self._falcon
            or self._announcer.waiting
            or playing_psa(entry, status)
            or self._ends_first(status, now)
        ):
            return False
        if turns["unit"] == SONGS:
            return self._songs >= turns["every"]
        since = self._last or self._since or now
        # It plays at the end of this song.
        return now + (status.remaining or 0) - since >= turns["every"] * 60

    def _is_due(self, moment: dict[str, Any], status: FppStatus, now: float) -> bool:
        key, done = moment["key"], self._done.get(moment["key"])
        if not moment["now"] and self._ends_first(status, now):
            return False
        if moment["when"] == WHEN:
            if not is_so(self._hass.states.get(moment["entity"]), moment.get("above")):
                return False
            if done is not None and (
                not moment["pause"] or now - done < moment["pause"] * 60
            ):
                return False
            self._done[key] = now
            return True
        if moment["when"] == BEFORE_END:
            if status.show_end is None:
                return False
            until = status.show_end.timestamp()
            at = until - moment["minutes"] * 60
        else:
            hour, minute = map(int, moment["time"].split(":"))
            local = dt_util.now().replace(
                hour=hour, minute=minute, second=0, microsecond=0
            )
            at = local.timestamp()
            until = at + LATE
            # What passed before this was known does not count.
            if at < self._known[key, moment["time"]]:
                return False
        if now >= until or now + (status.remaining or 0) < at - EARLY:
            return False
        if done is not None and abs(done - at) < SAME:
            return False
        self._done[key] = at
        return True

    @callback
    def _play(self, file: str, when: str) -> None:
        entry = self._entry
        assert entry is not None

        async def play() -> None:
            try:
                await self._announcer.async_play_by_itself(file, when)
            except HomeAssistantError as err:
                LOGGER.warning(
                    "Could not play %s by itself on %s: %s", file, entry.title, err
                )

        entry.async_create_background_task(
            self._hass, play(), f"fpp autoplay {entry.title}"
        )

    @callback
    def _tell(self) -> None:
        if self._entry:
            self._announcer.async_tell()

    @callback
    def async_describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return what plays by itself, and when the next turn is."""
        turns, left, at = turns_of(entry), None, None
        loaded = entry.state is ConfigEntryState.LOADED
        status = entry.runtime_data.status if loaded else None
        if (
            turns
            and self._since is not None
            and status
            and status.last_update_success
            and is_show(status.data)
        ):
            if turns["unit"] == SONGS:
                left = max(turns["every"] - self._songs, 0)
            else:
                at = (self._last or self._since) + turns["every"] * 60
        return {
            "turns": turns,
            "moments": moments_of(entry),
            "next": self._next(turns) if turns else None,
            # The songs after this one, or the time, until the next turn
            "left": left,
            "at": at,
            "falcon": self._falcon,
        }


class Autoplays:
    """One for each player. They go on when its settings change."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._known: dict[str, Autoplay] = {}

    @callback
    def get(self, entry: FppConfigEntry) -> Autoplay:
        """Return the one of a player."""
        return self._known.setdefault(entry.entry_id, Autoplay(self._hass))

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a player that was removed."""
        self._known.pop(entry.entry_id, None)


DATA_AUTOPLAYS: HassKey[Autoplays] = HassKey(f"{DOMAIN}_autoplays")
