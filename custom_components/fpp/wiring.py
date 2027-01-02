"""What is plugged in where: remembered, turned off, and tested."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

from .api import FppError, FppGroup, FppLights, FppPort
from .changes import DATA_CHANGES, log_changes
from .const import CMD_PORT, DOMAIN, LOGGER
from .coordinator import FppConfigEntry, find_device, has_restarted, tell_errors

SAVE_DELAY = 10
# FPP forgets what is turned off when it restarts, so tell it again.
REMIND_INTERVAL = timedelta(seconds=60)
# FPP gives all ports power when it starts to send data, which happens when
# something is kept dark. Only after that, the power of a port can be cut.
OUTPUT_DELAY = 1

type Range = tuple[int, int]


def _ports(wiring: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for group in wiring["groups"]:
        yield from group["ports"]


def _ranges(props: list[dict[str, Any]]) -> list[Range]:
    return [(first, last) for prop in props for first, last in prop.get("ranges", [])]


def _common(ranges: Iterable[Range], others: Iterable[Range]) -> tuple[Range, ...]:
    """Return the channels that are in both, in order and without overlaps."""
    found = sorted(
        (max(first, start), min(last, end))
        for first, last in ranges
        for start, end in others
        if first <= end and start <= last
    )
    joined: list[Range] = []
    for first, last in found:
        if joined and first <= joined[-1][1] + 1:
            joined[-1] = joined[-1][0], max(joined[-1][1], last)
        else:
            joined.append((first, last))
    return tuple(joined)


def _measured(entry: FppConfigEntry, name: str) -> FppPort | None:
    """Return what the board measures or switches on a port.

    With one smart receiver, FPP names its ports without the letter.
    """
    ports = entry.runtime_data.hardware.data.ports
    return ports.get(f"Port {name}") or ports.get(f"Port {name.removesuffix('A')}")


def _fuse(entry: FppConfigEntry, name: str) -> FppPort | None:
    """Return the electronic fuse of a port, on boards that have them."""
    fuse = _measured(entry, name)
    return fuse if fuse and fuse.enabled is not None else None


class WiringStore:
    """The ports of all controllers, also over restarts.

    Controllers are often off. What someone turned off stays off.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.wiring")
        self._known: dict[str, dict[str, Any]] = {}
        self._online: set[str] = set()
        self._listeners: list[Callable[[], None]] = []
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def async_load(self) -> None:
        """Read what is known."""
        for entry_id, wiring in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._known[entry_id] = wiring

    @callback
    def async_ports(self, entry: FppConfigEntry) -> list[dict[str, Any]]:
        """Return the ports of a controller with their props."""
        wiring = self._known.get(entry.entry_id)
        return list(_ports(wiring)) if wiring else []

    @callback
    def async_groups(self, entry: FppConfigEntry) -> list[dict[str, Any]]:
        """Return the board's own ports and those of each receiver."""
        return list(self._known.get(entry.entry_id, {}).get("groups") or [])

    @callback
    def async_measured(self, entry: FppConfigEntry, name: str) -> FppPort | None:
        """Return what the board measures on a port."""
        return _measured(entry, name)

    # What is off: a list of port, position on the port, and name

    def _props_off(self, entry: FppConfigEntry) -> list[dict[str, Any]]:
        """Return the props that are off, with their channels."""
        wiring = self._known.get(entry.entry_id)
        if not wiring or not (off := wiring.get("off")):
            return []
        chosen = {(port, index) for port, index, _ in off}
        return [
            prop
            for port in _ports(wiring)
            for index, prop in enumerate(port["props"])
            if (port["name"], index) in chosen
        ]

    def ports_off(self, entry: FppConfigEntry) -> set[str]:
        """Return the ports where something is off."""
        return {name for name, *_ in self._known.get(entry.entry_id, {}).get("off", [])}

    def off(self, entry: FppConfigEntry) -> list[str]:
        """Return the names of what is off."""
        wiring = self._known.get(entry.entry_id)
        if not wiring or not (off := wiring.get("off")):
            return []
        names: list[str] = []
        for port in _ports(wiring):
            found = [name for number, _, name in off if number == port["name"]]
            if len(found) > 1 and len(found) == len(port["props"]):
                names.append(f"Port {port['name']}")
            else:
                names += [name or f"Port {port['name']}" for name in found]
        return names

    @staticmethod
    def _match_off(wiring: dict[str, Any], off: list[list[Any]]) -> list[list[Any]]:
        """Find what was off in a new setup, by port and name."""
        found: list[list[Any]] = []
        for port in _ports(wiring):
            wanted = [item for item in off if item[0] == port["name"]]
            for index, prop in enumerate(port["props"]):
                same = [item for item in wanted if item[2] == prop["name"]]
                exact = [item for item in same if item[1] == index]
                if match := (exact or same)[:1]:
                    wanted.remove(match[0])
                    found.append([port["name"], index, prop["name"]])
        return found

    # Keeping up with a controller

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Keep up with a controller for as long as it is loaded."""
        system = entry.runtime_data.system
        status = entry.runtime_data.status
        tester = entry.runtime_data.tester
        key = entry.entry_id
        ready = testing = False
        up_since: float | None = None
        shown: Any = None
        groups: tuple[FppGroup, ...] = ()

        @callback
        def update() -> None:
            nonlocal groups
            found = system.data.wiring
            wiring = {"board": found.board, "groups": found.groups}
            online = system.last_update_success
            old = self._known.get(key, {})
            changed = any(old.get(name) != value for name, value in wiring.items())
            regrouped, groups = groups != system.data.groups, system.data.groups
            if not changed and not regrouped and online is (key in self._online):
                return
            if changed:
                before = _ranges(self._props_off(entry))
                if lines := self._hass.data[DATA_CHANGES].async_look(
                    entry, "", found.groups
                ):
                    log_changes(self._hass, entry, entry.title, lines)
                wiring["off"] = self._match_off(wiring, old.get("off", []))
                self._known[key] = wiring
                self._save()
                if before:
                    remind(let_go=before)
            if online:
                self._online.add(key)
            else:
                self._online.discard(key)
            self.async_tell()

        @callback
        def remind(now: datetime | None = None, let_go: list[Range] = []) -> None:  # noqa: B006
            if ready and (let_go or self._props_off(entry)):
                entry.async_create_background_task(
                    self._hass,
                    self._async_remind(entry, let_go),
                    f"fpp dark {entry.title}",
                )

        @callback
        def watch() -> None:
            nonlocal ready, testing, shown, up_since
            was_ready, ready = ready, status.answers and status.data.running
            was_up, up_since = up_since, status.data.up_since or up_since
            if ready and (not was_ready or has_restarted(was_up, up_since)):
                remind()
            if testing and not status.data.testing:
                tester.wired = None  # Someone may have stopped it in FPP.
            testing = status.data.testing
            if (now := (testing, tester.wired)) != shown:
                shown = now
                self.async_tell()

        @callback
        def stop() -> None:
            for remove in removers:
                remove()
            if key in self._online:
                self._online.remove(key)
                self.async_tell()

        removers = [
            system.async_add_listener(update),
            status.async_add_listener(watch),
            async_track_time_interval(self._hass, remind, REMIND_INTERVAL),
        ]
        watch()
        update()
        return stop

    async def _async_remind(self, entry: FppConfigEntry, let_go: list[Range]) -> None:
        """Tell FPP again what to keep dark, and what no longer."""
        async with self._locks[entry.entry_id]:
            dark = _ranges(self._props_off(entry))
            client = entry.runtime_data.client
            try:
                if old := [item for item in let_go if item not in dark]:
                    await client.set_dark(old, False)
                if dark:
                    await client.set_dark(dark, True)
            except FppError as err:
                LOGGER.debug("Could not keep lights of %s dark: %s", entry.title, err)

    # What people do on the card

    def _find(
        self, entry: FppConfigEntry, name: str, index: int | None
    ) -> tuple[dict[str, Any], list[int]]:
        """Return a port, and the positions of one or all of its props."""
        for port in _ports(self._known.get(entry.entry_id, {"groups": []})):
            if port["name"] == name:
                every = list(range(len(port["props"])))
                if index is None:
                    return port, every
                if index in every:
                    return port, [index]
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="unknown_port",
            translation_placeholders={"name": name},
        )

    def _is_dark(self, entry: FppConfigEntry, port: dict[str, Any]) -> bool:
        """Return whether all of a port is off."""
        off = self._known[entry.entry_id].get("off", [])
        return sum(item[0] == port["name"] for item in off) == len(port["props"])

    async def async_turn(
        self, entry: FppConfigEntry, name: str, index: int | None, on: bool
    ) -> None:
        """Turn a port or one of its props off, also for the show, or on again."""
        data = entry.runtime_data
        async with self._locks[entry.entry_id]:
            port, chosen = self._find(entry, name, index)
            was_dark = self._is_dark(entry, port)
            ranges = _ranges([port["props"][i] for i in chosen])
            if ranges:
                await data.status.async_set_dark(ranges, not on)
            wiring = self._known[entry.entry_id]
            off = [
                item
                for item in wiring.get("off", [])
                if item[0] != name or item[1] not in chosen
            ]
            if not on:
                off += [[name, i, port["props"][i]["name"]] for i in chosen]
            wiring["off"] = off
            self._save()
            self.async_tell()

            # Boards with electronic fuses can also cut the power.
            if not (fuse := _fuse(entry, name)):
                return
            if (on and (index is None or was_dark)) or (not on and index is None):
                if not on:
                    await asyncio.sleep(OUTPUT_DELAY)
                await data.status.async_command(CMD_PORT, fuse.name, on)
                await data.hardware.async_request_refresh()

    async def async_test(
        self,
        entry: FppConfigEntry,
        names: list[str],
        index: int | None,
        pattern: str,
        brightness: int,
    ) -> None:
        """Test ports, one prop, or everything. It also lights what is off."""
        data = entry.runtime_data
        lights: list[FppLights] = []
        for name in names:
            port, chosen = self._find(entry, name, index)
            lights += [
                FppLights(name, tuple(ranges), prop["channels"])
                for prop in (port["props"][i] for i in chosen)
                if (ranges := _ranges([prop]))
            ]
        if names and not lights:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="unknown_port",
                translation_placeholders={"name": names[0]},
            )
        await self.async_power_up(entry, [self._find(entry, n, None)[0] for n in names])
        await self.async_stop_tests(entry)
        await data.tester.async_start_lights(
            lights or None,
            pattern,
            brightness,
            wired={"ports": names, "prop": index},
        )
        # From one test to the next, the status stays the same.
        self.async_tell()

    async def async_test_group(
        self, entries: list[FppConfigEntry], name: str, pattern: str, brightness: int
    ) -> None:
        """Test a group of props from xLights, on all controllers that have some."""
        channels: list[Range] = []
        for entry in entries:
            client = entry.runtime_data.client
            for group in entry.runtime_data.system.data.groups:
                if group.name == name:
                    # Each controller may only know its own part.
                    with tell_errors("Test"):
                        channels += (await client.get_group_lights(group)).ranges
        found: list[tuple[FppConfigEntry, list[FppLights], list[dict[str, Any]]]] = []
        for entry in entries if channels else ():
            lights, ports = self._lights_of(entry, channels), []
            for port in _ports(self._known.get(entry.entry_id, {"groups": []})):
                if _common(channels, _ranges(port["props"])):
                    ports.append(port)
            # What goes over the network, such as to a Falcon
            with tell_errors("Test"):
                sent = await entry.runtime_data.client.get_sent_channels(ports=False)
            if ranges := _common(channels, sent):
                lights.append(FppLights(name, ranges))
            if lights:
                found.append((entry, lights, ports))
        if not found:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="empty_group",
                translation_placeholders={"name": name},
            )
        await self.async_stop_tests()
        problem: HomeAssistantError | None = None
        for entry, lights, ports in found:
            try:
                await self.async_power_up(entry, ports)
                await entry.runtime_data.tester.async_start_lights(
                    lights,
                    pattern,
                    brightness,
                    wired={"ports": [], "prop": None, "group": name},
                )
            except HomeAssistantError as err:
                problem = err  # The others can still show their part.
        self.async_tell()
        if problem:
            raise problem

    def _lights_of(
        self, entry: FppConfigEntry, channels: list[Range]
    ) -> list[FppLights]:
        """Return the props on the ports that have some of these channels."""
        found = []
        for port in _ports(self._known.get(entry.entry_id, {"groups": []})):
            for prop in port["props"]:
                every = _ranges([prop])
                ranges = _common(channels, every)
                if prop["channels"] == 4:
                    # FPP leaves out the white channel of these pixels.
                    ranges = _common([(a, b + 1) for a, b in ranges], every)
                if ranges:
                    name = prop["name"] or port["name"]
                    found.append(FppLights(name, ranges, prop["channels"]))
        return found

    @callback
    def _groups(self, entry: FppConfigEntry) -> list[dict[str, Any]]:
        """Return the groups of props from xLights, as long as they can be tested."""
        if entry.entry_id not in self._online:
            return []
        groups: tuple[FppGroup, ...] = entry.runtime_data.system.data.groups
        return [asdict(group) for group in groups if group.members]

    async def async_power_up(
        self, entry: FppConfigEntry, ports: list[dict[str, Any]]
    ) -> None:
        """Give power to ports that are off, for a test."""
        for port in ports:
            fuse = _fuse(entry, port["name"])
            if fuse and not fuse.enabled and self._is_dark(entry, port):
                await entry.runtime_data.status.async_command(CMD_PORT, fuse.name, True)

    async def async_stop_tests(self, but: FppConfigEntry | None = None) -> None:
        """Stop the tests. When another one starts, only those of the card."""
        entries: list[FppConfigEntry] = self._hass.config_entries.async_entries(DOMAIN)
        for entry in entries:
            if entry is but or entry.state is not ConfigEntryState.LOADED:
                continue
            data = entry.runtime_data
            if not data.status.last_update_success:
                continue  # It went off in the middle of it.
            if data.tester.wired or (but is None and data.status.data.testing):
                await data.tester.async_stop()

    # For the dashboard card

    @callback
    def async_describe(self, entry: FppConfigEntry) -> dict[str, Any]:
        """Return a controller with its ports."""
        device = find_device(self._hass, entry, entry.unique_id or entry.entry_id)
        wiring = self._known.get(entry.entry_id) or {}
        loaded = entry.state is ConfigEntryState.LOADED
        testing = loaded and entry.runtime_data.status.data.testing
        return {
            "entry_id": entry.entry_id,
            "device_id": device.id if device else None,
            "name": (device and (device.name_by_user or device.name)) or entry.title,
            "online": entry.entry_id in self._online,
            # Without groups, nobody has seen this controller on yet.
            "board": wiring.get("board"),
            "groups": wiring.get("groups"),
            "off": [item[:2] for item in wiring.get("off", [])],
            "testing": testing,
            "test": entry.runtime_data.tester.wired if testing else None,
            "model_groups": self._groups(entry),
            # Since someone last looked at it
            "changes": self._hass.data[DATA_CHANGES].async_describe(entry, ""),
        }

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed."""
        if self._known.pop(entry.entry_id, None):
            self._save()
            self.async_tell()

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell a dashboard card about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def async_tell(self) -> None:
        """Tell the cards and entities that something changed."""
        for update in list(self._listeners):
            update()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: self._known, SAVE_DELAY)


DATA_WIRING: HassKey[WiringStore] = HassKey(f"{DOMAIN}_wiring")
