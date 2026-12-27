"""Counts the pixels that respond on each port, and tells where one breaks.

FPP finds the last pixel of a port that draws current. That takes a board that
measures the current of its ports, and some minutes in which lights come on.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
import re
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import ACTIVE_STATES, CMD_COUNT_PIXELS, DOMAIN, LOGGER, STATE_PAUSED
from .coordinator import FppConfigEntry
from .wiring import DATA_WIRING

SAVE_DELAY = 10
POLL = 3
# FPP starts the test within a few seconds.
START_LIMIT = 20
LIMIT = 45 * 60
# Lights of a count must not be on when visitors come.
KEEP_CLEAR = timedelta(minutes=10)
STOP_BEFORE = timedelta(seconds=60)
# How far a count may be off, as in FPP itself
TOLERANCE = 2
# Before this version, FPP stops counting after 500 pixels.
COUNTS_ALL_SINCE = (10, 4)
OLD_LIMIT = 490

# FPP keeps looking at the ports that it was measuring then.
STUCK = "Until FPP restarts, the current of some ports may not change."

type Port = dict[str, Any]


def say_prop(name: str | None) -> str:
    """Say "Tree, string 3" instead of the name that xLights gives a string."""
    if match := re.fullmatch(r"(.+)-str-(\d+)", name or ""):
        return f"{match[1]}, string {match[2]}"
    return name or "a prop without a name"


def explain(port: Port, found: int) -> str:
    """Tell what a count means for the props on a port."""
    every = sum(prop["pixels"] for prop in port["props"])
    if found <= 0:
        return f"None of the {every} pixels respond."
    if found > every:
        return f"{found} pixels respond, {found - every} more than are set up."
    text = f"{found} of {every} pixels respond."
    before = 0
    last = None
    for prop in port["props"]:
        if found == before:
            break
        if found < before + prop["pixels"]:
            place = found - before
            return f"{text} It breaks in {say_prop(prop['name'])}, after pixel {place}."
        before += prop["pixels"]
        last = prop
    else:
        return text
    assert last
    return f"{text} It breaks after {say_prop(last['name'])}."


@dataclass
class Count:
    """The last count of a controller."""

    at: float | None = None
    took: float | None = None
    # Port -> the pixels that respond, and those that were set up
    ports: dict[str, list[int]] = field(default_factory=dict)
    # The same, for what someone called normal. Current that is fed in
    # elsewhere, for example, cannot be measured.
    normal: dict[str, list[int]] = field(default_factory=dict)


class PixelCounts:
    """Runs the counts, and remembers what they found."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.pixels")
        self._known: dict[str, Count] = {}
        self._running: dict[str, datetime] = {}
        # Why the last count has no result
        self._notes: dict[str, str] = {}

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, data in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = Count(**data)

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {key: asdict(count) for key, count in self._known.items()},
            SAVE_DELAY,
        )

    @callback
    def async_listen(self, update: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Tell an entity about changes."""
        return self._hass.data[DATA_WIRING].async_listen(update)

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed."""
        if self._known.pop(entry.entry_id, None):
            self._save()

    # What is known

    @callback
    def async_countable(self, entry: FppConfigEntry) -> list[Port]:
        """Return the ports with pixels that FPP can count."""
        info = entry.runtime_data.system.data.info
        numbers = [int(part) for part in re.findall(r"\d+", info.version or "")[:2]]
        limited = bool(numbers) and tuple(numbers) < COUNTS_ALL_SINCE
        wiring = self._hass.data[DATA_WIRING]
        return [
            port
            for port in wiring.async_ports(entry)
            if (measured := wiring.async_measured(entry, port["name"]))
            and measured.milliamps is not None
            and not (limited and _pixels(port) > OLD_LIMIT)
        ]

    @callback
    def async_results(self, entry: FppConfigEntry) -> dict[str, dict[str, Any]]:
        """Return what the last count found, by port."""
        count = self._known.get(entry.entry_id) or Count()
        results: dict[str, dict[str, Any]] = {}
        for port in self._hass.data[DATA_WIRING].async_ports(entry):
            name, every = port["name"], _pixels(port)
            found, then = count.ports.get(name, (0, None))
            if then != every:
                continue  # Not counted, or set up differently since then
            accepted, of = count.normal.get(name, (every, every))
            normal = of == every and name in count.normal
            usual = accepted if normal else every
            fine = abs(found - usual) <= TOLERANCE
            text = explain(port, found) if abs(found - every) > TOLERANCE else ""
            if normal and not fine:
                text += f" Normally, {usual} do."
            results[name] = {
                "fine": fine,
                "normal": normal and fine,
                "text": text.strip(),
            }
        return results

    @callback
    def async_problems(self, entry: FppConfigEntry) -> list[str]:
        """Return what is wrong, for people."""
        return [
            f"Port {name}: {result['text']}"
            for name, result in self.async_results(entry).items()
            if not result["fine"]
        ]

    @callback
    def async_counted(self, entry: FppConfigEntry) -> datetime | None:
        """Return when the last count was."""
        count = self._known.get(entry.entry_id)
        return dt_util.utc_from_timestamp(count.at) if count and count.at else None

    @callback
    def async_describe(self, entry: FppConfigEntry, loaded: bool) -> dict[str, Any]:
        """Return everything for the dashboard card."""
        count = self._known.get(entry.entry_id) or Count()
        results = self.async_results(entry)
        begun = self._running.get(entry.entry_id)
        return {
            "can": len(self.async_countable(entry)) if loaded else 0,
            "running": begun.timestamp() if begun else None,
            "at": count.at if results else None,
            "took": count.took,
            "note": self._notes.get(entry.entry_id),
            "counted": len(results),
            "bad": sum(not result["fine"] for result in results.values()),
            "ports": {
                name: result for name, result in results.items() if result["text"]
            },
        }

    @callback
    def async_set_normal(self, entry: FppConfigEntry, name: str, normal: bool) -> None:
        """Take what the last count found as normal for a port, or no longer."""
        count = self._known.get(entry.entry_id) or Count()
        if normal and name in count.ports:
            count.normal[name] = list(count.ports[name])
        else:
            count.normal.pop(name, None)
        self._save()
        self._tell()

    @callback
    def _tell(self) -> None:
        self._hass.data[DATA_WIRING].async_tell()

    # Counting

    def _show_within(self, time: timedelta) -> bool:
        """Return whether a show runs, or starts that soon, on any controller."""
        now = dt_util.utcnow()
        for entry in self._hass.config_entries.async_loaded_entries(DOMAIN):
            status = entry.runtime_data.status.data
            if (
                status.state in ACTIVE_STATES
                or status.state == STATE_PAUSED
                # A test hides the state of a show that starts.
                or status.playlist
                or status.sequence
                or (
                    status.next_start
                    and now - KEEP_CLEAR < status.next_start <= now + time
                )
            ):
                return True
        return False

    async def async_count(self, entry: FppConfigEntry) -> None:
        """Start a count. It goes on by itself."""
        key = entry.entry_id
        if key in self._running:
            return
        if not (ports := self.async_countable(entry)):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="cannot_count"
            )
        if self._show_within(KEEP_CLEAR):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="count_in_show"
            )
        wiring = self._hass.data[DATA_WIRING]
        self._running[key] = dt_util.utcnow()
        self._notes.pop(key, None)
        self._tell()
        try:
            await wiring.async_stop_tests(entry)
            await wiring.async_power_up(entry, ports)
            await entry.runtime_data.tester.async_start_other(
                CMD_COUNT_PIXELS, "--ALL--", TOLERANCE, "Log"
            )
        except BaseException:
            self._running.pop(key, None)
            self._tell()
            raise
        entry.async_create_background_task(
            self._hass, self._async_finish(entry, ports), f"fpp pixels {entry.title}"
        )

    async def _async_finish(self, entry: FppConfigEntry, ports: list[Port]) -> None:
        """Wait for the result."""
        key = entry.entry_id
        begun = self._running[key]
        try:
            note = await self._async_wait(entry)
            if note is None:
                note = await self._async_collect(entry, ports, begun)
        except HomeAssistantError as err:
            LOGGER.debug("Could not count the pixels of %s: %s", entry.title, err)
            note = "The controller stopped answering."
        finally:
            self._running.pop(key, None)
            self._tell()
        if note:
            self._notes[key] = note
            self._tell()

    async def _async_wait(self, entry: FppConfigEntry) -> str | None:
        """Wait until FPP is done. Return why, when there is no result."""
        status, tester = entry.runtime_data.status, entry.runtime_data.tester
        changes = tester.changes
        loop = asyncio.get_running_loop()
        begun = loop.time()
        seen = False
        while True:
            await asyncio.sleep(POLL)
            await status.async_refresh()
            if tester.changes != changes:
                return f"Stopped early. {STUCK}"
            if self._show_within(STOP_BEFORE):
                await tester.async_stop()
                return f"Stopped early, because of a show. {STUCK}"
            if not status.last_update_success or not status.data.running:
                return "The controller stopped answering."
            if status.data.testing:
                seen = True
            elif seen:
                return None
            elif loop.time() - begun > START_LIMIT:
                return "FPP did not start to count."
            if loop.time() - begun > LIMIT:
                await tester.async_stop()
                return f"FPP took too long. {STUCK}"

    async def _async_collect(
        self, entry: FppConfigEntry, ports: list[Port], begun: datetime
    ) -> str | None:
        """Read what FPP found."""
        hardware = entry.runtime_data.hardware
        await hardware.async_refresh()
        wiring = self._hass.data[DATA_WIRING]
        found = {
            port["name"]: [measured.pixels, _pixels(port)]
            for port in ports
            if (measured := wiring.async_measured(entry, port["name"]))
            and measured.pixels is not None
        }
        if not hardware.last_update_success or not found:
            return "FPP has no result."
        now = dt_util.utcnow()
        count = self._known.setdefault(entry.entry_id, Count())
        count.at = now.timestamp()
        count.took = (now - begun).total_seconds()
        count.ports = found
        self._save()
        return None


def _pixels(port: Port) -> int:
    return sum(prop["pixels"] for prop in port["props"])


DATA_PIXELS: HassKey[PixelCounts] = HassKey(f"{DOMAIN}_pixels")
