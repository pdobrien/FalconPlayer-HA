"""PSAs that play by themselves: in turn after so many songs, or at certain moments.

Also the announcements of Announcement Assistant, which play over the music. They
have turns and moments of their own, further down.

This only decides when. Lining them up, and getting along with the songs of visitors,
is the same as after a tap. So each one shows on the card before it plays, and a tap
takes it back.

Everything goes by the songs that FPP really plays. A PSA that someone else starts
counts as well: then the next one takes as long as after one of ours.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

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
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
import voluptuous as vol

from .alerts import async_send_to
from .api import FppStatus
from .const import (
    CONF_NOTIFY,
    CONF_PSA_MOMENTS,
    CONF_PSA_TURNS,
    CONF_VOICE_MOMENTS,
    CONF_VOICE_TURNS,
    DOMAIN,
    LOGGER,
    STATE_PAUSED,
    STATE_PLAYING,
    STATE_STOPPING,
    STATE_STOPPING_LOOP,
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
from .snapshots import async_take
from .voice import DATA_VOICES, FADES, UNKNOWN_LENGTH, Voice

if TYPE_CHECKING:
    from .plugins import Announcement, AnnouncementAssistant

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
# FPP does not wait for the end of the song.
STOPS_AT_ONCE = 1
# The end of the show can move by some seconds without being another one.
SAME = 120
# After this long without a sign of it, a show is another one.
OTHER_SHOW = 30 * 60

# Over the music: how long the music plays as usual between two of them
REST = 20
# How much of a song people hear first, when nothing is in a hurry
FIRST = 20
# When something happens, people hear about it within this time, or not at all.
FRESH = 2 * 60
# How long before the end of the last song it has to be over
SPARE = 8
# After so long, another song is the last one.
LAST = 10 * 60

_FILE = vol.All(str, vol.Length(1, 255))
_EVERY = {
    vol.Required("every"): vol.All(int, vol.Range(min=1, max=240)),
    vol.Required("unit"): vol.In([SONGS, MINUTES]),
}
TURNS = vol.Schema(
    {
        **_EVERY,
        vol.Required("files"): vol.All(
            [_FILE], vol.Length(min=1, max=50), vol.Unique()
        ),
    }
)
# A recording in one of the places of the plugin, and what it is called there. If one
# of them changes, the other one still tells which one someone wanted.
_SPOKEN = {
    vol.Required("file"): _FILE,
    vol.Required("name"): vol.All(str, vol.Length(1, 255)),
}


def _each_once(spoken: list[dict[str, str]]) -> list[dict[str, str]]:
    if len({one["file"] for one in spoken}) != len(spoken):
        raise vol.Invalid("Each one only once")
    return spoken


VOICE_TURNS = vol.Schema(
    {
        **_EVERY,
        vol.Required("announcements"): vol.All(
            [_SPOKEN], vol.Length(min=1, max=50), _each_once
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
    elif moment.get("alert"):
        raise vol.Invalid("alert is only for when something happens")
    return moment


_AT = {
    vol.Required("key"): vol.All(str, vol.Length(1, 40)),
    vol.Required("when"): vol.In([BEFORE_END, AT_TIME, WHEN]),
    vol.Optional("time"): vol.Match(r"^([01]\d|2[0-3]):[0-5]\d$"),
    vol.Optional("entity"): cv.entity_domain([*ON_OR_OFF, *NUMBERS]),
    vol.Optional("above"): vol.Coerce(float),
    # For how many seconds it has to be so
    vol.Optional("lasts"): vol.All(int, vol.Range(min=1, max=3600)),
    # Not again for so many minutes, or 0 for once in a show
    vol.Optional("pause", default=15): vol.All(int, vol.Range(min=0, max=240)),
    # Send a message right away, with what a camera sees
    vol.Optional("alert"): bool,
    vol.Optional("camera"): cv.entity_domain("camera"),
}
MOMENT = vol.All(
    {
        **_AT,
        vol.Required("file"): _FILE,
        vol.Optional("minutes"): vol.All(int, vol.Range(min=1, max=240)),
        # Interrupt the song
        vol.Optional("now", default=False): bool,
    },
    _complete,
)
MOMENTS = vol.All([MOMENT], vol.Length(max=MOST_MOMENTS))
VOICE_MOMENT = vol.All(
    {
        **_AT,
        **_SPOKEN,
        # 0 for the last song
        vol.Optional("minutes"): vol.All(int, vol.Range(min=0, max=240)),
    },
    _complete,
)
VOICE_MOMENTS = vol.All([VOICE_MOMENT], vol.Length(max=MOST_MOMENTS))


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


def voice_turns_of(entry: FppConfigEntry) -> dict[str, Any] | None:
    """Return which announcements take turns over the music."""
    return entry.options.get(CONF_VOICE_TURNS)


def voice_moments_of(entry: FppConfigEntry) -> list[dict[str, Any]]:
    """Return which announcements play over the music at a certain moment."""
    moments: list[dict[str, Any]] = entry.options.get(CONF_VOICE_MOMENTS, [])
    return moments


def _voice_key(moment: dict[str, Any]) -> str:
    return f"voice {moment['key']}"


def _all_moments(entry: FppConfigEntry) -> dict[str, dict[str, Any]]:
    return {
        **{moment["key"]: moment for moment in moments_of(entry)},
        **{_voice_key(moment): moment for moment in voice_moments_of(entry)},
    }


@callback
def async_save_plan(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    turns: dict[str, Any] | None,
    moments: list[dict[str, Any]],
) -> None:
    """Remember what plays by itself."""
    _save(hass, entry, {CONF_PSA_TURNS: turns, CONF_PSA_MOMENTS: moments})


@callback
def async_save_voice_plan(
    hass: HomeAssistant,
    entry: FppConfigEntry,
    turns: dict[str, Any] | None,
    moments: list[dict[str, Any]],
) -> None:
    """Remember what plays over the music by itself."""
    _save(hass, entry, {CONF_VOICE_TURNS: turns, CONF_VOICE_MOMENTS: moments})


def _save(hass: HomeAssistant, entry: FppConfigEntry, new: dict[str, Any]) -> None:
    options = {
        key: value
        for key, value in (dict(entry.options) | new).items()
        if value or key not in new
    }
    hass.config_entries.async_update_entry(entry, options=options)
    if entry.state is ConfigEntryState.LOADED:
        entry.runtime_data.status.async_update_listeners()


def find_announcement(
    plugin: AnnouncementAssistant | None, wanted: dict[str, Any]
) -> Announcement | None:
    """Return the announcement that someone meant, if it is still there."""
    known = plugin.announcements if plugin else ()
    name = wanted["name"].casefold()
    return next(
        (one for one in known if one.file == wanted["file"]),
        next((one for one in known if one.name.casefold() == name), None),
    )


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


def is_last_song(status: FppStatus) -> bool:
    """Return whether the show ends after this song.

    FPP only says that it stops when the time for the end is there, which can be in
    the middle of the last song or before it.
    """
    if status.testing:
        return False
    return status.state == STATE_STOPPING or (
        status.state == STATE_PLAYING and status.ending
    )


def is_show(status: FppStatus) -> bool:
    """Return whether a show plays, and not just a sequence that someone tries."""
    if status.state != STATE_PLAYING or status.testing or status.ending:
        return False
    if status.resumes:
        return True  # Something that was put in between, such as a visitor's song
    several = (status.playlist_count or 0) > 1 or status.repeat
    return several and not (status.playlist or "").endswith(".fseq")


def _seconds(one: Announcement | None) -> float:
    """Return how long the music is quiet for an announcement."""
    return (one and one.length or UNKNOWN_LENGTH) + FADES


@dataclass(frozen=True, slots=True)
class _Line:
    """Something to say over the music as soon as that is possible."""

    wanted: dict[str, Any]
    until: float
    # Whether to wait for a good place
    patient: bool = True


class Autoplay:
    """Plays the PSAs and announcements of one player by themselves."""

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
        # When each one played the last time, whoever or whatever wanted that
        self._played: dict[str, float] = {}
        self._known: dict[tuple[str, str], float] = {}
        # When the player last told something
        self._seen: float | None = None
        # Remote Falcon lines up PSAs by itself. Then ours do not take turns.
        self._falcon = False
        # Since when a number is above its limit, by the moment
        self._above: dict[str, float] = {}
        self._timer: tuple[float, CALLBACK_TYPE] | None = None
        # Where the player was in the show, and when it said so
        self._place: tuple[tuple[Any, ...], float] | None = None
        # Over the music: what waits, what someone hears now, and the turns
        self._lines: list[_Line] = []
        self._saying = False
        self._quiet: float | None = None
        self._spoken_songs = 0
        self._spoken: float | None = None
        self._spoken_last: dict[str, Any] | None = None

    @property
    def _announcer(self) -> Announcer:
        assert self._entry is not None
        return self._hass.data[DATA_ANNOUNCERS].get(self._entry)

    @property
    def _voice(self) -> Voice:
        assert self._entry is not None
        return self._hass.data[DATA_VOICES].get(self._entry)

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
            moments, now = _all_moments(entry), dt_util.utcnow().timestamp()
            self._known = {
                name: self._known.get(name, now)
                for name in ((key, one.get("time", "")) for key, one in moments.items())
            }
            wanted = {one["entity"] for one in moments.values() if one["when"] == WHEN}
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

        @callback
        def heard() -> None:
            """Notice each announcement over the music, whoever started it."""
            now = dt_util.utcnow().timestamp()
            self._quiet = None if self._voice.speaking else now
            if speaking := self._voice.speaking:
                self._spoken_songs, self._spoken = 0, now
                self._played[speaking.file] = now
            self._look()

        removers = [
            self._voice.async_listen(heard),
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
            self._stop_timer()
            self._lines.clear()
            self._saying = False
            self._entry = None

        return stop

    @callback
    def _look_in(self, seconds: float) -> None:
        """Look again at a certain time, if that is not too late for another reason."""
        at = dt_util.utcnow().timestamp() + max(seconds, 1)
        if self._timer and self._timer[0] <= at:
            return
        self._stop_timer()

        @callback
        def look(_: datetime) -> None:
            self._timer = None
            self._look()

        self._timer = at, async_call_later(self._hass, max(seconds, 1), look)

    @callback
    def _stop_timer(self) -> None:
        if self._timer:
            self._timer[1]()
            self._timer = None

    @callback
    def _look(self) -> None:
        entry = self._entry
        if entry is None:
            return
        status, now = entry.runtime_data.status.data, dt_util.utcnow().timestamp()
        self._follow_numbers(entry, now)
        if not entry.runtime_data.status.answers:
            return
        # The same answer can come twice, for example when a setting changes.
        place = (status.sequence, status.song, status.elapsed, status.remaining)
        if self._place is None or self._place[0] != place:
            self._place = place, now
        # Many controllers lose their power after the show, and never tell its end.
        if self._seen is not None and now - self._seen > OTHER_SHOW:
            self._over()
        self._seen = now
        if status.state in (STATE_STOPPING, STATE_STOPPING_LOOP):
            self._idle = None
            if self._since is not None and not status.testing:
                self._look_over_music(entry, status, now)
            return
        if status.state not in (STATE_PLAYING, STATE_PAUSED):
            self._idle = self._idle or now
            if self._since is not None and now - self._idle >= OVER:
                self._over()
            return
        self._idle = None
        self._count(entry, status, now)
        shows = is_show(status)
        if shows and self._since is None:
            self._since = now
        if shows or (self._since is not None and is_last_song(status)):
            self._look_over_music(entry, status, now)
        if not shows:
            return
        moments, turns = moments_of(entry), turns_of(entry)
        due = [
            moment
            for moment in moments
            if (moment["now"] or not self._ends_first(status, now))
            and self._is_due(moment["key"], moment, status, now)
        ]
        for moment in due:
            self._play(moment["file"], NOW if moment["now"] else AFTER_SONG)
            self._alert(
                moment,
                psas_of(entry)[moment["file"]],
                "right now" if moment["now"] else "after this song",
            )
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
        self._spoken_songs, self._spoken = 0, None
        self._lines.clear()
        self._done.clear()
        self._tell()

    def _count(self, entry: FppConfigEntry, status: FppStatus, now: float) -> None:
        file = status.sequence or status.song
        if psa := playing_psa(entry, status):
            self._played[psa] = now
            if self._item is not None or self._last is None:
                # What it interrupted counts as the first song afterwards.
                self._item = None
                self._songs = 0
                self._tell()
            self._last = now
        elif file and file != BETWEEN and file != self._item:
            self._item = file
            self._songs += 1
            self._spoken_songs += 1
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

    @callback
    def _follow_numbers(self, entry: FppConfigEntry, now: float) -> None:
        """Remember since when numbers are above their limits, also without a show."""
        for key, moment in _all_moments(entry).items():
            if "above" not in moment:
                continue
            if is_so(self._hass.states.get(moment["entity"]), moment["above"]):
                self._above.setdefault(key, now)
            else:
                self._above.pop(key, None)

    def _is_so(self, key: str, moment: dict[str, Any], now: float) -> bool:
        """Return whether something is so, and for long enough."""
        state = self._hass.states.get(moment["entity"])
        if state is None or not is_so(state, moment.get("above")):
            return False
        since = self._above.get(key, now)
        if "above" not in moment:
            since = state.last_changed.timestamp()
        if (left := since + moment.get("lasts", 0) - now) > 0:
            self._look_in(left)
            return False
        return True

    def _is_due(
        self,
        key: str,
        moment: dict[str, Any],
        status: FppStatus,
        now: float,
        over_music: bool = False,
    ) -> bool:
        """Return whether it is time, and remember that."""
        done = self._done.get(key)
        if moment["when"] == WHEN:
            if not self._is_so(key, moment, now):
                return False
            # Several sensors may want the same one, and people may have heard it after
            # a tap. All of that counts, so that nobody hears it too often.
            last = max(done or 0, self._played.get(moment["file"], 0))
            if (done and not moment["pause"]) or now - last < moment["pause"] * 60:
                return False
            self._done[key] = self._played[moment["file"]] = now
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
        # A PSA plays at the end of this song, the others at once.
        plays = now if over_music else now + (status.remaining or 0) + EARLY
        if now >= until or plays < at:
            if over_music and 0 < at - now < TICK.total_seconds():
                self._look_in(at - now)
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
    def _alert(self, moment: dict[str, Any], name: str, how: str) -> None:
        """Tell the phones of the show what happened, with a picture of it."""
        entry = self._entry
        targets = entry and entry.options.get(CONF_NOTIFY)
        if entry is None or not targets or not moment.get("alert"):
            return
        state = self._hass.states.get(moment["entity"])
        title = state.name if state else moment["entity"]
        if "above" in moment:
            title = f"{title} is above {moment['above']:g}"
        camera = moment.get("camera")

        async def tell() -> None:
            picture = await async_take(self._hass, camera) if camera else None
            async_send_to(self._hass, targets, title, [f"{name} plays {how}."], picture)

        entry.async_create_background_task(
            self._hass, tell(), f"fpp alert {entry.title}"
        )

    # Over the music

    @callback
    def _look_over_music(
        self, entry: FppConfigEntry, status: FppStatus, now: float
    ) -> None:
        """Say what is due, where it fits."""
        plugin = entry.runtime_data.plugins.data.announcements
        if plugin is None:
            return
        for moment in voice_moments_of(entry):
            key = _voice_key(moment)
            if moment["when"] == BEFORE_END and not moment["minutes"]:
                due = self._is_last_chance(key, moment, plugin, status, now)
                until = now + FRESH
            else:
                due = self._is_due(key, moment, status, now, over_music=True)
                until = now + (FRESH if moment["when"] == WHEN else LATE)
            if due and all(moment["file"] != one.wanted["file"] for one in self._lines):
                patient = moment["when"] != BEFORE_END or bool(moment["minutes"])
                self._lines.append(_Line(moment, until, patient))
                self._alert(moment, moment["name"], "over the music")
        self._lines = [line for line in self._lines if now < line.until]
        if not self._lines and (line := self._next_line(entry, plugin, status, now)):
            self._lines.append(line)
        if self._lines and self._may_speak(entry, plugin, status, now):
            self._say(self._lines.pop(0), plugin)

    def _left(self, status: FppStatus, now: float) -> float | None:
        """Return how long the current song still takes."""
        if status.remaining is None or self._place is None:
            return None
        left = self._place[1] + status.remaining - now
        if status.stop_type == STOPS_AT_ONCE and status.show_end:
            return min(left, status.show_end.timestamp() - now)
        return left

    def _is_last_chance(
        self,
        key: str,
        moment: dict[str, Any],
        plugin: AnnouncementAssistant,
        status: FppStatus,
        now: float,
    ) -> bool:
        """Return whether the last song is about to end."""
        left = self._left(status, now)
        if not is_last_song(status) or not left:
            return False
        # Unless someone makes the show longer in the last minute
        if (done := self._done.get(key)) is not None and now - done < LAST:
            return False
        too_early = left - _seconds(find_announcement(plugin, moment)) - SPARE
        if too_early > 1:
            self._look_in(too_early)
            return False
        self._done[key] = now
        return True

    def _may_speak(
        self,
        entry: FppConfigEntry,
        plugin: AnnouncementAssistant,
        status: FppStatus,
        now: float,
    ) -> bool:
        """Return whether this is a good moment for the first one that waits."""
        if self._saying or self._voice.speaking or playing_psa(entry, status):
            return False
        if self._quiet is not None and (rest := self._quiet + REST - now) > 0:
            self._look_in(rest)
            return False
        line = self._lines[0]
        if not line.patient:
            return True
        left, played = self._left(status, now), status.elapsed or 0
        if not left or left < 0:
            # The next song began, and FPP has not told yet. Or nobody knows.
            return left is None and played > FADES
        takes = _seconds(find_announcement(plugin, line.wanted))
        # It does not go on into the next song, unless this one is too short anyway.
        return left >= takes or left + played < takes + SPARE

    def _next_line(
        self,
        entry: FppConfigEntry,
        plugin: AnnouncementAssistant,
        status: FppStatus,
        now: float,
    ) -> _Line | None:
        """Return the next one in turn, when it is time for that."""
        turns = voice_turns_of(entry)
        if turns is None or self._saying or self._voice.speaking:
            return None
        if turns["unit"] == SONGS:
            is_time = self._spoken_songs >= turns["every"]
        else:
            since = self._spoken or self._since or now
            is_time = now - since >= turns["every"] * 60
        left, played = self._left(status, now), status.elapsed or 0
        # People hear the beginning of the song first.
        if not is_time or played < min(FIRST, ((left or 0) + played) / 3):
            return None
        wanted = self._next_spoken(turns, plugin)
        if wanted is None:
            return None
        self._spoken_last = wanted
        self._spoken_songs, self._spoken = 0, now
        return _Line(wanted, now + LATE)

    def _next_spoken(
        self, turns: dict[str, Any], plugin: AnnouncementAssistant | None
    ) -> dict[str, Any] | None:
        """Return whose turn it is, without those that cannot play."""
        chosen: list[dict[str, Any]] = turns["announcements"]
        begin = (
            chosen.index(self._spoken_last) + 1 if self._spoken_last in chosen else 0
        )
        for wanted in (*chosen[begin:], *chosen[:begin]):
            one = find_announcement(plugin, wanted)
            if one and not one.missing and not one.spaced:
                return wanted
        return None

    @callback
    def _say(self, line: _Line, plugin: AnnouncementAssistant) -> None:
        entry, name = self._entry, line.wanted["name"]
        assert entry is not None
        if (one := find_announcement(plugin, line.wanted)) is None:
            LOGGER.warning(
                "Announcement Assistant on %s has no announcement called %s any more",
                entry.title,
                name,
            )
            return
        voice, self._saying = self._voice, True

        async def say() -> None:
            try:
                await voice.async_play_slot(one.slot, by_itself=True)
            except HomeAssistantError as err:
                if err.translation_key == "announcement_busy" and self._entry:
                    self._lines.insert(0, line)
                    self._look_in(FADES)
                else:
                    LOGGER.warning(
                        "Could not play %s by itself on %s: %s", name, entry.title, err
                    )
            finally:
                self._saying = False

        entry.async_create_background_task(
            self._hass, say(), f"fpp autoplay {entry.title}"
        )

    def _describe_over_music(
        self, entry: FppConfigEntry, goes_on: bool
    ) -> dict[str, Any]:
        turns, left, at = voice_turns_of(entry), None, None
        loaded = entry.state is ConfigEntryState.LOADED
        plugin = entry.runtime_data.plugins.data.announcements if loaded else None
        if turns and goes_on and self._since is not None:
            if turns["unit"] == SONGS:
                left = max(turns["every"] - self._spoken_songs, 0)
            else:
                at = (self._spoken or self._since) + turns["every"] * 60
        following = self._next_spoken(turns, plugin) if turns else None
        one = following and find_announcement(plugin, following)
        return {
            "turns": turns,
            "moments": voice_moments_of(entry),
            "next": one.slot if one else None,
            "left": left,
            "at": at,
        }

    # For the card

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
        goes_on = bool(status and status.last_update_success and is_show(status.data))
        if turns and self._since is not None and goes_on:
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
            "voice": self._describe_over_music(entry, goes_on),
            # How many people get messages about the show
            "phones": len(entry.options.get(CONF_NOTIFY, [])),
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
