"""Snow machines, moving heads and relays."""

from __future__ import annotations

from collections.abc import AsyncGenerator
import json
from typing import Any
from urllib.parse import unquote

from aiohttp import web
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import effects as module
from custom_components.fpp.check import DATA_CHECKS, controller_problems
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.effects import DATA_EFFECTS, Effects
from custom_components.fpp.entity import device_id
from custom_components.fpp.journal import DATA_JOURNALS

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import MockConfigEntry, async_fire_time_changed

LATER = "Trigger Command Preset In Future"
LEAVE, DIM = "Brightness Exclude Add", "Brightness Exclude Remove"
SNOW = {"name": "Snow machine", "kind": "snow", "model": "Snow", "channel": 1}
HEAD = {"name": "Porch heads", "kind": "light", "model": "Heads", "channel": 6}
YARD, DRIVE = "binary_sensor.yard_person", "binary_sensor.drive_vehicle"
MINE = {"name": "Bells", "presetSlot": 3, "command": "Volume Set", "args": ["70"]}


class Dmx(FakeFpp):
    """An FPP that really sends channels, as measured with 9.5.3 and 10.5.1.

    A sequence overwrites the channels that it has, an overlay goes over that, and
    what is kept at a value goes over everything. A channel that nobody writes keeps
    its last value.
    """

    def __init__(self) -> None:
        super().__init__()
        self.models = [("Snow", 4001, 1), ("Heads", 4101, 16), ("Tree", 1, 300)]
        self.nodes = {"Snow": 1, "Heads": 1, "Tree": 3}
        self.corner = "TL"
        self.rows = 1
        self.file_of_presets: Any = {"commands": [MINE], "more": 1}
        self.now = 0.0
        self.timers: dict[str, tuple[float, str]] = {}
        self.drawn: dict[str, list[int]] = {}
        self.states: dict[str, int] = {}
        self.sent: dict[int, int] = {}
        # What the show has for its channels
        self.sequenced: dict[int, int] = {}
        self.refuses: set[str] = set()
        # As FPP 9.5 does: it only sees a change of the presets in another second, and
        # sets single channels of the first third of a model.
        self.old = False
        self.known: Any = self.file_of_presets
        self.saved_at = -1
        self.extra_commands = [LATER, LEAVE, DIM]
        # Since when it runs, if it tells
        self.up_at: float | None = None

    def status(self) -> dict[str, Any]:
        """Return the status, with how long it runs."""
        up = {} if self.up_at is None else {"uptimeTotalSeconds": int(self.up)}
        return super().status() | up

    @property
    def up(self) -> float:
        """Return how long it runs."""
        assert self.up_at is not None
        return dt_util.utcnow().timestamp() - self.up_at

    def frame(self) -> dict[int, int]:
        """Return what goes to the devices now."""
        self.sent |= self.sequenced
        for name, start, count in self.models:
            state, colors = self.states.get(name, 0), self.drawn.get(name, [0] * count)
            for channel, value in enumerate(colors, start):
                if state == 1 or (state == 2 and value):
                    self.sent[channel] = value
        for item, value in self.ranges.items():
            first, last = map(int, item.split("-"))
            self.sent |= dict.fromkeys(range(first, last + 1), value)
        return self.sent

    def value(self, channel: int = 4001) -> int:
        """Return what one channel gets."""
        return self.frame().get(channel, 0)

    def let_pass(self, seconds: float) -> None:
        """Let time pass, also without Home Assistant."""
        end = self.now + seconds
        while due := [(at, key) for key, (at, _) in self.timers.items() if at <= end]:
            at, key = min(due)
            _, preset = self.timers.pop(key)
            self.now = at
            self.trigger(preset)
        self.now = end

    def trigger(self, preset: str) -> bool:
        """Run a command preset, if FPP knows it."""
        found = [one for one in self.known["commands"] if one["name"] == preset]
        for one in found:
            self._command({"command": one["command"], "args": one["args"]})
        self.frame()
        return bool(found)

    def restart(self) -> None:
        """Forget everything that is not saved."""
        self.timers, self.drawn, self.states, self.sent = {}, {}, {}, {}
        self.ranges.clear()

    async def _handle(self, request: web.Request) -> web.StreamResponse:
        path = unquote(request.path.removeprefix("/api/"))
        if self.off or self.unreachable or not self.running:
            return await super()._handle(request)
        if path in self.refuses:
            return web.Response(status=500, text="No")
        if path == "commandPresets":
            return web.json_response(self.file_of_presets)
        if path == "configfile/commandPresets.json" and request.method == "POST":
            self.requests.append(("POST", path))
            self.file_of_presets = await request.json()
            if not self.old or int(self.now) > self.saved_at:
                self.known, self.saved_at = self.file_of_presets, int(self.now)
            return web.json_response({"Status": "OK", "Message": ""})
        if path == "overlays/models":
            return web.json_response([self._model(name) for name, _, _ in self.models])
        if path.startswith("overlays/model/"):
            name, _, what = path.removeprefix("overlays/model/").partition("/")
            if name not in self.nodes:
                return web.json_response(None)
            if request.method == "GET" and what == "data":
                return web.json_response({"data": self._data(name)})
            if request.method == "GET":
                return web.json_response(self._model(name))
            self.requests.append(("PUT", path))
            self._draw(name, what, await request.json())
            return web.json_response({"Status": "OK", "Message": ""})
        return await super()._handle(request)

    def _model(self, name: str) -> dict[str, Any]:
        _, start, count = next(one for one in self.models if one[0] == name)
        return {
            "Name": name,
            "StartChannel": start,
            "ChannelCount": count,
            "ChannelCountPerNode": self.nodes[name],
            "Orientation": "horizontal",
            "StartCorner": self.corner,
            "StringCount": str(self.rows),
            "StrandsPerString": 1,
            "isActive": self.states.get(name, 0),
        }

    def _draw(self, name: str, what: str, body: dict[str, Any]) -> None:
        count = next(count for one, _, count in self.models if one == name)
        colors = self.drawn.setdefault(name, [0] * count)
        node = self.nodes[name]
        if what == "fill":
            colors[:] = [body["RGB"][i % node] for i in range(count)]
        elif what == "pixel":
            column = body["X"]
            if self.old and column * 3 >= count:
                return
            if self.corner.endswith("R"):
                column = count // node - 1 - column
            colors[column * node : (column + 1) * node] = body["RGB"][:node]
        else:
            self.states[name] = body["State"]
        self.frame()

    def _data(self, name: str) -> list[int]:
        """Return three colors for each column, whatever the model has."""
        node, colors = self.nodes[name], self.drawn.get(name, [])
        columns = [colors[i : i + node] for i in range(0, len(colors), node)]
        if self.corner.endswith("R"):
            columns.reverse()
        return [v for one in columns for v in (one + [0, 0, 0])[:3]]

    def _command(self, body: dict[str, Any]) -> web.Response:
        name, args = body["command"], body["args"]
        if name == "Trigger Command Preset" and not self.trigger(args[0]):
            return web.Response(status=500, text="Not found")
        if name in self.refuses:
            return web.Response(status=500, text="No")
        answer = super()._command(body)
        if name == LATER:
            self.timers[args[0]] = self.now + int(args[1]) / 1000, args[2]
            self.let_pass(0)
        elif name == "Overlay Model Fill":
            assert args[1:] == ["Enabled", "#000000"]
            self._draw(args[0], "fill", {"RGB": [0, 0, 0]})
            self.states[args[0]] = 1
        elif name == "Overlay Model State":
            self.states[args[0]] = 0
        self.frame()
        return answer


