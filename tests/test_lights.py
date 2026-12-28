"""Testing lights, ports, brightness, model lights and commands."""

from dataclasses import asdict

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.fpp import levels
from custom_components.fpp.testing import build_test

from .conftest import add
from .fake_fpp import LAST_CHANNEL, FakeFpp
from .harness import MockConfigEntry
from .test_init import PLAYER, call, later, state

SWITCH = "switch.fpp_test_lights"
TARGET = "select.fpp_test_which_lights"
PATTERN = "select.fpp_test_pattern"


def channels(first: int, last: int) -> set[int]:
    return set(range(first, last + 1))


async def test_lights_from_the_device_page(hass: HomeAssistant, fpp: FakeFpp) -> None:
    await add(hass, fpp)
    assert state(hass, SWITCH) == "off"
    assert hass.states.get(TARGET).attributes["options"] == [
        "All lights",
        "Port 2: Window, Wreath",
        "Port 3: Flood",
        "Port 4: Icicles",
        "Port 45A: Tree 1",
        "Port 45B: Tree 5",
        "Model: Matrix",
        "Model: Tree, Big",
        "Model: Window",
    ]
    # Choosing alone lights nothing.
    await call(hass, "select", "select_option", entity_id=PATTERN, option="red")
    assert fpp.test is None

    await call(hass, "switch", "turn_on", entity_id=SWITCH)
    await later(hass)
    assert state(hass, SWITCH) == "on"
    assert state(hass, "sensor.fpp_status") == "testing"
    assert fpp.test == ["1000", "RGB Single Color", "*", "#FF0000"]
    assert fpp.lit() == channels(1, LAST_CHANNEL)

    # Walk along the ports and models while the test runs.
    for option, expected in (
        ("Port 2: Window, Wreath", channels(1, 90)),
        ("Port 4: Icicles", channels(111, 119)),  # 9 pixels in groups of 3
        ("Port 45A: Tree 1", channels(120, 149)),
        ("Port 45B: Tree 5", channels(150, 179)),
        ("Model: Window", channels(1, 30)),
        ("Model: Tree, Big", channels(120, 149)),
    ):
        fpp.calls.clear()
        await call(hass, "select", "select_option", entity_id=TARGET, option=option)
        assert state(hass, TARGET) == option
        assert fpp.lit() == expected, option
        # The lights before go dark first.
        assert [name for name, _ in fpp.calls] == ["Test Stop", "Test Start"]
        await later(hass)

    await call(
        hass, "number", "set_value", entity_id="number.fpp_test_brightness", value=50
    )
    assert fpp.test[3] == "#800000"
    await call(hass, "switch", "turn_off", entity_id=SWITCH)
    await later(hass)
    assert fpp.test is None
    assert state(hass, SWITCH) == "off"


