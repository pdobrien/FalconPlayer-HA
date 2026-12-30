"""The stand-ins for other makers' boards have to behave like the real ones."""

import json
import socket
import threading
from urllib.error import HTTPError
from urllib.request import urlopen

import aiohttp
import pytest

from .fake_boards import (
    FUSE_BLOWN,
    FUSE_GOOD,
    FUSE_OFF,
    Board,
    Falcon,
    FalconV3,
    Genius,
    ask_board,
    make,
    serve,
)
from .fake_fpp import FakeFpp

# From a real F16V4 with firmware 1.00, as recorded in xLights
FIRST = {"SD", "I", "U", "N", "O", "BR", "V", "WS", "WP"}
SECOND = {"T1", "T2", "V1", "V2", "PT", "FN", "C", "BS"}
# From a real F16V5, as recorded in ha-falcon-controller
V5 = {"N", "BR", "C", "T1", "T2", "PT", "V1", "V2"}


def _ask(board: Board, name: str, page: int = 0, kind: str = "Q", **values: int):
    question = {"T": kind, "M": name, "B": page, "E": 0, "I": 0, "P": values}
    answer = board.answer("POST", "/api", json.dumps(question))
    assert answer and answer[0] == 200
    return json.loads(answer[2])


def test_old_v4_keeps_its_temperatures_on_the_second_page() -> None:
    board = Falcon(kind="F16v4", paged=True)
    first, second = _ask(board, "ST"), _ask(board, "ST", 1)
    assert (first["F"], second["F"], first["R"]) == (0, 1, 200)
    assert first["P"].keys() >= FIRST and not first["P"].keys() & {"T1", "V1", "BS"}
    assert second["P"].keys() >= SECOND
    # FPP never sees the second one
    status = ask_board(board, "FV4")
    assert status["P"]["N"] == board.name and "T1" not in status["P"]


def test_v5_tells_all_at_once() -> None:
    board = Falcon(kind="F16v5")
    board.t1, board.testing = 51.4, True
    status = ask_board(board, "FV4")
    assert status["status_name"] == "Running" and status["F"] == 1
    assert status["P"].keys() >= V5
    assert (status["P"]["T1"], status["P"]["BS"], status["P"]["TS"]) == (514, 50, 1)


def test_f48_has_one_sensor() -> None:
    status = ask_board(Falcon(kind="F48v5"), "FV4")["P"]
    assert (status["BR"], status["T2"], status["V2"]) == (485, 0, 0)
    assert status["T1"] and status["V1"]


def test_falcon_ports_and_fuses() -> None:
    board = Falcon(kind="F48v5")
    pages = [_ask(board, "CQ", page) for page in range(3)]
    assert [page["F"] for page in pages] == [0, 0, 1]
    assert [port["p"] for page in pages for port in page["P"]["A"]] == [*range(48)]
    board.ports[3]["f"] = FUSE_BLOWN
    _ask(board, "FR", kind="S")
    assert board.ports[3]["f"] == FUSE_GOOD
    _ask(board, "TF", kind="S", P=3, R=0)
    assert board.ports[3]["f"] == FUSE_OFF
    _ask(board, "FT", kind="S", T=0)
    assert {port["f"] for port in board.ports} == {FUSE_OFF}


def test_receivers() -> None:
    board = Falcon(kind="F16v5")
    board.plug_in(13, "A")
    board.plug_in(13, "B")
    assert len(board.ports) == 12 + 8 and board.receivers_answer
    board.receivers_answer = False
    assert [port["X"] for port in board.ports] == [1] * 12 + [0] * 8
    board.receivers_answer = True
    assert board.receivers_answer
    board.blown_port = 3
    assert board.blown_port == 3 and board.ports[2]["f"] == FUSE_BLOWN
    board.blown_port = 0
    assert board.blown_port == 0


def test_v3_and_genius() -> None:
    status = ask_board(FalconV3("Shed"), "FV3")
    assert status == {
        "fv": "2.61",
        "n": "Shed",
        "p": "5",
        "a": "0",
        "m": "0",
        "u": "01:00:00",
        "v1": "12.1",
        "v2": "5.0",
        "@attributes": {"status_name": "Running"},
    }
    board = Genius("Roof")
    system = ask_board(board, "Genius")["system"]
    assert (system["friendly_name"], system["uptime_seconds"]) == ("Roof", 3600)
    board.without_system = True
    assert ask_board(board, "Genius") == {"status_name": "Running"}


@pytest.mark.parametrize("name", ["f16v3", "f16v4-old", "f48v5", "genius-pro32"])
def test_no_answer(name: str) -> None:
    board = make(name.replace("-", " "))
    board.password = True
    assert ask_board(board, board.ask)["status_name"] == "password"
    board.on = False
    assert ask_board(board, board.ask)["status_name"] == "unreachable"
    board.on, board.password = True, False
    # Not its own question: FPP asks for its status as if it were an FPP
    assert ask_board(board, "FPP")["status_name"] == "unknown"


def test_message_to_be_found() -> None:
    board = make("genius pro 16", "Roof")
    message = board.ping("192.0.2.7")
    assert message[:7] == b"FPPD\x04\xd6\x00" and len(message) == 7 + 214
    data = message[7:]
    assert data[2] == 0xA3 and data[8:12] == socket.inet_aton("192.0.2.7")
    texts = [data[at:].split(b"\0")[0] for at in (12, 77, 118)]
    assert texts == [b"Roof", b"2.3.12-0", b"Genius PRO 16"]


@pytest.mark.usefixtures("socket_enabled")
def test_on_the_network() -> None:
    board = make("f16v3", "<Shed>")
    server = serve(board, "127.0.0.1", 0)
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        assert b"css/falcon.css" in urlopen(f"{url}/").read()
        assert b"&lt;Shed&gt;" in urlopen(f"{url}/status.xml").read()
        page = urlopen(f"{url}/simulate", b"on=no&v1=9.5&name=x").read()
        assert b"&lt;Shed&gt;" in page
        assert (board.on, board.v1, board.name) == (False, 9.5, "<Shed>")
        with pytest.raises(OSError):
            urlopen(f"{url}/status.xml")
        urlopen(f"{url}/simulate", b"on=yes")
        with pytest.raises(HTTPError, match="404"):
            urlopen(f"{url}/api/state")
    finally:
        server.shutdown()
        server.server_close()
        # The last answer may still be on its way out.
        for thread in threading.enumerate():
            if "process_request_thread" in thread.name:
                thread.join(5)


async def test_through_fpp(fpp: FakeFpp) -> None:
    fpp.boards = {"10.0.0.7": Falcon("Garage"), "10.0.0.8": Genius("Roof")}
    fpp.boards["10.0.0.8"].on = False
    async with aiohttp.ClientSession(fpp.url) as session:
        async with session.get("/api/fppd/multiSyncSystems") as answer:
            systems = (await answer.json())["systems"]
        assert [(s["type"], s["address"]) for s in systems[-2:]] == [
            ("Falcon F16v5", "10.0.0.7"),
            ("Genius PRO 16", "10.0.0.8"),
        ]
        url = "/api/system/status?type=FV4&ip[]=10.0.0.7&ip[]=10.0.0.8"
        async with session.get(url) as answer:
            data = await answer.json()
    assert data["10.0.0.7"]["P"]["N"] == "Garage"
    assert data["10.0.0.8"]["status_name"] == "unreachable"