@pytest.fixture
async def fpp() -> AsyncGenerator[Dmx]:
    fake = Dmx()
    await fake.start()
    yield fake
    await fake.stop()


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch, fpp: Dmx) -> None:
    async def pause(seconds: float) -> None:
        fpp.let_pass(seconds)

    monkeypatch.setattr(module, "pause", pause)


class Yard:
    """A controller with devices, and the time that passes for both sides."""

    def __init__(
        self,
        hass: HomeAssistant,
        fpp: Dmx,
        entry: MockConfigEntry,
        connect: Any,
        freezer: FrozenDateTimeFactory,
    ) -> None:
        self.hass, self.fpp, self.entry = hass, fpp, entry
        self.connect, self.freezer = connect, freezer
        self.device = device_id(hass, entry)

    async def ask(self, kind: str, **data: Any) -> dict[str, Any]:
        # A new one each time, because connections do not like the time to jump.
        client = await self.connect(self.hass)
        await client.send_json_auto_id(
            {"type": f"fpp/effects/{kind}", "device_id": self.device, **data}
        )
        answer = await client.receive_json()
        await self.hass.async_block_till_done(wait_background_tasks=True)
        return answer

    async def save(self, effect: dict[str, Any], **more: Any) -> str:
        answer = await self.ask("save", effect=effect, **more)
        assert answer["success"], answer
        return answer["result"]["key"]

    async def go(self, seconds: float, home_assistant: bool = True) -> None:
        """Let time pass, for FPP first."""
        self.fpp.let_pass(seconds)
        self.freezer.tick(seconds)
        if home_assistant:
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done(wait_background_tasks=True)

    @property
    def effects(self) -> Effects:
        return self.hass.data[DATA_EFFECTS]

    def about(self, key: str) -> dict[str, Any]:
        """Return what the card gets."""
        effects = self.effects.async_describe()[self.device]["effects"]
        return next(one for one in effects if one["key"] == key)


