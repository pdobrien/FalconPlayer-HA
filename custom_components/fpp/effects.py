"""Snow machines, moving heads and relays: off for a while, or on for some minutes.

They are channels like all others, which the show controls. Two things go over that:

- Off keeps one channel at 0, as with the props that are off. FPP has no end for
  this, and forgets it when it restarts, so tell it again.
- A run is an overlay of the model of the device. FPP ends that itself, with its own
  timer, also when Home Assistant is gone by then. A timer can only trigger a command
  preset, so FPP gets two of them for each device. Each timer has an identifier, and
  setting it again replaces the one before. So the last wish always counts.

Ending the overlay is not enough: when a sequence does not have these channels, FPP
goes on with the last value. So the first preset turns the device off, and the second
one, a second later, lets it follow the show again.

FPP 9 has two habits that would leave a device on (both seen with 9.5.3): it misses
command presets that are saved twice within a second, and it ignores most channels of
a model when only one of them is set. So before each run, FPP has to prove that it
can end it, and that the channel is really set.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from typing import Any
import uuid

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import websocket_api
from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER_DOMAIN
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
    ConfigEntryState,
)
from homeassistant.const import STATE_OFF, Platform
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
import voluptuous as vol

from .api import FppCommandError, FppError, FppModel, is_our_preset
from .const import (
    CMD_BRIGHTNESS,
    CMD_DIM,
    CMD_DO_NOT_DIM,
    CMD_MODEL_FILL,
    CMD_MODEL_STATE,
    CMD_PRESET,
    CMD_PRESET_LATER,
    CONF_EFFECTS,
    DOMAIN,
    LOGGER,
    OUR_PRESET,
    OUR_PRESET_ENDS,
)
from .coordinator import FppConfigEntry, tell_errors
from .entity import async_remove_entities, base_id, device_id, is_remote
from .journal import DATA_JOURNALS
from .logs import FPP

SNOW, FOG, BUBBLES, LIGHT, OTHER = "snow", "fog", "bubbles", "light", "other"
KINDS = (SNOW, FOG, BUBBLES, LIGHT, OTHER)
# What the show or a person dims is not for these.
MACHINES = (SNOW, FOG, BUBBLES, OTHER)
# A relay is only on or off, and so are most bubble machines.
AMOUNTS = (SNOW, FOG)
MOST = 30
LONGEST = 3600

SAVE_DELAY = 5
REMIND_INTERVAL = timedelta(seconds=60)
# Between turning it off and following the show again
GAP = 1
# FPP goes by the time of the file, in whole seconds, and looks every 2 seconds.
BETWEEN_SAVES = 1.1
REHEARSALS = 6
# In between, to keep something off that should not follow the show
MOMENT = 0.4

STOPS, FOLLOWS = OUR_PRESET_ENDS


@dataclass(frozen=True, slots=True, kw_only=True)
class Effect:
    """A device on one or more channels."""

    key: str
    name: str
    kind: str = OTHER
    # The channel that turns it on, counting from 1 within its model. Without a
    # model, the channel of FPP itself.
    channel: int = 1
    model: str | None = None
    # What the channel needs for the least and the most
    low: int = 1
    high: int = 255
    # The channels that the brightness plugin leaves alone because of us
    undimmed: str | None = None
    # The entity that powers it, or "always"
    outlet: str | None = None

    @property
    def runs(self) -> bool:
        """Return whether someone may want it for some minutes."""
        return self.kind in MACHINES and self.model is not None

    def value(self, amount: int) -> int:
        """Return what to send for an amount from 1 to 100%."""
        return round(self.low + (self.high - self.low) * amount / 100)


async def pause(seconds: float) -> None:
    """Wait a moment."""
    await asyncio.sleep(seconds)


def effects_of(entry: ConfigEntry) -> list[Effect]:
    """Return the devices of a controller."""
    return [Effect(**item) for item in entry.options.get(CONF_EFFECTS, [])]


def _find(entry: FppConfigEntry, key: str) -> Effect:
    for effect in effects_of(entry):
        if effect.key == key:
            return effect
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="effect_unknown",
        translation_placeholders={"name": key},
    )


def _ready(entry: FppConfigEntry) -> bool:
    if entry.state is not ConfigEntryState.LOADED:
        return False
    status = entry.runtime_data.status
    return status.answers and status.data.running


def _need(entry: FppConfigEntry) -> None:
    if not _ready(entry):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="effect_unreachable",
            translation_placeholders={"name": entry.title},
        )


def _channels(entry: FppConfigEntry, effect: Effect) -> tuple[int, int, int] | None:
    """Return the first and last channel, and the one that turns it on."""
    if effect.model is None:
        return effect.channel, effect.channel, effect.channel
    # Also while it is set up, to keep something off from the beginning
    if data := getattr(entry, "runtime_data", None):
        for model in data.system.data.models:
            if model.name == effect.model and model.ranges:
                first, last = model.ranges[0]
                if first + effect.channel - 1 <= last:
                    return first, last, first + effect.channel - 1
    return None


def _undimmed(entry: FppConfigEntry, effect: Effect) -> str | None:
    """Return the channels that are no levels of light.

    Dimming would move a head, and make less snow. The dimmer of a head may dim.
    """
    if not (found := _channels(entry, effect)):
        return None
    first, last, main = found
    parts = (
        [(first, last)]
        if effect.kind in MACHINES
        else [(first, main - 1), (main + 1, last)]
    )
    return ",".join(f"{a}-{b}" for a, b in parts if a <= b) or None


@callback
def outlet_off(hass: HomeAssistant, effect: Effect) -> str | None:
    """Return the name of its outlet, if that is off.

    An outlet that is not available says nothing: it may well be on.
    """
    state = hass.states.get(effect.outlet) if effect.outlet else None
    return state.name if state and state.state == STATE_OFF else None


@callback
def async_choose_outlet(
    hass: HomeAssistant, entry: FppConfigEntry, key: str, outlet: str | None
) -> None:
    """Choose what powers a device. This works while the controller is off."""
    effects = [
        replace(effect, outlet=outlet) if effect.key == key else effect
        for effect in effects_of(entry)
    ]
    options = dict(entry.options)
    options[CONF_EFFECTS] = [asdict(effect) for effect in effects]
    hass.config_entries.async_update_entry(entry, options=options)


@dataclass(slots=True)
class Wish:
    """What someone wants from a device. This stays over restarts."""

    off: bool = False
    amount: int = 100
    # When FPP ends a run
    until: float | None = None


class Effects:
    """The devices of all controllers."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.effects")
        self._wishes: dict[str, dict[str, Wish]] = {}
        # One thing after the other, so that the last one counts
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._timers: dict[str, CALLBACK_TYPE] = {}
        # When the presets of each controller were saved
        self._saved: dict[str, float] = {}
        self._listeners: list[Callable[[], None]] = []

    async def async_load(self) -> None:
        """Read what people wanted before the restart."""
        for entry_id, wishes in (await self._store.async_load() or {}).items():
            if self._hass.config_entries.async_get_entry(entry_id):
                self._wishes[entry_id] = {
                    key: Wish(**wish) for key, wish in wishes.items()
                }

    def wish(self, entry: ConfigEntry, key: str) -> Wish:
        """Return what someone wants from a device."""
        return self._wishes.setdefault(entry.entry_id, {}).setdefault(key, Wish())

    def running(self, entry: ConfigEntry, key: str) -> bool:
        """Return whether a run goes on."""
        until = self.wish(entry, key).until
        return until is not None and until > dt_util.utcnow().timestamp()

    @callback
    def async_notes(self, entry: FppConfigEntry) -> list[str]:
        """Tell the check before the show what stays off."""
        return [
            f"{effect.name} is off, also during the show"
            for effect in effects_of(entry)
            if self.wish(entry, effect.key).off
        ]

    @callback
    def async_problems(self, entry: FppConfigEntry) -> list[str]:
        """Return which have no power for the show. What is off needs none."""
        return [
            f"{effect.name} has no power: {outlet} is off"
            for effect in effects_of(entry)
            if not self.wish(entry, effect.key).off
            and (outlet := outlet_off(self._hass, effect))
        ]

    @callback
    def async_find(
        self, entry: FppConfigEntry, name: str
    ) -> tuple[FppConfigEntry, str]:
        """Find a device by its name, on this controller or else on another one."""
        others = self._hass.config_entries.async_entries(DOMAIN, include_ignore=False)
        for one in (entry, *others):
            for effect in effects_of(one):
                if effect.name.casefold() == name.strip().casefold():
                    return one, effect.key
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="effect_unknown",
            translation_placeholders={"name": name},
        )

    # What people do

    async def async_set_off(self, entry: FppConfigEntry, key: str, off: bool) -> None:
        """Keep a device off, or let it follow the show. This also ends a run."""
        async with self._locks[entry.entry_id]:
            effect, wish = _find(entry, key), self.wish(entry, key)
            changed, found = wish.off is not off, _channels(entry, effect)
            # Without the controller, it gets this as soon as it is there.
            if off and found and _ready(entry):
                # First of all, because this goes over everything else
                await self._async_hold(entry, found[2], True)
            before, wish.off = wish.off, off
            if _ready(entry):
                if self.running(entry, key):
                    await self._async_end(entry, effect)
                if before and not off and found:
                    await self._async_hold(entry, found[2], False)
            wish.until = None
            self._changed(entry, key)
            if changed:
                self._note(
                    entry, f"{effect.name} {'is off' if off else 'follows the show'}"
                )

    async def async_set_amount(
        self, entry: FppConfigEntry, key: str, amount: int
    ) -> None:
        """Set how much it gives, also while it runs."""
        async with self._locks[entry.entry_id]:
            effect, wish = _find(entry, key), self.wish(entry, key)
            if self.running(entry, key) and _ready(entry):
                with tell_errors(effect.name):
                    await self._async_turn_on(entry, effect, amount, fresh=False)
            wish.amount = amount
            self._changed(entry, key)

    async def async_run(
        self, entry: FppConfigEntry, key: str, seconds: float, amount: int | None = None
    ) -> None:
        """Turn a device on, for so long from now, whatever it does already."""
        async with self._locks[entry.entry_id]:
            effect, wish = _find(entry, key), self.wish(entry, key)
            _need(entry)
            if effect.model is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="effect_no_model",
                    translation_placeholders={"name": effect.name},
                )
            if outlet := outlet_off(self._hass, effect):
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="effect_no_power",
                    translation_placeholders={"name": effect.name, "outlet": outlet},
                )
            if amount is None:
                amount = wish.amount
            running, before = self.running(entry, key), wish.until
            with tell_errors(effect.name):
                model = await self._async_model(entry, effect)
                await self._async_save_presets(entry)
                if not running:
                    await self._async_rehearse(entry, effect)
                # The end first, so that it never runs without one
                now = dt_util.utcnow().timestamp()
                later = running and before is not None and now + seconds > before
                await self._async_set_timers(entry, effect, seconds, later)
                try:
                    await self._async_turn_on(entry, effect, amount, not running, model)
                    if wish.off and (found := _channels(entry, effect)):
                        await self._async_hold(entry, found[2], False)
                except (HomeAssistantError, FppError):
                    with suppress(HomeAssistantError, FppError):
                        await self._async_end(entry, effect)
                    wish.until = None
                    self._changed(entry, key)
                    raise
            wish.until = now + seconds
            self._wait(entry, key)
            self._changed(entry, key)
            self._note(entry, f"{effect.name} runs for {_length(seconds)}")

    async def async_stop(self, entry: FppConfigEntry, key: str) -> None:
        """End a run now. Afterwards it is off or follows the show, as before."""
        async with self._locks[entry.entry_id]:
            effect, wish = _find(entry, key), self.wish(entry, key)
            if not self.running(entry, key):
                return
            _need(entry)
            if wish.off and (found := _channels(entry, effect)):
                await self._async_hold(entry, found[2], True)
            await self._async_end(entry, effect)
            wish.until = None
            self._changed(entry, key)
            self._note(entry, f"{effect.name} stopped")

    # Setting up

    async def async_save(
        self, entry: FppConfigEntry, new: Effect, undimmed: bool | None
    ) -> str:
        """Add or change a device, and return its key."""
        async with self._locks[entry.entry_id]:
            _need(entry)
            known = {effect.key: effect for effect in effects_of(entry)}
            old = known.get(new.key)
            if any(
                other.name.casefold() == new.name.casefold()
                for key, other in known.items()
                if key != new.key
            ):
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="effect_name_taken",
                    translation_placeholders={"name": new.name},
                )
            if not (found := _channels(entry, new)):
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="effect_no_channel",
                    translation_placeholders={"name": new.name},
                )
            if old:
                before = _channels(entry, old)
                await self._async_finish(entry, old)
                if before and before != found and self.wish(entry, old.key).off:
                    await self._async_hold(entry, before[2], False)
                    await self._async_hold(entry, found[2], True)
            wanted = old.undimmed if old else None
            if self._leaves_out(entry) and undimmed is not None:
                wanted = _undimmed(entry, new) if undimmed else None
                if old and old.undimmed and old.undimmed != wanted:
                    await self._async_command(entry, CMD_DIM, old.undimmed)
                if wanted and (not old or old.undimmed != wanted):
                    await self._async_command(entry, CMD_DO_NOT_DIM, wanted)
            outlet = old.outlet if old else None
            known[new.key] = replace(new, undimmed=wanted, outlet=outlet)
            self._keep(entry, list(known.values()))
            await self._async_tidy_presets(entry)
            self._changed(entry, new.key)
            return new.key

    async def async_remove(self, entry: FppConfigEntry, key: str) -> None:
        """Do without a device. The show has it for itself again."""
        async with self._locks[entry.entry_id]:
            _need(entry)
            effect = _find(entry, key)
            await self._async_finish(entry, effect)
            if self.wish(entry, key).off and (found := _channels(entry, effect)):
                await self._async_hold(entry, found[2], False)
            if effect.undimmed and self._leaves_out(entry):
                await self._async_command(entry, CMD_DIM, effect.undimmed)
            self._keep(entry, [one for one in effects_of(entry) if one.key != key])
            self._wishes[entry.entry_id].pop(key, None)
            self._forget_timer(entry, key)
            await self._async_tidy_presets(entry)
            async_remove_entities(self._hass, entry, Platform.SELECT, [f"effect_{key}"])
            async_remove_entities(
                self._hass, entry, Platform.NUMBER, [f"effect_{key}_amount"]
            )
            self._save()
            self.async_tell()

    @callback
    def _keep(self, entry: FppConfigEntry, effects: list[Effect]) -> None:
        options = {k: v for k, v in entry.options.items() if k != CONF_EFFECTS}
        if effects:
            options[CONF_EFFECTS] = [asdict(effect) for effect in effects]
        self._hass.config_entries.async_update_entry(entry, options=options)
        # The entities come and go with this.
        entry.runtime_data.status.async_update_listeners()

    @staticmethod
    def _leaves_out(entry: FppConfigEntry) -> bool:
        """Return whether the brightness plugin can leave channels alone."""
        return CMD_DO_NOT_DIM in entry.runtime_data.system.data.commands

    # What FPP gets

    async def _async_command(
        self, entry: FppConfigEntry, name: str, *args: Any
    ) -> None:
        with tell_errors(name):
            await entry.runtime_data.client.run_command(name, *args)

    async def _async_hold(self, entry: FppConfigEntry, channel: int, off: bool) -> None:
        await entry.runtime_data.status.async_set_dark([(channel, channel)], off)

    async def _async_model(self, entry: FppConfigEntry, effect: Effect) -> FppModel:
        assert effect.model is not None
        model = await entry.runtime_data.client.get_model(effect.model)
        # FPP takes a comma for the start of another name.
        if model is None or "," in model.name or not model.place(effect.channel):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="effect_no_channel",
                translation_placeholders={"name": effect.name},
            )
        return model

    async def _async_set_timers(
        self, entry: FppConfigEntry, effect: Effect, seconds: float, later: bool
    ) -> None:
        """Set or replace FPP's timers.

        If something goes wrong in between, turning off has to come first. So with a
        later end than before, the second one goes first.
        """
        steps = [(STOPS, seconds), (FOLLOWS, seconds + GAP)]
        for what, after in reversed(steps) if later else steps:
            await entry.runtime_data.client.run_command(
                CMD_PRESET_LATER,
                f"home-assistant-{effect.key}{what.replace(' ', '-')}",
                round(after * 1000),
                f"{OUR_PRESET}{effect.name}{what}",
            )

    async def _async_turn_on(
        self,
        entry: FppConfigEntry,
        effect: Effect,
        amount: int,
        fresh: bool,
        model: FppModel | None = None,
    ) -> None:
        """Set the one channel. The others of the model go on with the show."""
        client = entry.runtime_data.client
        model = model or await self._async_model(entry, effect)
        place = model.place(effect.channel)
        assert place is not None
        x, part = place
        colors = [0, 0, 0]
        colors[part] = effect.value(amount)
        if fresh:
            await client.change_model(model.name, "fill", {"RGB": [0, 0, 0]})
        await client.change_model(model.name, "pixel", {"X": x, "Y": 0, "RGB": colors})
        if await client.get_drawn(model.name, x) != colors:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="effect_old_fpp",
                translation_placeholders={"name": effect.name},
            )
        # Transparent: only what is not 0 goes over the show.
        await client.change_model(model.name, "state", {"State": 2})

    async def _async_end(self, entry: FppConfigEntry, effect: Effect) -> None:
        """End a run now, in the same way as at its usual end."""
        self._forget_timer(entry, effect.key)
        client = entry.runtime_data.client
        with tell_errors(effect.name):
            assert effect.model is not None
            # At once, and also if somebody removed the presets
            await client.change_model(effect.model, "fill", {"RGB": [0, 0, 0]})
            await client.change_model(effect.model, "state", {"State": 1})
            await self._async_set_timers(entry, effect, 0, later=False)

    async def _async_rehearse(self, entry: FppConfigEntry, effect: Effect) -> None:
        """Let FPP prove that it can end a run, before there is one."""
        assert effect.model is not None
        client = entry.runtime_data.client
        for attempt in range(REHEARSALS):
            try:
                active = []
                for what in (STOPS, FOLLOWS):
                    await client.run_command(
                        CMD_PRESET, f"{OUR_PRESET}{effect.name}{what}"
                    )
                    model = await client.get_model(effect.model)
                    active.append(model is not None and model.active)
                if active == [True, False]:
                    return
            except FppCommandError as err:
                LOGGER.debug("%s does not know its presets yet: %s", entry.title, err)
            if attempt == 1:
                # It missed them, so save them again.
                await self._async_save_presets(entry, always=True)
            await pause(1)
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="effect_no_end",
            translation_placeholders={"name": effect.name},
        )

    async def _async_finish(self, entry: FppConfigEntry, effect: Effect) -> None:
        """End a run before its presets change or go away."""
        if not self.running(entry, effect.key):
            return
        await self._async_end(entry, effect)
        await pause(GAP)
        with tell_errors(effect.name):
            assert effect.model is not None
            await entry.runtime_data.client.change_model(
                effect.model, "state", {"State": 0}
            )
        self.wish(entry, effect.key).until = None

    async def _async_tidy_presets(self, entry: FppConfigEntry) -> None:
        """Bring them up to date after a change. Each run looks again."""
        try:
            await self._async_save_presets(entry)
        except FppError as err:
            LOGGER.debug("Could not save presets on %s: %s", entry.title, err)

    async def _async_save_presets(
        self, entry: FppConfigEntry, always: bool = False
    ) -> None:
        """Bring our command presets up to date, and leave all others alone."""
        client = entry.runtime_data.client
        file = await client.get_preset_file()
        ours = [
            {"name": f"{OUR_PRESET}{effect.name}{what}", "presetSlot": 0}
            | {"command": command, "args": [effect.model, *args]}
            for effect in effects_of(entry)
            if effect.model
            for what, command, args in (
                (STOPS, CMD_MODEL_FILL, ("Enabled", "#000000")),
                (FOLLOWS, CMD_MODEL_STATE, ("Disabled",)),
            )
        ]
        others = [
            preset
            for preset in file["commands"]
            if not (isinstance(preset, dict) and is_our_preset(str(preset.get("name"))))
        ]
        if always or [*others, *ours] != file["commands"]:
            now = dt_util.utcnow().timestamp()
            if now - self._saved.get(entry.entry_id, 0) < BETWEEN_SAVES:
                await pause(BETWEEN_SAVES)
            await client.save_preset_file(file | {"commands": [*others, *ours]})
            self._saved[entry.entry_id] = dt_util.utcnow().timestamp()

    # Keeping up with a controller

    @callback
    def async_follow(self, entry: FppConfigEntry) -> CALLBACK_TYPE:
        """Tell a controller again what stays off, for as long as it is loaded."""
        status = entry.runtime_data.status
        ready = False

        @callback
        def remind(_: datetime | None = None) -> None:
            if ready and effects_of(entry):
                entry.async_create_background_task(
                    self._hass, self._async_remind(entry), f"fpp effects {entry.title}"
                )

        @callback
        def look() -> None:
            nonlocal ready
            was_ready, ready = ready, _ready(entry)
            if ready is not was_ready:
                remind()
                self.async_tell()

        removers = [
            status.async_add_listener(look),
            entry.runtime_data.system.async_add_listener(self.async_tell),
            async_track_time_interval(self._hass, remind, REMIND_INTERVAL),
        ]
        ready = status.answers and status.data.running
        entry.async_create_background_task(
            self._hass, self._async_remind(entry), f"fpp effects {entry.title}"
        )

        @callback
        def stop() -> None:
            for remove in removers:
                remove()
            for effect in effects_of(entry):
                self._forget_timer(entry, effect.key)
            self.async_tell()

        return stop

    async def _async_remind(self, entry: FppConfigEntry) -> None:
        async with self._locks[entry.entry_id]:
            for effect in effects_of(entry):
                wish = self.wish(entry, effect.key)
                try:
                    if self.running(entry, effect.key):
                        # FPP forgets it when it restarts, and others may stop it.
                        model = await entry.runtime_data.client.get_model(
                            effect.model or ""
                        )
                        if model and model.active:
                            self._wait(entry, effect.key)
                            continue
                    if wish.until is not None:
                        wish.until = None
                        self._changed(entry, effect.key)
                    if wish.off and (found := _channels(entry, effect)):
                        await entry.runtime_data.client.set_dark(
                            [(found[2], found[2])], True
                        )
                except FppError as err:
                    LOGGER.debug(
                        "Could not look after %s on %s: %s",
                        effect.name,
                        entry.title,
                        err,
                    )

    @callback
    def _wait(self, entry: FppConfigEntry, key: str) -> None:
        """Wait until FPP ended a run, to keep off what has to be off then."""
        self._forget_timer(entry, key)
        until = self.wish(entry, key).until
        if until is None:
            return

        @callback
        def over(_: datetime) -> None:
            self._timers.pop(f"{entry.entry_id} {key}", None)
            if entry.state is ConfigEntryState.LOADED:
                entry.async_create_background_task(
                    self._hass, self._async_remind(entry), f"fpp effects {entry.title}"
                )

        left = until - dt_util.utcnow().timestamp()
        self._timers[f"{entry.entry_id} {key}"] = async_call_later(
            self._hass, max(left, 0) + MOMENT, over
        )

    @callback
    def _forget_timer(self, entry: FppConfigEntry, key: str) -> None:
        if stop := self._timers.pop(f"{entry.entry_id} {key}", None):
            stop()

    @callback
    def async_forget(self, entry: FppConfigEntry) -> None:
        """Forget a controller that was removed."""
        if self._wishes.pop(entry.entry_id, None):
            self._save()

    # For the card and the entities

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Tell about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def async_tell(self) -> None:
        """Tell the cards and entities that something changed."""
        for update in list(self._listeners):
            update()

    @callback
    def _changed(self, entry: FppConfigEntry, key: str) -> None:
        if self.wish(entry, key).until is None:
            self._forget_timer(entry, key)
        self._save()
        self.async_tell()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {
                entry_id: {key: asdict(wish) for key, wish in wishes.items()}
                for entry_id, wishes in self._wishes.items()
            },
            SAVE_DELAY,
        )

    @callback
    def _note(self, entry: FppConfigEntry, text: str) -> None:
        """Write it into the logs of the show."""
        players = [
            one
            for one in self._hass.config_entries.async_loaded_entries(DOMAIN)
            if not is_remote(one)
        ]
        for player in [entry] if entry in players else players:
            self._hass.data[DATA_JOURNALS].async_add(player, FPP, False, text)

    @callback
    def async_describe(self) -> dict[str, Any]:
        """Return everything for the card, by the device of each controller."""
        return dict(self._describe())

    def _describe(self) -> Iterator[tuple[str, dict[str, Any]]]:
        for entry in self._hass.config_entries.async_entries(
            DOMAIN, include_ignore=False
        ):
            if not (device := device_id(self._hass, entry)):
                continue
            loaded = entry.state is ConfigEntryState.LOADED
            system = entry.runtime_data.system.data if loaded else None
            effects = []
            for effect in effects_of(entry):
                wish = self.wish(entry, effect.key)
                running = self.running(entry, effect.key)
                effects.append(
                    asdict(effect)
                    | {
                        "undimmed": effect.undimmed is not None,
                        "runs": effect.runs,
                        "off": wish.off,
                        "amount": wish.amount,
                        "until": wish.until if running else None,
                        "missing": loaded and _channels(entry, effect) is None,
                    }
                )
            yield (
                device,
                {
                    "name": entry.title,
                    "online": _ready(entry),
                    # Whether the brightness plugin is there, and can leave them out
                    "dims": bool(system and CMD_BRIGHTNESS in system.commands),
                    "leaves_out": loaded and self._leaves_out(entry),
                    "models": [
                        {
                            "name": model.name,
                            "channels": model.ranges[0][1] - model.ranges[0][0] + 1,
                            # As xLights has it for DMX, and for lights of one color
                            "single": model.channels_per_node == 1,
                        }
                        for model in (system.models if system else ())
                        if model.ranges
                    ],
                    "effects": effects,
                },
            )


