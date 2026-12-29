"""Things that FPP knows nothing about, such as an FM transmitter."""

from typing import Any

from homeassistant.core import HomeAssistant

from custom_components.fpp.check import controller_problems
from custom_components.fpp.diagnostics import async_get_config_entry_diagnostics

from .conftest import add
from .fake_fpp import FakeFpp


async def test_things(hass: HomeAssistant, fpp: FakeFpp, hass_ws_client) -> None:
    """They have a name and an outlet, and count for the show if they should."""
    entry = await add(hass, fpp, options={"power_switch": "switch.porch"})
    hass.states.async_set("switch.radio", "off", {"friendly_name": "Radio outlet"})
    client = await hass_ws_client(hass)

    async def ask(kind: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"fpp/{kind}", **data})
        return await client.receive_json(timeout=5)

    await client.send_json_auto_id({"type": "fpp/power"})
    assert (await client.receive_json())["success"]
    ((device, about),) = (await client.receive_json())["event"].items()
    assert about["things"] == []

    radio = {"name": " FM transmitter ", "outlet": "switch.radio", "needed": True}
    strings = {"name": "Static strings", "outlet": None, "needed": False}

    async def change(thing: dict[str, Any] | None, **more: Any) -> dict[str, Any]:
        await client.send_json_auto_id(
            {"type": "fpp/power/thing", "device_id": device, "thing": thing, **more}
        )
        answers = [await client.receive_json(timeout=5) for _ in range(2)]
        assert [one["success"] for one in answers if one["type"] == "result"] == [True]
        ((about,),) = (
            one["event"].values() for one in answers if one["type"] == "event"
        )
        return about["things"]

    first = (await change(radio))[0]
    assert first["name"] == "FM transmitter"
    second = (await change(strings))[1]
    assert first["key"] != second["key"]
    # What else is chosen stays.
    assert entry.options["power_switch"] == "switch.porch"
    problem = "FM transmitter has no power: Radio outlet is off"
    assert problem in controller_problems(hass, [entry])[0]

    # Not needed, or just not known
    found = await change({**radio, "needed": False}, key=first["key"])
    assert [thing["name"] for thing in found] == ["FM transmitter", "Static strings"]
    assert problem not in controller_problems(hass, [entry])[0]
    await change(radio, key=first["key"])
    hass.states.async_set("switch.radio", "unavailable")
    assert problem not in controller_problems(hass, [entry])[0]

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["options"]["things"] == "**REDACTED**"

    assert await change(None, key=first["key"]) == [second]
    assert await change(None, key=second["key"]) == []
    assert "things" not in entry.options

    for wrong in (
        {"device_id": "gone", "thing": radio},
        {"device_id": device, "key": first["key"], "thing": None},
    ):
        assert (await ask("power/thing", **wrong))["error"]["code"] == "not_found"
    for bad in ({"name": "  "}, {"outlet": "lock.door"}):
        answer = await ask("power/thing", device_id=device, thing=radio | bad)
        assert answer["error"]["code"] == "invalid_format"