@pytest.fixture
async def yard(
    hass: HomeAssistant, fpp: Dmx, hass_ws_client, freezer: FrozenDateTimeFactory
) -> Yard:
    entry = await add(hass, fpp)
    return Yard(hass, fpp, entry, hass_ws_client, freezer)


async def test_run_ends_without_home_assistant(yard: Yard) -> None:
    fpp = yard.fpp
    fpp.sequenced = {4001: 0}
    key = await yard.save(SNOW)
    names = [preset["name"] for preset in fpp.file_of_presets["commands"]]
    assert names == [
        "Bells",
        "Home Assistant: Snow machine stops",
        "Home Assistant: Snow machine follows the show",
    ]
    assert fpp.file_of_presets["commands"][0] == MINE
    assert fpp.file_of_presets["more"] == 1
    # They are nothing for people.
    system = yard.entry.runtime_data.system
    await system.async_refresh()
    assert system.data.presets == ("Bells",)

    assert (await yard.ask("run", key=key, seconds=300))["success"]
    assert fpp.value() == 255
    assert yard.about(key)["until"]
    await yard.go(299, home_assistant=False)
    assert fpp.value() == 255
    await yard.go(2.5, home_assistant=False)
    assert fpp.value() == 0
    assert fpp.states["Snow"] == 0
    # From now on, the show decides.
    fpp.sequenced = {4001: 90}
    assert fpp.value() == 90


async def test_run_ends_when_no_sequence_has_the_channel(yard: Yard) -> None:
    key = await yard.save(SNOW)
    await yard.ask("run", key=key, seconds=30)
    assert yard.fpp.value() == 255
    await yard.go(60)
    assert yard.fpp.value() == 0
    assert yard.about(key)["until"] is None


@pytest.mark.parametrize(("then", "ends"), [(600, 720), (30, 150), (180, 300)])
async def test_last_wish_counts(yard: Yard, then: int, ends: int) -> None:
    """On for 5 minutes, and after 2 minutes for another time from then."""
    fpp = yard.fpp
    key = await yard.save(SNOW)
    await yard.ask("run", key=key, seconds=300)
    await yard.go(120)
    fpp.calls.clear()
    await yard.ask("run", key=key, seconds=then)
    # Two timers replaced, none added
    assert len(fpp.timers) == 2
    order = [args[0].rsplit("-", 1)[1] for name, args in fpp.calls if name == LATER]
    # Whatever goes wrong in between, it turns off before it follows the show.
    assert order == (["show", "stops"] if ends > 300 else ["stops", "show"])
    await yard.go(ends - 120 - 1)
    assert fpp.value() == 255
    assert yard.about(key)["until"]
    await yard.go(2)
    assert fpp.value() == 0
    assert yard.about(key)["until"] is None
    await yard.go(900)
    assert fpp.value() == 0
    assert fpp.states["Snow"] == 0


async def test_changing_ones_mind_in_other_ways(yard: Yard) -> None:
    fpp = yard.fpp
    fpp.sequenced = {4001: 90}
    key = await yard.save(SNOW | {"low": 11})
    await yard.ask("run", key=key, seconds=300)
    # Another amount, and the end stays
    await yard.ask("set", key=key, amount=50)
    assert fpp.value() == 133
    # Off in the middle of it, and nothing comes back later
    await yard.go(60)
    await yard.ask("set", key=key, off=True)
    assert fpp.value() == 0
    assert yard.about(key) | {"until": None, "off": True} == yard.about(key)
    await yard.go(400)
    assert fpp.value() == 0
    # On for a while although it is off, then off again
    await yard.ask("run", key=key, seconds=120)
    assert fpp.value() == 133
    assert yard.about(key)["off"]
    await yard.go(119)
    assert fpp.value() == 133
    await yard.go(2)
    assert fpp.value() == 0
    assert fpp.ranges == {"4001-4001": 0}
    await yard.go(120)
    assert fpp.value() == 0
    # The same, but stopped early
    await yard.ask("run", key=key, seconds=120)
    await yard.ask("run", key=key, seconds=0)
    assert fpp.value() == 0
    # Back to the show, also from a run
    await yard.ask("run", key=key, seconds=120)
    await yard.ask("set", key=key, off=False)
    await yard.go(1.5)
    assert fpp.value() == 90
    assert not fpp.ranges
    await yard.go(300)
    assert fpp.value() == 90


async def test_run_never_starts_without_an_end(yard: Yard) -> None:
    fpp = yard.fpp
    key = await yard.save(SNOW)
    fpp.refuses = {LATER}
    assert not (await yard.ask("run", key=key, seconds=30))["success"]
    assert fpp.value() == 0
    # It turned on, but not everything worked.
    fpp.refuses = {"overlays/model/Snow/state"}
    assert not (await yard.ask("run", key=key, seconds=30))["success"]
    assert yard.about(key)["until"] is None
    # Presets that cannot be read are never replaced.
    fpp.refuses, fpp.file_of_presets = set(), None
    assert not (await yard.ask("run", key=key, seconds=30))["success"]
    assert fpp.file_of_presets is None
    assert fpp.value() == 0


