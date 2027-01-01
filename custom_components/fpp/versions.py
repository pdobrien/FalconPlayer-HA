"""Knows when there is something newer for FPP and its plugins.

FPP itself looks for that on the internet. This asks FPP, now and then, and only
while nothing plays. Nothing is ever installed from here.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import re
from typing import TYPE_CHECKING, Any

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_call_later,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util, slugify
from homeassistant.util.hass_dict import HassKey

from .alerts import async_send_to, wants
from .api import FppError
from .const import (
    ACTIVE_STATES,
    CONF_ALERT_UPDATES,
    CONF_NOTIFY,
    DOMAIN,
    LOGGER,
)
from .entity import base_id

if TYPE_CHECKING:
    from .coordinator import FppConfigEntry

SAVE_DELAY = 10
# See whether it is time to ask
TICK = timedelta(minutes=5)
# After a start, others have more urgent questions.
FIRST_LOOK = timedelta(minutes=2)
# How often to ask: usually, to see that something was installed, and after an error
USUAL = timedelta(hours=6)
PENDING = timedelta(hours=1)
# FPP is still looking for newer plugins. Ask again at the next tick, this often.
PATIENCE = 3
# Before FPP 10, each question makes FPP ask GitHub.
FETCH = timedelta(hours=24)
# Leave a controller alone for this long before a show, unless it never has time
BEFORE_SHOW = timedelta(minutes=30)
TOO_LONG = timedelta(days=2)
# When to send messages, in local time
MESSAGE_HOUR = 10
MAX_NOTES = 16000

RELEASES = "https://github.com/FalconChristmas/fpp/releases/tag/"
COMMITS = "https://github.com/FalconChristmas/fpp/commits/"

FPP = "software"
# What a plugin has in the place of versions, which FPP does not have for them
NEWEST = "Newest"
OLDER = "Older"


def numbers(version: str | None) -> tuple[int, ...] | None:
    """Return the numbers of a version, such as 10.5.1 or v10.5-3-gabc."""
    found = re.match(r"v?(\d+)\.(\d+)(?:\.(\d+))?", version or "")
    return tuple(int(part or 0) for part in found.groups()) if found else None


def newest_release(tags: Iterable[str]) -> str | None:
    """Return the newest one, without those that are only for testing."""
    plain = [tag for tag in tags if re.fullmatch(r"v?\d+\.\d+(\.\d+)?", tag)]
    return max(plain, key=lambda tag: numbers(tag) or (), default=None)


def _link(*addresses: Any) -> str | None:
    """Return the first that is fine as a link. Plugins choose these themselves."""
    return next(
        (
            address.removesuffix(".git")
            for address in addresses
            if isinstance(address, str) and address.startswith("https://")
        ),
        None,
    )


def read_notes(data: dict[str, Any]) -> tuple[str | None, str | None]:
    """Return what is new in a plugin, and a link. Plugins have three ways to tell."""
    if isinstance(release := data.get("release"), dict):
        name = release.get("name") or release.get("tag_name") or ""
        text = f"## {name}\n\n{release.get('body') or ''}".strip()
        return text[:MAX_NOTES], _link(release.get("html_url"))
    if isinstance(pending := data.get("pending"), list) and pending:
        lines = [
            f"- {commit['subject']} ({commit.get('date')})"
            for commit in pending
            if isinstance(commit, dict) and commit.get("subject")
        ]
        return "\n".join(lines)[:MAX_NOTES], None
    if isinstance(text := data.get("text"), str) and text:
        return text[:MAX_NOTES], None
    return None, None


@dataclass(frozen=True, slots=True)
class Software:
    """FPP or one of its plugins on a controller, as far as FPP told."""

    key: str
    name: str
    installed: str | None
    latest: str | None
    # Newer fixes for the version that is installed, not another version
    fixes: bool = False
    major: bool = False
    url: str | None = None
    notes: str | None = None

    @property
    def waiting(self) -> bool:
        """Return whether there is something newer."""
        return (
            self.installed is not None
            and self.latest is not None
            and self.installed != self.latest
        )


class Versions:
    """What is new for all controllers, also while they are off."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.versions")
        self._known: dict[str, dict[str, Any]] = {}
        self._listeners: list[Callable[[], None]] = []
        self._next: dict[str, datetime] = {}
        self._tries: dict[str, int] = {}
        self._asking: set[str] = set()

    async def async_load(self) -> None:
        """Read what is known, and send messages once a day."""
        for entry_id, known in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = known

        @callback
        def tell(_: datetime) -> None:
            self.async_tell()

        stop = async_track_time_change(
            self._hass, tell, hour=MESSAGE_HOUR, minute=0, second=0
        )

        self._hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, lambda _: stop())

    # What is known

    @callback
    def async_fpp(self, entry: FppConfigEntry) -> Software:
        """Return the version of FPP, and a newer one."""
        known = self._known.get(entry.entry_id, {})
        about = known.get("fpp") or {}
        installed, fixes = about.get("version"), about.get("fixes")
        if hasattr(entry, "runtime_data"):
            info = entry.runtime_data.system.data.info
            if info.version != installed:
                about, installed, fixes = {}, info.version, None
            if fixes is None:
                # What FPP tells anyway, also before FPP 10
                fixes = info.update_available
        name = "FPP"
        if not installed:
            return Software(FPP, name, None, None)
        if release := about.get("release"):
            return Software(
                FPP,
                name,
                installed,
                release,
                major=(numbers(release) or (0,))[0] > (numbers(installed) or (0,))[0],
                url=f"{RELEASES}{release}",
                notes=about.get("notes"),
            )
        if fixes:
            commit = about.get("commit")
            number = ".".join(map(str, (numbers(installed) or ())[:2]))
            return Software(
                FPP,
                name,
                installed,
                f"Fixes for {number or installed}{f' ({commit})' if commit else ''}",
                fixes=True,
                url=f"{COMMITS}v{number}" if number else None,
            )
        # Only what FPP said is a reason to say that there is nothing.
        sure = bool(about.get("sure")) or fixes is False
        return Software(FPP, name, installed, installed if sure else None)

    @callback
    def async_plugins(self, entry: FppConfigEntry) -> dict[str, Software]:
        """Return the plugins of a controller."""
        found = {}
        for key, about in (
            self._known.get(entry.entry_id, {}).get("plugins", {}).items()
        ):
            newer = about.get("newer")
            found[key] = Software(
                key,
                about["name"],
                None if newer is None else OLDER if newer else NEWEST,
                None if newer is None else NEWEST,
                url=about.get("notes_url") or about.get("url"),
                notes=about.get("notes") if newer else None,
            )
        return found

    @callback
    def async_waiting(self, entry: FppConfigEntry) -> list[Software]:
        """Return what is newer, without what someone skipped."""
        return [
            one
            for one in self._every(entry)
            if one.waiting and not self._is_skipped(entry, one)
        ]

    def _every(self, entry: FppConfigEntry) -> list[Software]:
        return [self.async_fpp(entry), *self.async_plugins(entry).values()]

    def _is_skipped(self, entry: FppConfigEntry, software: Software) -> bool:
        entity_id = self.async_entity(entry, software.key)
        state = self._hass.states.get(entity_id) if entity_id else None
        return (
            state is not None
            and state.attributes.get("skipped_version") == software.latest
        )

    @callback
    def async_entity(self, entry: FppConfigEntry, key: str) -> str | None:
        """Return the update entity."""
        return er.async_get(self._hass).async_get_entity_id(
            "update", DOMAIN, f"{base_id(entry)}_{unique_key(key)}"
        )

    @callback
    def async_describe(self, entry: FppConfigEntry) -> list[dict[str, Any]]:
        """Return what is newer, for the card. That looks itself what is skipped."""
        return [
            {
                name: value
                for name, value in asdict(one).items()
                if name not in ("notes",)
            }
            | {"entity_id": self.async_entity(entry, one.key)}
            for one in self._every(entry)
            if one.waiting
        ]

    def diagnose(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return what is known, without the long texts."""
        known = self._known.get(entry.entry_id, {})

        def short(about: dict[str, Any]) -> dict[str, Any]:
            return {key: value for key, value in about.items() if key != "notes"}

        return known | {
            "fpp": short(known.get("fpp") or {}),
            "plugins": {
                key: short(about) for key, about in known.get("plugins", {}).items()
            },
        }

    # Asking

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Ask a controller now and then, until the returned function is called."""

        @callback
        def look(_: datetime) -> None:
            if self._is_time(entry):
                entry.async_create_background_task(
                    self._hass, self.async_ask(entry), f"fpp versions {entry.title}"
                )

        # An update of FPP shows right away.
        version = entry.runtime_data.system.data.info.version

        @callback
        def see() -> None:
            nonlocal version
            if (now := entry.runtime_data.system.data.info.version) != version:
                version = now
                self._next.pop(entry.entry_id, None)
                self._known.get(entry.entry_id, {}).pop("asked", None)
                self._changed()

        stops = [
            async_call_later(self._hass, FIRST_LOOK, look),
            async_track_time_interval(self._hass, look, TICK, cancel_on_shutdown=True),
            entry.runtime_data.system.async_add_listener(see),
        ]

        @callback
        def stop() -> None:
            for each in stops:
                each()

        return stop

    def _is_time(self, entry: FppConfigEntry) -> bool:
        now, key = dt_util.utcnow(), entry.entry_id
        if key in self._asking or not self._is_free(entry):
            return False
        known = self._known.setdefault(key, {})
        asked = known.get("asked") and dt_util.parse_datetime(known["asked"])
        after = self._next.get(key) or (
            asked + (PENDING if self._has_newer(entry) else USUAL) if asked else now
        )
        if now < after:
            return False
        if "since" not in known:
            known["since"] = now.isoformat()
            self._save()
        start = entry.runtime_data.status.data.next_start
        if start and -TICK < start - now < BEFORE_SHOW:
            # Some controllers only have power around the show.
            since = asked or dt_util.parse_datetime(known["since"]) or now
            return now - since > TOO_LONG
        return True

    def _has_newer(self, entry: FppConfigEntry) -> bool:
        return any(one.waiting for one in self._every(entry))

    @staticmethod
    def _is_free(entry: FppConfigEntry) -> bool:
        status = entry.runtime_data.status
        return status.answers and status.data.state not in ACTIVE_STATES

    async def async_ask(self, entry: FppConfigEntry) -> None:
        """Ask a controller, and keep what it says."""
        key, now = entry.entry_id, dt_util.utcnow()
        if key in self._asking:
            return
        self._asking.add(key)
        known = self._known.setdefault(key, {})
        try:
            await self._async_ask_fpp(entry, known)
            busy = await self._async_ask_plugins(entry, known)
        except FppError as err:
            LOGGER.debug("Could not ask %s about updates: %s", entry.title, err)
            self._next[key] = now + PENDING
            return
        finally:
            self._asking.discard(key)
        if key not in self._known:
            return  # It was removed in the meantime.
        known["asked"] = now.isoformat()
        known.pop("since", None)
        self._tries[key] = self._tries.get(key, 0) + 1 if busy else 0
        self._next.pop(key, None)
        if busy and self._tries[key] <= PATIENCE:
            self._next[key] = now
        else:
            self._tries[key] = 0
        # What is not newer any more may be told again the next time.
        now_told = self._news(entry).keys()
        known["told"] = [one for one in known.get("told", []) if one in now_told]
        self._changed()

    def _is_fetch_time(self, known: dict[str, Any]) -> bool:
        """Return whether to have an FPP before 10 look on the internet."""
        fetched = known.get("fetched") and dt_util.parse_datetime(known["fetched"])
        return not fetched or dt_util.utcnow() - fetched >= FETCH

    async def _async_ask_fpp(
        self, entry: FppConfigEntry, known: dict[str, Any]
    ) -> None:
        client, info = entry.runtime_data.client, entry.runtime_data.system.data.info
        before = known.get("fpp") or {}
        if before.get("version") != info.version:
            before = {}
        about = {"version": info.version, **before}
        if (data := await client.get_fpp_updates()) is not None:
            # False means that FPP could not find out.
            if data.get("checked", True) and not data.get("versionUnknown"):
                newer = data.get("branchUpgradeAvailable") is True
                fixes = data.get("commitUpdateAvailable") is True
                commit = data.get("remoteCommit") if fixes else None
                about |= {
                    "sure": True,
                    "release": (newer and data.get("branchUpgradeVersion")) or None,
                    "fixes": fixes,
                    "commit": commit[:9] if isinstance(commit, str) else None,
                }
        elif ("sure" not in about or self._is_fetch_time(known)) and (
            tags := await client.get_releases()
        ) is not None:
            tag, mine = newest_release(tags), numbers(info.version)
            newer = bool(tag and mine and (numbers(tag) or ()) > mine)
            about |= {"sure": True, "release": tag if newer else None}
        release = about.get("release")
        if release != before.get("release") or not about.get("notes"):
            notes = await client.get_release_notes(release) if release else None
            about["notes"] = notes and notes[:MAX_NOTES]
        known["fpp"] = about

    async def _async_ask_plugins(
        self, entry: FppConfigEntry, known: dict[str, Any]
    ) -> bool:
        """Ask about the plugins. Return whether FPP is still looking."""
        client = entry.runtime_data.client
        installed = await client.get_plugins()
        before = known.get("plugins", {})
        known["plugins"] = plugins = {
            key: dict(before[key]) for key in installed if key in before
        }
        for key in installed:
            if key not in plugins:
                about = await client.get_plugin_about(key)
                name = about.get("name")
                plugins[key] = {
                    "name": name if isinstance(name, str) and name else key,
                    "url": _link(about.get("homeURL"), about.get("srcURL")),
                    "newer": None,
                }
        was = {key: about["newer"] for key, about in plugins.items()}
        busy = False
        if (data := await client.get_plugin_updates()) is not None:
            waiting, unsure = data["plugins"], data.get("unchecked") or []
            for key, about in plugins.items():
                if key in waiting:
                    about["newer"] = True
                elif key not in unsure:
                    about["newer"] = False
            sweep = data.get("sweep")
            busy = isinstance(sweep, dict) and sweep.get("result") == "in-progress"
        elif self._is_fetch_time(known):
            for key, about in plugins.items():
                if not self._is_free(entry):
                    return True  # A show began. The rest is for later.
                if (newer := await client.fetch_plugin(key)) is None:
                    continue
                about["newer"] = newer
            known["fetched"] = dt_util.utcnow().isoformat()
        else:
            for key, about in plugins.items():
                if about["newer"]:
                    now = await client.get_plugin_about(key)
                    about["newer"] = now.get("updatesAvailable") not in (0, "0", False)
        for key, about in plugins.items():
            if not about["newer"] or (was[key] and "notes" in about):
                continue
            if (data := await client.get_plugin_notes(key)) is None:
                about.pop("notes", None)
                continue
            notes, url = read_notes(data)
            about |= {"notes": notes, "notes_url": url}
        return busy

    # Telling

    def _news(self, entry: FppConfigEntry) -> dict[str, Software]:
        """Return what is worth a message, each with a key of its own."""
        found = {}
        for one in self.async_waiting(entry):
            if one.key != FPP:
                found[f"plugin {one.key}"] = one
            elif not one.fixes:
                found[f"fpp {one.latest}"] = one
            elif "master" not in (one.installed or ""):
                # Each fix is another one, but the same work for people.
                found[f"fixes {one.installed}"] = one
        return found

    @callback
    def async_tell(self) -> None:
        """Send one message about everything that is new since the last one."""
        entries = self._hass.config_entries.async_entries(DOMAIN, include_ignore=False)
        targets = dict.fromkeys(
            target
            for entry in entries
            if not entry.disabled_by and wants(entry, CONF_ALERT_UPDATES)
            for target in entry.options[CONF_NOTIFY]
        )
        if not targets:
            return
        lines: dict[str, list[str]] = {}
        for entry in entries:
            if not (known := self._known.get(entry.entry_id)) or entry.disabled_by:
                continue
            told = known.setdefault("told", [])
            for key, one in self._news(entry).items():
                if key not in told:
                    told.append(key)
                    lines.setdefault(describe(one), []).append(entry.title)
        if not lines:
            return
        self._save()
        async_send_to(
            self._hass,
            list(targets),
            "Updates for the light show",
            [
                *(f"{line}: {_join(names)}" for line, names in sorted(lines.items())),
                "Install them on the pages of FPP, but not right before a show.",
            ],
        )

    # Keeping

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Call this after changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _changed(self) -> None:
        self._save()
        for update in list(self._listeners):
            update()

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed."""
        self._next.pop(entry.entry_id, None)
        if self._known.pop(entry.entry_id, None):
            self._save()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: self._known, SAVE_DELAY)


def unique_key(key: str) -> str:
    """Return the last part of the unique ID of an update entity."""
    return FPP if key == FPP else f"plugin_{slugify(key)}_{FPP}"


def describe(software: Software) -> str:
    """Return one line of a message."""
    if software.key != FPP:
        return f"Plugin {software.name}"
    if software.fixes:
        return f"FPP: {(software.latest or '').partition(' (')[0].lower()}"
    return f"FPP {software.latest}{', a new major version' if software.major else ''}"


def _join(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


async def async_setup_versions(hass: HomeAssistant) -> None:
    """Keep what is known about newer versions."""
    versions = hass.data[DATA_VERSIONS] = Versions(hass)
    await versions.async_load()


DATA_VERSIONS: HassKey[Versions] = HassKey(f"{DOMAIN}_versions")