def _length(seconds: float) -> str:
    """Return "5 minutes" or "30 seconds"."""
    minutes, rest = divmod(round(seconds), 60)
    if rest or not minutes:
        return f"{round(seconds)} seconds"
    return f"{minutes} minute{'s' if minutes > 1 else ''}"


DATA_EFFECTS: HassKey[Effects] = HassKey(f"{DOMAIN}_effects")


# The commands of the card


@callback
def _async_get_entry(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> FppConfigEntry | None:
    """Return a controller that this person may control, or answer that there is none."""
    for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False):
        if device_id(hass, entry) != msg["device_id"]:
            continue
        entity_id = er.async_get(hass).async_get_entity_id(
            MEDIA_PLAYER_DOMAIN, DOMAIN, f"{base_id(entry)}_player"
        )
        if entity_id and not connection.user.permissions.check_entity(
            entity_id, POLICY_CONTROL
        ):
            raise Unauthorized(entity_id=entity_id)
        return entry
    connection.send_error(
        msg["id"], websocket_api.ERR_NOT_FOUND, "This controller is not there any more"
    )
    return None


@websocket_api.websocket_command({vol.Required("type"): "fpp/effects"})
@callback
def ws_effects(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send all devices and what they do, and again when that changes."""
    effects = hass.data[DATA_EFFECTS]
    sent: dict[str, Any] | None = None

    @callback
    def send() -> None:
        nonlocal sent
        if (now := effects.async_describe()) != sent:
            sent = now
            connection.send_event(msg["id"], now)

    @callback
    def changed(_: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == DOMAIN:
            send()

    stops = [
        effects.async_listen(send),
        async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, changed),
    ]

    @callback
    def stop() -> None:
        for each in stops:
            each()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    send()


_LEVEL = vol.All(int, vol.Range(min=1, max=255))
_AMOUNT = vol.All(int, vol.Range(min=1, max=100))


def _in_order(effect: dict[str, Any]) -> dict[str, Any]:
    if effect["low"] > effect["high"]:
        raise vol.Invalid("The least comes before the most")
    return effect


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/effects/save",
        vol.Required("device_id"): str,
        # Without it, this adds a new one.
        vol.Optional("key"): str,
        vol.Required("effect"): vol.All(
            {
                vol.Required("name"): vol.All(str, vol.Strip, vol.Length(1, 60)),
                vol.Required("kind"): vol.In(KINDS),
                vol.Optional("model", default=None): vol.Any(
                    None, vol.All(str, vol.Length(1, 255))
                ),
                vol.Required("channel"): vol.All(int, vol.Range(min=1, max=8388608)),
                vol.Optional("low", default=1): _LEVEL,
                vol.Optional("high", default=255): _LEVEL,
            },
            _in_order,
        ),
        vol.Optional("undimmed"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_effects_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Add or change a device."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    known = {effect.key for effect in effects_of(entry)}
    key = msg.get("key")
    if (key and key not in known) or (not key and len(known) >= MOST):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This is not there any more"
        )
        return
    new = Effect(key=key or uuid.uuid4().hex[:8], **msg["effect"])
    key = await hass.data[DATA_EFFECTS].async_save(entry, new, msg.get("undimmed"))
    connection.send_result(msg["id"], {"key": key})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/effects/remove",
        vol.Required("device_id"): str,
        vol.Required("key"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_effects_remove(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Do without a device."""
    if entry := _async_get_entry(hass, connection, msg):
        await hass.data[DATA_EFFECTS].async_remove(entry, msg["key"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/effects/set",
        vol.Required("device_id"): str,
        vol.Required("key"): str,
        vol.Exclusive("off", "what"): bool,
        vol.Exclusive("amount", "what"): _AMOUNT,
    }
)
@websocket_api.async_response
async def ws_effects_set(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Turn a device off, let it follow the show, or set how much it gives."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    effects = hass.data[DATA_EFFECTS]
    if "off" in msg:
        await effects.async_set_off(entry, msg["key"], msg["off"])
    if "amount" in msg:
        await effects.async_set_amount(entry, msg["key"], msg["amount"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "fpp/effects/run",
        vol.Required("device_id"): str,
        vol.Required("key"): str,
        # 0 ends it.
        vol.Required("seconds"): vol.All(int, vol.Range(min=0, max=LONGEST)),
    }
)
@websocket_api.async_response
async def ws_effects_run(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Run a device for so long from now, or stop it."""
    if not (entry := _async_get_entry(hass, connection, msg)):
        return
    effects = hass.data[DATA_EFFECTS]
    if msg["seconds"]:
        await effects.async_run(entry, msg["key"], msg["seconds"])
    else:
        await effects.async_stop(entry, msg["key"])
    connection.send_result(msg["id"])


async def async_setup_effects(hass: HomeAssistant) -> None:
    """Read what is known, and register the commands of the card."""
    effects = hass.data[DATA_EFFECTS] = Effects(hass)
    await effects.async_load()
    for command in (
        ws_effects,
        ws_effects_save,
        ws_effects_remove,
        ws_effects_set,
        ws_effects_run,
    ):
        websocket_api.async_register_command(hass, command)