async def test_presets_that_fpp_missed(yard: Yard) -> None:
    """FPP 9.5 does not see a file that changes twice in a second."""
    fpp = yard.fpp
    fpp.old = True
    key = await yard.save(SNOW)
    # Something else saves them in the same second as we do.
    fpp.known = {"commands": [MINE]}
    assert (await yard.ask("run", key=key, seconds=30))["success"]
    assert fpp.value() == 255
    await yard.go(32)
    assert fpp.value() == 0
    # With no way to end it, it does not even begin.
    for wrong in (
        {"commands": []},
        # An older preset with the same name, for another model
        {
            "commands": [
                {**one, "args": ["Heads", *one["args"][1:]]}
                for one in fpp.file_of_presets["commands"]
                if one != MINE
            ]
        },
    ):
        fpp.known, fpp.saved_at = wrong, 10**9
        fpp.requests.clear()
        answer = await yard.ask("run", key=key, seconds=30)
        assert "did not turn Snow machine off" in answer["error"]["message"]
        assert ("PUT", "overlays/model/Snow/pixel") not in fpp.requests
        assert fpp.value() == 0
        assert yard.about(key)["until"] is None


async def test_several_devices_at_once(yard: Yard) -> None:
    """Each has to end, also those that were set up within a second."""
    fpp = yard.fpp
    fpp.old = True
    keys = [
        await yard.save(SNOW | {"name": f"Fog {i}", "model": "Heads", "channel": i})
        for i in (1, 2, 3)
    ]
    assert fpp.known == fpp.file_of_presets
    for key in keys:
        await yard.ask("run", key=key, seconds=5)
        assert max(fpp.value(channel) for channel in (4101, 4102, 4103)) == 255
        await yard.go(8)
        assert [fpp.value(channel) for channel in (4101, 4102, 4103)] == [0, 0, 0]


async def test_channel_that_an_old_fpp_ignores(yard: Yard) -> None:
    fpp = yard.fpp
    fpp.old = True
    key = await yard.save(HEAD | {"channel": 7})
    answer = await yard.ask("run", key=key, seconds=3)
    assert "FPP 10 can" in answer["error"]["message"]
    assert yard.about(key)["until"] is None
    await yard.go(5)
    assert fpp.states["Heads"] == 0
    # Turning it off works in another way.
    await yard.ask("set", key=key, off=True)
    assert fpp.ranges == {"4107-4107": 0}


async def test_restarts(yard: Yard) -> None:
    hass, fpp, entry = yard.hass, yard.fpp, yard.entry
    snow = await yard.save(SNOW)
    heads = await yard.save(HEAD)
    await yard.ask("set", key=heads, off=True)
    assert fpp.ranges == {"4106-4106": 0}
    await yard.ask("run", key=snow, seconds=600)
    # Home Assistant sets it up again: FPP goes on, and both know when it ends.
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert yard.about(snow)["until"]
    # FPP restarts: the run is over, and the heads stay off.
    fpp.restart()
    await yard.go(61)
    assert yard.about(snow)["until"] is None
    assert fpp.value() == 0
    assert fpp.ranges == {"4106-4106": 0}


async def test_restart_between_two_questions(yard: Yard) -> None:
    """FPP starts again within seconds, and nobody sees it away."""
    fpp = yard.fpp
    fpp.state, fpp.up_at = "playing", dt_util.utcnow().timestamp() - 900
    key = await yard.save(SNOW)
    await yard.ask("set", key=key, off=True)
    await yard.go(10)
    fpp.restart()
    assert not fpp.ranges
    # Its answer after that is another one than before.
    fpp.state, fpp.up_at = "idle", dt_util.utcnow().timestamp()
    await yard.go(10)
    assert fpp.ranges == {"4001-4001": 0}


async def test_wishes_while_the_controller_is_off(yard: Yard) -> None:
    hass, fpp, entry = yard.hass, yard.fpp, yard.entry
    key = await yard.save(HEAD)
    await hass.config_entries.async_unload(entry.entry_id)
    assert (await yard.ask("set", key=key, off=True))["success"]
    assert yard.about(key)["off"]
    assert not fpp.ranges
    answer = await yard.ask("run", key=key, seconds=30)
    assert not answer["success"]
    assert "Turn on FPP first" in answer["error"]["message"]
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert fpp.ranges == {"4106-4106": 0}


