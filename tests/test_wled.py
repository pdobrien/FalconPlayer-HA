"""WLED boards in the show, from Home Assistant's own integration."""

from typing import Any

from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest

from custom_components.fpp.check import controller_problems
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics
from custom_components.fpp.power import DATA_POWER_UPS
from custom_components.fpp.wled import async_boards

from .conftest import add
from .fake_fpp import FakeFpp
from .harness import MockConfigEntry

KINDS = {
    "live_override": ("select", "0"),
    "info_leds_count": ("sensor", "300"),
    "wifi_rssi": ("sensor", None),  # turned off at first
    "main": ("light", "unavailable"),  # there is only one segment
    "segment": ("light", "off"),
}


class Wled:
    """A board, as the integration of Home Assistant sets it up."""

    def __init__(self, hass: HomeAssistant, name: str, mac: str) -> None:
        """Add its device and its entities."""
        self.hass = hass
        entry = MockConfigEntry(domain="wled", title=name, unique_id=mac)
        entry.add_to_hass(hass)
        self.device = (
            dr.async_get(hass)
            .async_get_or_create(
                config_entry_id=entry.entry_id, identifiers={("wled", mac)}, name=name
            )
            .id
        )
        self.registry = er.async_get(hass)
        self.ids = {
            kind: self.registry.async_get_or_create(
                domain,
                "wled",
                f"{mac}_{kind}",
                config_entry=entry,
                device_id=self.device,
                translation_key=kind,
                disabled_by=None if state else er.RegistryEntryDisabler.INTEGRATION,
            ).entity_id
            for kind, (domain, state) in KINDS.items()
        }
        self.show()

    def show(self, **states: str) -> None:
        """Tell what the board does."""
        for kind, (_, state) in KINDS.items():
            if value := states.get(kind, state):
                self.hass.states.async_set(self.ids[kind], value)

    def vanish(self) -> None:
        """Lose the board."""
        self.show(**dict.fromkeys(KINDS, "unavailable"))


@pytest.fixture
def arch(hass: HomeAssistant) -> Wled:
    """Return a board."""
    return Wled(hass, "Arch", "aabbccddeeff")


async def test_board(
    hass: HomeAssistant, fpp: FakeFpp, arch: Wled, freezer, hass_ws_client
) -> None:
    """Add a board to the show, and hear about its problems."""
    entry = await add(hass, fpp, options={"power_switch": "switch.porch"})
    client = await hass_ws_client(hass)

    async def ask(kind: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"fpp/{kind}", **data})
        while (answer := await client.receive_json(timeout=5))["type"] == "event":
            events.append(answer["event"][device]["boards"])
        return answer

    events: list[list[dict[str, Any]]] = []
    await client.send_json_auto_id({"type": "fpp/power"})
    assert (await client.receive_json())["success"]
    ((device, about),) = (await client.receive_json())["event"].items()
    assert about["boards"] == []

    def look() -> tuple[list[str], list[str]]:
        problems, notes, _ = controller_problems(hass, [entry])
        return problems, notes

    before = look()
    board = {"device_id": device, "board": arch.device}
    assert (await ask("wled", **board, part_of_show=True))["success"]
    assert events.pop() == [{"device": arch.device, "outlet": None, "on_since": None}]
    signal = arch.registry.async_get(arch.ids["wifi_rssi"])
    assert signal.disabled_by is None
    assert entry.options["power_switch"] == "switch.porch"
    assert look() == before

    # Its Wi-Fi
    hass.states.async_set(arch.ids["wifi_rssi"], "-60")
    assert look() == before
    hass.states.async_set(arch.ids["wifi_rssi"], "-81")
    assert look() == (before[0], [*before[1], "The Wi-Fi of Arch is weak (-81 dBm)"])
    hass.states.async_set(arch.ids["wifi_rssi"], "strange")
    assert look() == before

    # Someone plays with its effects.
    for option in ("1", "2"):
        arch.show(live_override=option)
        assert look()[0] == ["Arch ignores the show: its Live override is on"]
    arch.show(live_override="unknown")
    assert look() == before

    # Out of reach, but not for a moment
    arch.vanish()
    assert look() == before
    freezer.tick(31)
    assert look()[0] == ["Arch cannot be reached"]
    dr.async_get(hass).async_update_device(arch.device, name_by_user="Big arch")
    assert look()[0] == ["Big arch cannot be reached"]
    hass.set_state(CoreState.starting)
    assert look()[0] == []
    hass.set_state(CoreState.running)

    # With an outlet, it is clear why.
    hass.states.async_set("switch.arch", "off", {"friendly_name": "Arch outlet"})
    assert (await ask("power/choose", **board, outlet="switch.arch"))["success"]
    assert events.pop()[0]["outlet"] == "switch.arch"
    assert look()[0] == ["Big arch has no power: Arch outlet is off"]
    hass.states.async_set("switch.arch", "on", {"friendly_name": "Arch outlet"})
    await hass.async_block_till_done()
    assert hass.data[DATA_POWER_UPS].since("switch.arch")
    assert look()[0] == ["Big arch is still starting"]
    freezer.tick(301)
    assert look()[0] == ["Big arch cannot be reached"]
    assert (await ask("power/choose", **board, outlet="always"))["success"]
    assert look()[0] == ["Big arch cannot be reached"]
    # Adding it once more changes nothing.
    assert (await ask("wled", **board, part_of_show=True))["success"]
    assert entry.options["wled"] == [{"device": arch.device, "outlet": "always"}]
    arch.show()
    assert look() == before

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["options"]["wled"] == "**REDACTED**"

    # Something of someone else on its device, and one turned off on purpose
    arch.registry.async_update_entity(
        arch.ids["wifi_rssi"], disabled_by=er.RegistryEntryDisabler.USER
    )
    assert (await ask("wled", **board, part_of_show=True))["success"]
    assert arch.registry.async_get(arch.ids["wifi_rssi"]).disabled_by == "user"

    assert (await ask("wled", **board, part_of_show=False))["success"]
    assert "wled" not in entry.options

    for kind, wrong in (
        ("wled", {**board, "part_of_show": True, "device_id": "gone"}),
        ("wled", {**board, "part_of_show": True, "board": device}),
        ("wled", {**board, "part_of_show": True, "board": "gone"}),
        ("power/choose", {**board, "outlet": None}),
    ):
        assert (await ask(kind, **wrong))["error"]["code"] == "not_found"


async def test_gone_from_home_assistant(
    hass: HomeAssistant, fpp: FakeFpp, arch: Wled
) -> None:
    """A board that someone removed is not a problem, and one without entities is."""
    second = Wled(hass, "Star", "112233445566")
    options = {"wled": [{"device": arch.device}, {"device": second.device}]}
    entry = await add(hass, fpp, options=options)
    assert len(async_boards(hass, entry)) == 2
    for entity_id in second.ids.values():
        second.registry.async_remove(entity_id)
    dr.async_get(hass).async_remove_device(arch.device)
    assert [board.device for board in async_boards(hass, entry)] == [second.device]
    assert "Star cannot be reached" in controller_problems(hass, [entry])[0]
