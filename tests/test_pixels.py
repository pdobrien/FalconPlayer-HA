"""Counting the pixels that respond."""

from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest

from custom_components.fpp import pixels
from custom_components.fpp.pixels import DATA_PIXELS, PixelCounts, explain

from .conftest import add
from .fake_fpp import FakeFpp
from .test_init import call, state

BUTTON = "button.fpp_check_pixels"
SENSOR = "binary_sensor.fpp_pixels"

type Wait = Callable[[Callable[[], bool]], Awaitable[None]]


@pytest.mark.parametrize(
    ("found", "text"),
    [
        (0, "None of the 60 pixels respond."),
        (4, "4 of 60 pixels respond. It breaks in Window, after pixel 4."),
        (10, "10 of 60 pixels respond. It breaks after Window."),
        (35, "35 of 60 pixels respond. It breaks in Tree, string 2, after pixel 5."),
        (70, "70 pixels respond, 10 more than are set up."),
    ],
)
def test_explain(found: int, text: str) -> None:
    props = [("Window", 10), (None, 20), ("Tree-str-2", 30)]
    port = {"props": [{"name": name, "pixels": count} for name, count in props]}
    assert explain(port, found) == text


@pytest.fixture
async def board(hass: HomeAssistant, fpp: FakeFpp, monkeypatch: pytest.MonkeyPatch):
    """A controller that measures two of its ports, and one without pixels."""
    monkeypatch.setattr(pixels, "POLL", 0)
    fpp.scheduled = 0
    fpp.restart_flag = 0
    fpp.ports = [
        {"name": f"Port {n}", "enabled": True, "status": True, "ma": 5}
        for n in (2, 4, 9)
    ] + [{"name": "Port 3", "enabled": True, "status": True}]
    return await add(hass, fpp)


@pytest.fixture
def wait(hass: HomeAssistant) -> Wait:
    async def until(condition: Callable[[], bool]) -> None:
        for _ in range(500):
            await hass.async_block_till_done()
            if condition():
                return
        raise AssertionError("It never happened")

    return until


def describe(hass: HomeAssistant, entry: Any) -> dict[str, Any]:
    return hass.data[DATA_PIXELS].async_describe(entry, True)


async def count(
    hass: HomeAssistant, fpp: FakeFpp, entry: Any, wait: Wait, **found: int
) -> None:
    """Press the button, and let FPP find something."""
    await call(hass, "button", "press", entity_id=BUTTON)
    assert describe(hass, entry)["running"]
    await wait(lambda: entry.runtime_data.status.data.testing)
    for port in fpp.ports:
        port["pixelCount"] = found.get(port["name"].replace(" ", "").lower(), 0)
    fpp.test = None  # FPP stops by itself.
    await wait(lambda: not describe(hass, entry)["running"])
    await hass.async_block_till_done()


async def test_count(hass: HomeAssistant, fpp: FakeFpp, board, wait: Wait) -> None:
    assert describe(hass, board)["can"] == 2
    assert state(hass, SENSOR) == "unknown"
    await count(hass, fpp, board, wait, port2=30, port4=9)
    assert fpp.calls[-1] == ("Check Pixel Count", ["--ALL--", "2", "Log"])
    assert state(hass, SENSOR) == "off"
    result = describe(hass, board)
    assert (result["counted"], result["bad"], result["ports"]) == (2, 0, {})

    # Something broke. One or two pixels are within what FPP can tell.
    await count(hass, fpp, board, wait, port2=12, port4=7)
    assert state(hass, SENSOR) == "on"
    text = "12 of 30 pixels respond. It breaks in Wreath, after pixel 2."
    assert hass.states.get(SENSOR).attributes["problems"] == [f"Port 2: {text}"]
    assert describe(hass, board)["ports"]["2"] == {
        "fine": False,
        "normal": False,
        "text": text,
    }
    await call(hass, "button", "press", entity_id="button.fpp_check_show_now")
    notes = hass.states.get("sensor.fpp_show_check").attributes["notes"]
    assert f"FPP, Port 2: {text}" in notes

    # Someone knows why, and only hears about it when it changes.
    counts = hass.data[DATA_PIXELS]
    counts.async_set_normal(board, "2", True)
    assert state(hass, SENSOR) == "off"
    assert describe(hass, board)["ports"]["2"]["normal"]
    await count(hass, fpp, board, wait, port2=13, port4=9)
    assert state(hass, SENSOR) == "off"
    await count(hass, fpp, board, wait, port2=5, port4=9)
    assert counts.async_problems(board)[0].endswith("after pixel 5. Normally, 12 do.")
    counts.async_set_normal(board, "2", False)
    assert "Normally" not in counts.async_problems(board)[0]