async def test_controller_that_goes_away(yard: Yard, hass_ws_client) -> None:
    hass, fpp = yard.hass, yard.fpp
    key = await yard.save(SNOW)
    await yard.ask("run", key=key, seconds=600)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "fpp/effects"})
    assert (await client.receive_json())["success"]
    assert (await client.receive_json())["event"][yard.device]["online"]
    fpp.off = True
    for _ in range(6):
        await yard.go(10)
    event = (await client.receive_json())["event"][yard.device]
    assert not event["online"]
    # FPP goes on without anybody, as far as we know.
    assert event["effects"][0]["until"]
    # It had no power, so it starts with nothing.
    fpp.restart()
    fpp.off = False
    for _ in range(3):
        await yard.go(10)
    assert yard.effects.async_describe()[yard.device]["online"]
    assert yard.about(key)["until"] is None
    assert fpp.value() == 0


async def test_only_the_dimmer_of_a_head(yard: Yard) -> None:
    fpp = yard.fpp
    fpp.sequenced = {channel: 77 for channel in range(4101, 4117)}
    fpp.corner = "BR"
    key = await yard.save(HEAD)
    await yard.ask("set", key=key, off=True)
    assert [fpp.value(channel) for channel in (4105, 4106, 4107)] == [77, 0, 77]
    # Trying it out, with a model that FPP counts from its last channel
    await yard.ask("set", key=key, off=False)
    await yard.ask("run", key=key, seconds=3)
    assert [fpp.value(channel) for channel in (4105, 4106, 4107)] == [77, 255, 77]
    await yard.go(5)
    assert fpp.value(4106) == 77


async def test_three_channels_for_each_node(yard: Yard) -> None:
    key = await yard.save(SNOW | {"model": "Tree", "channel": 5})
    await yard.ask("run", key=key, seconds=30)
    assert [yard.fpp.value(channel) for channel in range(3, 8)] == [0, 0, 255, 0, 0]


async def test_dimming_leaves_them_alone(yard: Yard) -> None:
    fpp = yard.fpp
    snow = await yard.save(SNOW, undimmed=True)
    heads = await yard.save(HEAD, undimmed=True)

    def told() -> list[tuple[str, list[str]]]:
        found = [call for call in fpp.calls if call[0] in (LEAVE, DIM)]
        fpp.calls.clear()
        return found

    # The dimmer of a head may dim, pan and tilt not.
    assert told() == [(LEAVE, ["4001-4001"]), (LEAVE, ["4101-4105,4107-4116"])]
    assert yard.about(heads)["undimmed"]
    await yard.save(HEAD | {"channel": 1}, key=heads, undimmed=True)
    assert told() == [(DIM, ["4101-4105,4107-4116"]), (LEAVE, ["4102-4116"])]
    await yard.save(HEAD | {"channel": 1}, key=heads, undimmed=True)
    assert told() == []
    await yard.save(HEAD | {"channel": 1}, key=heads, undimmed=False)
    assert told() == [(DIM, ["4102-4116"])]
    assert (await yard.ask("remove", key=snow))["success"]
    assert told() == [(DIM, ["4001-4001"])]


async def test_changing_and_removing(yard: Yard) -> None:
    hass, fpp = yard.hass, yard.fpp
    key = await yard.save(SNOW)
    registry = er.async_get(hass)
    select = "select.fpp_snow_machine"
    amount = "number.fpp_snow_machine_amount"
    assert hass.states.get(select).state == "show"
    assert hass.states.get(amount).state == "100"
    # While it runs: it ends first, with the presets that it began with.
    await yard.ask("run", key=key, seconds=600)
    await yard.save(SNOW | {"name": "Blizzard"}, key=key)
    assert fpp.value() == 0
    assert fpp.states["Snow"] == 0
    names = [preset["name"] for preset in fpp.file_of_presets["commands"]]
    assert names[1:] == [
        "Home Assistant: Blizzard stops",
        "Home Assistant: Blizzard follows the show",
    ]
    await yard.go(700)
    assert fpp.states["Snow"] == 0
    # What is off moves to another channel.
    await yard.ask("set", key=key, off=True)
    await yard.save(SNOW | {"model": "Heads", "channel": 3}, key=key)
    assert fpp.ranges == {"4103-4103": 0}
    # The same name twice, and channels that are not there
    for wrong in (SNOW, HEAD | {"channel": 17}, HEAD | {"model": "Gone"}):
        assert not (await yard.ask("save", effect=wrong))["success"]
    assert not (await yard.ask("save", effect=HEAD | {"low": 9, "high": 8}))["success"]

    assert (await yard.ask("remove", key=key))["success"]
    assert fpp.file_of_presets == {"commands": [MINE], "more": 1}
    assert not fpp.ranges
    assert "effects" not in yard.entry.options
    assert registry.async_get(select) is None
    assert registry.async_get(amount) is None
    assert not (await yard.ask("set", key=key, off=True))["success"]