async def test_playback_shows_through_a_test(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.play("Halloween")
    fpp.test = ["1000", "RGB Single Color", "*", "#FF0000"]  # started in FPP itself
    await add(hass, fpp)
    assert state(hass, SWITCH) == "on"
    assert state(hass, PLAYER) == "playing"
    assert state(hass, "sensor.fpp_playlist") == "Halloween"


async def test_test_action(hass: HomeAssistant, fpp: FakeFpp) -> None:
    await add(hass, fpp)
    await call(hass, "fpp", "test_lights")
    assert fpp.test == [
        "1000",
        "Custom Chase",
        "*",
        "FF000000FF000000FF",
        "3",
    ]
    await call(
        hass,
        "fpp",
        "test_lights",
        ports="Port 4, 45b",
        models=["Window"],
        color=[255, 100, 0],
        speed=200,
        duration={"seconds": 30},
    )
    assert fpp.test[3] == "#FF6400"
    assert fpp.lit() == channels(1, 30) | channels(111, 119) | channels(150, 179)
    await later(hass, 20)
    assert fpp.test
    await later(hass, 31)
    assert fpp.test is None  # its time was up

    await call(hass, "fpp", "test_lights", ports=[2], duration="00:00:30")
    await call(hass, "fpp", "test_lights", ports=[2])  # replaces the one with an end
    await later(hass, 60)
    assert fpp.test
    await call(hass, "fpp", "stop_test")
    assert fpp.test is None

    with pytest.raises(ServiceValidationError, match="port 7"):
        await call(hass, "fpp", "test_lights", ports="7")
    with pytest.raises(ServiceValidationError, match='named "Moon"'):
        await call(hass, "fpp", "test_lights", models=["Moon"])
    assert fpp.test is None


async def test_rgbw_port(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """Never send a four-channel solid color: FPP 9 and older crash on it."""
    await add(hass, fpp)
    await call(hass, "fpp", "test_lights", ports="3", pattern="white")
    assert fpp.test == ["1000", "Custom Chase", "91-110", "000000FF", "4"]
    await call(hass, "fpp", "test_lights", ports="3", pattern="rgb_white_chase")
    assert fpp.test[3] == "FF00000000FF00000000FF00000000FF"
    # Mixed with RGB lights, it is treated as RGB.
    await call(hass, "fpp", "test_lights", ports="2,3", pattern="white")
    assert fpp.test[1:] == ["RGB Single Color", "1-30;31-90;91-110", "#FFFFFF"]


def test_dim_colors_stay_on() -> None:
    assert build_test(None, (255, 1, 0), 1, 1000)[3] == "#030100"


async def test_ports(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.ports = [
        {"name": "Port 1", "enabled": True, "status": True, "ma": 1500, "row": 1},
        {"name": "Port 2", "enabled": True, "status": True, "ma": 700, "row": 1},
        {"name": "Port 3", "enabled": True},  # a pin to switch it, no more
        {
            "name": "Port 33",
            "smartReceivers": True,
            "B": {"ma": 0, "enabled": False, "status": False},
        },
        {
            "name": "Port 45",
            "smartReceivers": True,
            "A": {"ma": 300, "enabled": False, "status": True},
        },
        {"name": "Port 34", "smartReceivers": True},  # nothing connected
    ]
    await add(hass, fpp)
    assert state(hass, "sensor.fpp_total_current") == "2.5"
    fuses = hass.states.get("binary_sensor.fpp_port_fuses")
    assert fuses.state == "on"
    assert fuses.attributes["tripped_ports"] == ["Port 33B"]

    # Pixels are set up on ports 2, 3 and 45, so the others are not of interest.
    registry = er.async_get(hass)
    assert registry.async_get("sensor.fpp_port_1_current").disabled
    assert registry.async_get("switch.fpp_port_33b_power").disabled
    assert state(hass, "sensor.fpp_port_2_current") == "0.7"
    assert state(hass, "switch.fpp_port_45a_power") == "off"
    assert registry.async_get("switch.fpp_port_34_power") is None
    await call(hass, "switch", "turn_on", entity_id="switch.fpp_port_45a_power")
    assert fpp.calls[-1] == ("Set Port Status", ["Port 45A", "true"])


async def test_reset_fuses(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """Only those that tripped, not those that someone turned off."""
    fpp.ports = [
        {"name": "Port 1", "enabled": False, "ma": 0, "status": False},
        {"name": "Port 2", "enabled": False, "ma": 0, "status": True},
        {"name": "Port 3", "enabled": True, "ma": 700, "status": True},
    ]
    await add(hass, fpp)
    # Something else trips just before someone presses the button.
    fpp.ports.append({"name": "Port 4", "enabled": False, "ma": 0, "status": False})
    before = len(fpp.calls)
    button = "button.fpp_reset_tripped_fuses"
    await call(hass, "button", "press", entity_id=button)
    assert fpp.calls[before:] == [
        ("Set Port Status", ["Port 1", "true"]),
        ("Set Port Status", ["Port 4", "true"]),
    ]
    await call(hass, "button", "press", entity_id=button)
    assert len(fpp.calls) == before + 2


async def test_no_fuses(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.ports = [{"name": "Port 1", "enabled": True, "ma": 1}]
    await add(hass, fpp)
    assert hass.states.get("button.fpp_reset_tripped_fuses") is None


async def test_upgrade_enables_entities(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.ports = [{"name": f"Port {n}", "enabled": True, "ma": 1} for n in (1, 2)]
    entry = MockConfigEntry(
        domain="fpp",
        title="FPP",
        unique_id=fpp.uuid,
        data={"url": fpp.url},
        minor_version=1,
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    by_integration = er.RegistryEntryDisabler.INTEGRATION
    before = {
        "cpu": ("sensor", by_integration),
        "memory": ("sensor", er.RegistryEntryDisabler.USER),
        "reboot": ("button", by_integration),
        "shutdown": ("button", by_integration),
        "command_Remote Falcon - Stop Listener": ("button", by_integration),
        "command_Switch To Remote Mode": ("button", by_integration),
        "port_port_1_current": ("sensor", by_integration),
        "port_port_2_current": ("sensor", by_integration),
        "port_port_2_power": ("switch", by_integration),
    }
    ids = {
        key: registry.async_get_or_create(
            domain,
            "fpp",
            f"{fpp.uuid}_{key}",
            config_entry=entry,
            disabled_by=disabled_by,
        ).entity_id
        for key, (domain, disabled_by) in before.items()
    }
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert {key for key, name in ids.items() if registry.async_get(name).disabled} == {
        "memory",  # the person's own choice
        "shutdown",
        "command_Switch To Remote Mode",
        "port_port_1_current",
    }
    # Registered by hand above, so without the amperes a new one shows in
    assert state(hass, ids["port_port_2_current"]) == "1"
    assert entry.minor_version == 2

    # It happens once. Later changes are left alone.
    registry.async_update_entity(ids["cpu"], disabled_by=by_integration)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert registry.async_get(ids["cpu"]).disabled


async def test_plain_controller(hass: HomeAssistant, fpp: FakeFpp) -> None:
    """No port monitoring and no plugin: no entities, and little polling."""
    await add(hass, fpp)
    assert hass.states.get("sensor.fpp_total_current") is None
    assert hass.states.get("binary_sensor.fpp_port_fuses") is None
    assert hass.states.get("number.fpp_brightness") is None
    fpp.requests.clear()
    await later(hass, 11)
    assert ("GET", "fppd/status") in fpp.requests
    assert ("GET", "fppd/ports") not in fpp.requests
    fpp.brightness = 80  # the plugin gets installed
    await later(hass, 61)
    assert state(hass, "number.fpp_brightness") == "80"


async def test_brightness_and_update(hass: HomeAssistant, fpp: FakeFpp) -> None:
    fpp.brightness = 174
    fpp.remote_git = "def"
    await add(hass, fpp)
    assert state(hass, "number.fpp_brightness") == "174"
    assert state(hass, "binary_sensor.fpp_fpp_update") == "on"
    await call(hass, "number", "set_value", entity_id="number.fpp_brightness", value=60)
    await later(hass)
    assert fpp.calls[-1] == ("Brightness", ["60"])
    assert state(hass, "number.fpp_brightness") == "60"


async def test_model_lights(hass: HomeAssistant, fpp: FakeFpp) -> None:
    entry = await add(hass, fpp, options={"model_lights": True})
    lights = hass.states.async_entity_ids("light")
    assert sorted(lights) == ["light.fpp_matrix", "light.fpp_window"]
    assert state(hass, "light.fpp_matrix") == "off"
    await call(
        hass,
        "light",
        "turn_on",
        entity_id="light.fpp_matrix",
        rgb_color=[0, 255, 0],
        brightness=128,
    )
    assert fpp.calls == [("Overlay Model Fill", ["Matrix", "Enabled", "#008000"])]
    await later(hass)
    light = hass.states.get("light.fpp_matrix")
    assert light.state == "on"
    assert light.attributes["rgb_color"] == (0, 255, 0)

    fpp.calls.clear()
    await call(
        hass, "light", "turn_on", entity_id="light.fpp_matrix", effect="Color Fade"
    )
    assert fpp.calls == [
        (
            "Overlay Model Effect",
            ["Matrix", "Enabled", "Color Fade", "#008000", "0", "Up"],
        )
    ]
    await later(hass)
    assert hass.states.get("light.fpp_matrix").attributes["effect"] == "Color Fade"

    fpp.calls.clear()
    await call(hass, "light", "turn_off", entity_id="light.fpp_matrix")
    assert fpp.calls == [
        ("Overlay Model Effect", ["Matrix", "Enabled", "Stop Effects"]),
        ("Overlay Model Clear", ["Matrix"]),
        ("Overlay Model State", ["Matrix", "Disabled"]),
    ]
    await later(hass)
    assert state(hass, "light.fpp_matrix") == "off"

    hass.config_entries.async_update_entry(entry, options={"model_lights": False})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert er.async_get(hass).async_get("light.fpp_matrix") is None


async def test_commands(hass: HomeAssistant, fpp: FakeFpp) -> None:
    await add(hass, fpp)

    async def run(command: str, arguments=None) -> list[str]:
        await call(hass, "fpp", "run_command", command=command, arguments=arguments)
        return fpp.calls[-1][1]

    # By name, in any order and case, with FPP's defaults for the rest
    fade = {"Duration": 30}
    assert await run("Brightness Fade", fade) == ["100", "30"]
    assert await run("GPIO", {"on": "Off", "pin": "P1-10"}) == ["P1-10", "Off"]
    assert await run("GPIO", ["P1-10", "On"]) == ["P1-10", "On"]
    for command, arguments, error in (
        ("GPIO", {"on": "Off"}, "needs the argument pin"),
        ("GPIO", {"pin": "1", "on": "On", "x": 1}, "no argument named x"),
        ("Nope", {"x": 1}, "no command named"),
    ):
        with pytest.raises(ServiceValidationError, match=error):
            await run(command, arguments)

    # A button for each command without arguments
    registry = er.async_get(hass)
    assert not registry.async_get("button.fpp_all_lights_off").disabled
    listener = registry.async_get("button.fpp_remote_falcon_stop_listener")
    assert not listener.disabled
    assert listener.entity_category == "config"
    assert registry.async_get("button.fpp_stop_now") is None
    assert registry.async_get("button.fpp_aes67_apply") is None
    await call(hass, "button", "press", entity_id="button.fpp_all_lights_off")
    assert fpp.calls[-1] == ("All Lights Off", [])


async def test_brightness_of_all(
    hass: HomeAssistant, fpp: FakeFpp, second: FakeFpp, monkeypatch
) -> None:
    """One level for a player and its remote, which keeps their difference."""
    monkeypatch.setattr(levels, "RETRY_DELAY", 0)
    every, own, other = (
        f"number.{name}"
        for name in (
            "fpp_brightness_of_all_controllers",
            "fpp_brightness",
            "garage_brightness",
        )
    )
    fpp.brightness = 100
    entry = await add(hass, fpp)
    assert hass.states.get(every) is None  # There is only one.
    second.brightness = 60
    second_entry = await add(hass, second)
    assert state(hass, every) == "100"
    assert hass.states.get("number.garage_brightness_of_all_controllers") is None

    async def dim(entity_id: str, value: int) -> tuple[int, int]:
        await call(hass, "number", "set_value", entity_id=entity_id, value=value)
        await later(hass)
        return fpp.brightness, second.brightness

    assert await dim(every, 50) == (50, 30)
    assert (state(hass, every), state(hass, own), state(hass, other)) == (
        "50",
        "50",
        "30",
    )
    # Rounding and turning everything off do not change the difference.
    assert await dim(every, 1) == (1, 1)
    assert await dim(every, 0) == (0, 0)
    assert await dim(every, 200) == (200, 120)

    # Changing one by itself does.
    assert await dim(other, 100) == (200, 100)
    assert state(hass, every) == "200"
    assert await dim(every, 100) == (100, 50)
    # Now the other one is the brightest.
    assert await dim(own, 25) == (25, 50)
    assert state(hass, every) == "50"
    assert await dim(every, 80) == (40, 80)

    # A remote that is away hears it when it is back.
    second.off = True
    await hass.config_entries.async_unload(second_entry.entry_id)
    assert state(hass, every) == "80"
    assert await dim(every, 40) == (20, 80)
    second.off = False
    await hass.config_entries.async_setup(second_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert second.brightness == 40
    assert state(hass, every) == "40"

    # Home Assistant restarts while everything is dark.
    assert await dim(every, 0) == (0, 0)
    store = hass.data[levels.DATA_LEVELS]
    known = {key: asdict(value) for key, value in store._known.items()}
    store._known = {key: levels.Levels(**value) for key, value in known.items()}
    assert await dim(every, 100) == (50, 100)

    # Someone should know when the player does not listen.
    fpp.running = False
    with pytest.raises(HomeAssistantError):
        await dim(every, 10)
    assert second.brightness == 10
    fpp.running = True
    await entry.runtime_data.hardware.async_refresh()
    await hass.config_entries.async_remove(second_entry.entry_id)
    await hass.async_block_till_done()
    assert second_entry.entry_id not in store._known[entry.entry_id].shares