async def test_stopped(hass: HomeAssistant, fpp: FakeFpp, board, wait: Wait) -> None:
    """A count that ends early has no result."""

    async def start() -> None:
        await call(hass, "button", "press", entity_id=BUTTON)
        await wait(lambda: board.runtime_data.status.data.testing)

    def ended() -> bool:
        return not describe(hass, board)["running"]

    await start()
    await call(hass, "switch", "turn_off", entity_id="switch.fpp_test_lights")
    await wait(ended)
    assert describe(hass, board)["note"].startswith("Stopped early. ")
    assert state(hass, SENSOR) == "unknown"

    # Visitors come.
    await start()
    fpp.scheduled = int(dt_util.utcnow().timestamp()) + 30
    await wait(ended)
    assert fpp.test is None
    assert "because of a show" in describe(hass, board)["note"]
    with pytest.raises(HomeAssistantError, match="during a show"):
        await call(hass, "button", "press", entity_id=BUTTON)
    fpp.scheduled = 0
    await board.runtime_data.status.async_refresh()

    await start()
    fpp.running = False
    await wait(ended)
    assert describe(hass, board)["note"] == "The controller stopped answering."


async def test_what_can_be_counted(
    hass: HomeAssistant, fpp: FakeFpp, board, hass_storage, hass_ws_client, wait: Wait
) -> None:
    """Long ports only with a recent FPP, and results only for the same setup."""
    client = await hass_ws_client(hass)

    async def send(kind: str, **data: Any) -> dict[str, Any]:
        message = {"type": f"fpp/wiring/{kind}", "entry_id": board.entry_id}
        await client.send_json_auto_id(message | data)
        return await client.receive_json()

    assert (await send("count"))["success"]
    await wait(lambda: board.runtime_data.status.data.testing)
    for port in fpp.ports:
        port["pixelCount"] = 1
    fpp.test = None
    await wait(lambda: not describe(hass, board)["running"])
    assert describe(hass, board)["bad"] == 2
    assert (await send("normal", port="2", normal=True))["success"]
    assert describe(hass, board)["bad"] == 1

    known = hass.data[DATA_PIXELS]._known[board.entry_id]
    hass_storage["fpp.pixels"] = {
        "version": 1,
        "key": "fpp.pixels",
        "data": {board.entry_id: pixels.asdict(known)},
    }
    again = PixelCounts(hass)
    await again.async_load()
    assert len(again.async_results(board)) == 2

    outputs = [
        {
            "portNumber": number,
            "virtualStrings": [
                {"description": "Long", "startChannel": 0, "pixelCount": 600}
            ],
        }
        for number in (1, 2)
    ]
    fpp.strings = {"channelOutputs": [{"enabled": 1, "outputs": outputs}]}
    await board.runtime_data.system.async_refresh()
    assert describe(hass, board)["counted"] == 0
    assert describe(hass, board)["can"] == 0
    answer = await send("count")
    assert "does not measure" in answer["error"]["message"]
    fpp.version = "10.5.1"
    await board.runtime_data.system.async_refresh()
    assert describe(hass, board)["can"] == 1

    await hass.config_entries.async_remove(board.entry_id)
    assert not hass.data[DATA_PIXELS]._known