async def test_channel_without_a_model(yard: Yard) -> None:
    """It can be turned off, but FPP could not end a run."""
    fpp = yard.fpp
    fpp.sequenced = {5000: 255}
    relay = {"name": "Relay", "kind": "other", "channel": 5000}
    key = await yard.save(relay)
    assert not yard.about(key)["runs"]
    await yard.ask("set", key=key, off=True)
    assert fpp.value(5000) == 0
    answer = await yard.ask("run", key=key, seconds=30)
    assert "no model" in answer["error"]["message"]
    assert fpp.file_of_presets == {"commands": [MINE], "more": 1}
    assert yard.hass.states.get("number.fpp_relay_amount") is None


async def test_automations(yard: Yard) -> None:
    hass, fpp = yard.hass, yard.fpp
    await yard.save(SNOW)

    async def act(domain: str, action: str, entity: str, **data: Any) -> None:
        data["entity_id"] = entity
        await hass.services.async_call(domain, action, data, blocking=True)
        await hass.async_block_till_done(wait_background_tasks=True)

    player, select = "media_player.fpp", "select.fpp_snow_machine"
    minutes = {"minutes": 2}
    await act("fpp", "run_effect", player, name="snow MACHINE", duration=minutes)
    assert fpp.value() == 255
    state = hass.states.get(select)
    assert state.attributes["running"]
    assert state.attributes["runs_until"]
    await act("fpp", "stop_effect", player, name="Snow machine")
    assert fpp.value() == 0
    await act("fpp", "run_effect", player, name="Snow machine", duration=60, amount=20)
    assert fpp.value() == 52
    await act("select", "select_option", select, option="off")
    assert fpp.value() == 0
    assert hass.states.get(select).state == "off"
    assert not hass.states.get(select).attributes["running"]
    await act("number", "set_value", "number.fpp_snow_machine_amount", value=40)
    assert fpp.value() == 0
    with pytest.raises(HomeAssistantError, match="no effect called Fog"):
        await act("fpp", "run_effect", player, name="Fog", duration=60)

    # The check before the show, and the logs
    assert yard.effects.async_notes(yard.entry) == [
        "Snow machine is off, also during the show"
    ]
    assert yard.effects.async_notes in hass.data[DATA_CHECKS].notes_about
    texts = [one.text for one in hass.data[DATA_JOURNALS].get(yard.entry).happenings]
    assert texts == [
        "Snow machine runs for 2 minutes",
        "Snow machine stopped",
        "Snow machine runs for 1 minute",
        "Snow machine is off",
    ]


async def test_outlet(yard: Yard, hass_ws_client) -> None:
    """It is assigned in the same place as those of the controllers."""
    hass, fpp, entry = yard.hass, yard.fpp, yard.entry
    key = await yard.save(SNOW)
    hass.states.async_set("switch.snow", "off", {"friendly_name": "Snow outlet"})

    async def ask(kind: str, **data: Any) -> dict[str, Any]:
        client = await hass_ws_client(hass)
        await client.send_json_auto_id({"type": f"fpp/{kind}", **data})
        answer = await client.receive_json()
        if kind == "power":
            answer = (await client.receive_json())["event"][yard.device]
        await hass.async_block_till_done(wait_background_tasks=True)
        return answer

    device = {"device_id": yard.device, "effect": key}
    about = {"key": key, "name": "Snow machine", "kind": "snow"}
    assert (await ask("power"))["effects"] == [about | {"outlet": None}]
    assert (await ask("power/choose", **device, outlet="switch.snow"))["success"]
    assert (await ask("power"))["effects"] == [about | {"outlet": "switch.snow"}]
    assert yard.about(key)["outlet"] == "switch.snow"

    # Without power, a run makes no sense, and the show misses something.
    problem = "Snow machine has no power: Snow outlet is off"
    answer = await yard.ask("run", key=key, seconds=30)
    assert answer["error"]["message"] == problem
    assert fpp.value() == 0
    assert problem in controller_problems(hass, [entry])[0]
    # Not if it is to stay off anyway, or if nobody knows
    await yard.ask("set", key=key, off=True)
    assert problem not in controller_problems(hass, [entry])[0]
    await yard.ask("set", key=key, off=False)
    hass.states.async_set("switch.snow", "unavailable")
    assert problem not in controller_problems(hass, [entry])[0]
    assert (await yard.ask("run", key=key, seconds=30))["success"]
    # Changing the device keeps the outlet.
    await yard.save(SNOW | {"name": "Blizzard"}, key=key)
    assert yard.about(key)["outlet"] == "switch.snow"
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    (found,) = diagnostics["entry"]["options"]["effects"]
    assert found["outlet"] == "**REDACTED**"

    # Also while the controller is off, and for what always has power
    await hass.config_entries.async_unload(entry.entry_id)
    assert (await ask("power/choose", **device, outlet="always"))["success"]
    assert (await ask("power"))["effects"][0]["outlet"] == "always"
    assert (await ask("power/choose", **device, outlet=None))["success"]
    assert yard.about(key)["outlet"] is None
    wrong = await ask("power/choose", **device | {"effect": "gone"}, outlet=None)
    assert wrong["error"]["code"] == "not_found"


FOG = SNOW | {"name": "Fog", "kind": "fog", "presence": [YARD, DRIVE], "linger": 5}


async def test_only_while_someone_is_there(yard: Yard) -> None:
    hass, fpp = yard.hass, yard.fpp
    fpp.sequenced = {4001: 90}

    async def see(entity: str, state: str) -> None:
        hass.states.async_set(entity, state)
        await hass.async_block_till_done(wait_background_tasks=True)

    await see(YARD, "off")
    await see(DRIVE, "off")
    key = await yard.save(FOG)
    # Nobody is there, so nothing comes, whatever the sequence says.
    assert fpp.value() == 0
    assert yard.about(key)["waiting"] and yard.about(key)["seen"] is None
    select = "select.fpp_fog"
    assert hass.states.get(select).state == "show"
    assert hass.states.get(select).attributes["waiting"]
    # FPP restarts, and is told again.
    fpp.restart()
    await yard.go(61)
    assert fpp.value() == 0

    await see(YARD, "on")
    assert fpp.value() == 90
    assert not yard.about(key)["waiting"]
    await yard.go(900)
    assert fpp.value() == 90
    # Short detections one after the other, and the minutes count from the last one.
    await see(YARD, "off")
    await yard.go(200)
    await see(DRIVE, "on")
    await yard.go(4)
    await see(DRIVE, "off")
    await yard.go(295)
    assert fpp.value() == 90
    await yard.go(10)
    assert fpp.value() == 0
    assert yard.about(key)["waiting"]

    # Someone may want it all the same. Then it waits again.
    assert (await yard.ask("run", key=key, seconds=30))["success"]
    assert fpp.value() == 255
    await yard.go(35)
    assert fpp.value() == 0
    # A visitor who comes during a run
    await yard.ask("run", key=key, seconds=30)
    await see(YARD, "on")
    assert fpp.value() == 255
    await yard.go(35)
    assert fpp.value() == 90
    # One who leaves during a run
    await yard.ask("run", key=key, seconds=600)
    await see(YARD, "off")
    await yard.go(400)
    assert fpp.value() == 255
    await yard.go(210)
    assert fpp.value() == 0


async def test_someone_there_and_what_people_choose(yard: Yard) -> None:
    hass, fpp = yard.hass, yard.fpp
    fpp.sequenced = {4001: 90}

    async def see(entity: str, state: str) -> None:
        hass.states.async_set(entity, state)
        await hass.async_block_till_done(wait_background_tasks=True)

    await see(YARD, "on")
    await see(DRIVE, "off")
    key = await yard.save(FOG)
    assert fpp.value() == 90
    await see(YARD, "off")

    # Off is off, also with someone there.
    await yard.ask("set", key=key, off=True)
    await see(YARD, "on")
    assert fpp.value() == 0
    await yard.ask("set", key=key, off=False)
    assert fpp.value() == 90
    await see(YARD, "off")
    await yard.go(301)
    await yard.ask("set", key=key, off=True)
    await yard.ask("set", key=key, off=False)
    assert fpp.value() == 0

    # Without sensors, it follows the show again.
    await yard.save(FOG | {"presence": []}, key=key)
    assert fpp.value() == 90
    assert not fpp.ranges
    # With other ones, only these count. And removing it leaves nothing behind.
    await yard.save(FOG, key=key)
    assert fpp.value() == 0
    assert (await yard.ask("remove", key=key))["success"]
    assert not fpp.ranges
    assert fpp.value() == 90


async def test_nobody_there_and_something_goes_wrong(yard: Yard) -> None:
    hass, fpp, entry = yard.hass, yard.fpp, yard.entry
    fpp.sequenced = {4001: 90}

    async def see(entity: str, state: str) -> None:
        hass.states.async_set(entity, state)
        await hass.async_block_till_done(wait_background_tasks=True)

    for entity in (YARD, DRIVE):
        await see(entity, "off")
    key = await yard.save(FOG)
    assert fpp.value() == 0

    async def restart() -> None:
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

    # Home Assistant restarts, and the cameras come later. That is no visitor.
    for entity in (YARD, DRIVE):
        await see(entity, "unavailable")
    await restart()
    await yard.go(120)
    assert fpp.value() == 0
    await see(YARD, "off")
    await yard.go(600)
    assert fpp.value() == 0
    # Cameras that stay away must not spoil the show.
    await see(YARD, "unknown")
    await yard.go(290)
    assert fpp.value() == 0
    assert "none of its sensors" in yard.effects.async_notes(entry)[0]
    assert yard.about(key)["blind"]
    await yard.go(20)
    assert fpp.value() == 90
    await see(YARD, "off")
    await yard.go(1)
    assert fpp.value() == 0
    assert yard.effects.async_notes(entry) == []

    # Someone comes while Home Assistant is away.
    await hass.config_entries.async_unload(entry.entry_id)
    await see(YARD, "on")
    assert fpp.value() == 0
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert fpp.value() == 90
    await see(YARD, "off")
    await yard.go(301)
    assert fpp.value() == 0
    # FPP does not take it at first.
    fpp.refuses.add("overlays/range/4001-4001/0")
    await see(YARD, "on")
    await yard.go(1)
    assert fpp.value() == 0
    fpp.refuses.clear()
    await yard.go(61)
    assert fpp.value() == 90


async def test_sensors_that_do_not_fit(yard: Yard) -> None:
    for wrong in ({"presence": ["light.porch"]}, {"linger": 0}, {"linger": 61}):
        answer = await yard.ask("save", effect=FOG | wrong)
        assert answer["error"]["code"] == "invalid_format"


def suggested(yard: Yard) -> dict[str, list[str]]:
    """Return the models that the card asks about, by controller."""
    found = yard.hass.data[DATA_EFFECTS].async_suggestions()
    return {entry: [one["model"] for one in each] for entry, each in found.items()}


async def test_suggestions(yard: Yard, hass_ws_client) -> None:
    """What is called like a machine probably is one, until someone decides."""
    ours = yard.entry.entry_id
    assert yard.hass.data[DATA_EFFECTS].async_suggestions() == {
        ours: [{"model": "Snow", "name": "Snow", "kind": "snow", "channels": 1}]
    }
    yard.fpp.models += [("Porch_Fogger", 4200, 1), ("Moving_Head_2", 4301, 16)]
    yard.fpp.models += [("Snowman", 500, 1), ("Fog_Tree", 600, 300)]
    yard.fpp.nodes |= dict.fromkeys(("Porch_Fogger", "Moving_Head_2", "Snowman"), 1)
    yard.fpp.nodes["Fog_Tree"] = 3
    await yard.entry.runtime_data.system.async_refresh()
    assert suggested(yard) == {ours: ["Snow", "Porch_Fogger", "Moving_Head_2"]}
    await yard.save(SNOW)
    assert suggested(yard) == {ours: ["Porch_Fogger", "Moving_Head_2"]}

    client = await hass_ws_client(yard.hass)
    await client.send_json_auto_id(
        {"type": "fpp/effects/leave_out", "device_id": yard.device}
        | {"model": "Porch_Fogger"}
    )
    assert (await client.receive_json())["success"]
    assert suggested(yard) == {ours: ["Moving_Head_2"]}
    # Setting it up still works. Without a model, its channel says which one it is.
    await yard.save(HEAD | {"model": None, "channel": 4306})
    assert suggested(yard) == {}


async def test_suggested_once(yard: Yard, second: FakeFpp) -> None:
    """Each FPP has all models. The one that sends the channels is the right one."""
    second.models = [("SNOW", 4001, 1)]
    second.overlays["SNOW"] = {"isActive": 0, "ChannelCountPerNode": 1}
    other = await add(yard.hass, second)
    assert list(suggested(yard)) == [yard.entry.entry_id]  # The player
    second.models.append(("New", 1, 3))
    second.universes = [
        {"active": 1, "type": 1, "address": "192.0.2.8"}
        | {"startChannel": 3900, "channelCount": 512}
    ]
    await other.runtime_data.system.async_refresh()
    assert list(suggested(yard)) == [other.entry_id]
    # Setting it up on one of them is enough.
    await yard.save(SNOW)
    assert suggested(yard) == {}


async def test_card(yard: Yard, hass_ws_client) -> None:
    client = await hass_ws_client(yard.hass)
    await client.send_json_auto_id({"type": "fpp/effects"})
    assert (await client.receive_json())["success"]
    first = (await client.receive_json())["event"][yard.device]
    assert first["online"] and first["dims"] and first["leaves_out"]
    assert first["models"][:2] == [
        {"name": "Snow", "channels": 1, "single": True},
        {"name": "Heads", "channels": 16, "single": True},
    ]
    assert not first["models"][2]["single"]
    assert [one["model"] for one in first["suggestions"]] == ["Snow"]
    key = await yard.save(SNOW)
    while not (event := await client.receive_json())["event"][yard.device]["effects"]:
        pass
    assert event["event"][yard.device]["effects"] == [
        SNOW
        | {"key": key, "low": 1, "high": 255, "undimmed": False, "runs": True}
        | {"off": False, "amount": 100, "until": None, "missing": False}
        | {"outlet": None, "presence": [], "linger": 5}
        | {"waiting": False, "seen": None, "sees": False, "blind": False}
    ]
    json.dumps(event)
