"""The file for a problem report, and what must never be in it."""

import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
import yaml

from custom_components.fpp import report
from custom_components.fpp.journal import DATA_JOURNALS
from custom_components.fpp.report import Cleaner

from .conftest import add
from .fake_fpp import FakeFpp


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        ("Cannot connect to 192.168.7.41:80", "Cannot connect to <address 1>:80"),
        ("10.1.2.3.", "<address 1>."),
        ("fe80::1c2:3d4 and FE80::1C2:3D4", "<address 1> and <address 1>"),
        ("http://pat:pw@tree.example.org:8080/api/x", "http://<address 1>/api/x"),
        ("wss://my-yard.ui.nabu.casa/x", "wss://<address 1>/x"),
        ("Porch.local, yard.tail1234.ts.net", "<address 1>, <address 2>"),
        ("https://smiths.remotefalcon.com", "https://<address 1>"),
        ("someone.else+x@example.com wrote", "<mail> wrote"),
        ("AA:bb:CC:00:11:22", "<device 1>"),
        ("session=a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6", "session=<removed>"),
        ("the word is hunter22", "the word is <removed>"),
        # These help, and tell nothing.
        ("FPP 10.5.1 at 12:30:15 on 2026-12-31", None),
        ("2026.10.17.01, 1.2.3.4.5 and 127.0.0.1", None),
        ("https://github.com/x and https://remotefalcon.com/y", None),
        ("Carol_of_the_Bells_and_12_other_songs_2026.fseq", None),
        ("ChristmasEveSarajevoTransSiberian.fseq", None),
    ],
)
def test_clean(text: str, clean: str | None) -> None:
    assert Cleaner(["hunter22", "abc"]).clean(text) == (clean or text)


async def test_report(
    hass: HomeAssistant,
    fpp: FakeFpp,
    second: FakeFpp,
    hass_ws_client,
    hass_client_no_auth,
) -> None:
    """Everything that helps, from one tap to the file."""
    assert await async_setup_component(hass, "system_log", {})
    hass.config.latitude, hass.config.longitude = 38.123456, -77.654321
    secrets = {
        "username": "yardowner",
        "password": 'quo"ted-secret',
        "url": f"http://127.0.0.1:{fpp.port}/",
    }
    entry = await add(hass, fpp)
    hass.config_entries.async_update_entry(
        entry,
        data={**entry.data, **secrets},
        options=entry.options
        | {"remote_falcon_token": "the-token-1", "remote_falcon_secret": "sec-1"},
    )
    await add(hass, second)
    second.off = True
    hass.data[DATA_JOURNALS].async_add(
        entry, "fpp", True, "Lost 10.9.8.7 with the-token-1", always=True
    )
    logging.getLogger("custom_components.fpp.api").error(
        "No answer from 10.9.8.7 for %s at 38.123456", secrets["password"]
    )
    logging.getLogger("homeassistant.components.other").error("Not about this")
    await hass.async_block_till_done()

    client = await hass_ws_client(hass)
    card = {
        "browser": "Firefox/140, Linux",
        "blocks": ["show"],
        "errors": ["x (line 1)"],
    }
    await client.send_json_auto_id(
        {"type": "fpp/report", "told": "Broken since 10.9.8.7", "card": card}
    )
    made = (await client.receive_json())["result"]
    assert made["versions"].splitlines()[0].startswith("FalconPlayer-HA 0.")
    assert "Player: FPP " in made["versions"]
    assert made["told"] == "Broken since <address 1>"
    assert made["versions"].endswith("Browser: Firefox/140, Linux")

    # The browser gets it with a signed address, and nobody without one.
    web = await hass_client_no_auth()
    assert (await web.get(made["path"])).status == 401
    await client.send_json_auto_id({"type": "auth/sign_path", "path": made["path"]})
    path = (await client.receive_json())["result"]["path"]
    answer = await web.get(path)
    assert answer.status == 200
    assert made["name"] in answer.headers["Content-Disposition"]
    text = await answer.text()
    assert len(text.encode()) == made["size"]

    data = json.loads(text)
    assert data["told"] == "Broken since <address 1>"
    assert data["card"] == card
    assert [one["name"] for one in data["controllers"]] == ["FPP", "Garage"]
    first = data["controllers"][0]
    assert first["logs"][-1].endswith("! FPP (fpp): Lost <address 1> with <removed>")
    assert first["diagnostics"]["status"]
    (logged,) = data["home_assistant_log"]
    assert logged["message"] == [
        "No answer from <address 1> for <removed> at <removed>"
    ]
    for secret in ("10.9.8.7", "the-token-1", "sec-1", "yardowner", "ted-secret"):
        assert secret not in text
    assert "38.123456" not in text
    assert "77.654321" not in text


async def test_broken_controller(
    hass: HomeAssistant, fpp: FakeFpp, hass_ws_client, monkeypatch
) -> None:
    """What does not work is just when people need it."""
    entry = await add(hass, fpp)

    async def fail(*_: Any) -> None:
        raise KeyError("something")

    monkeypatch.setattr(report, "async_get_config_entry_diagnostics", fail)
    made = await hass.data[report.DATA_REPORTS].async_make(hass, "", {})
    _, key, _ = urlsplit(made["path"]).path.removeprefix("/api/fpp/").split("/")
    _, text = hass.data[report.DATA_REPORTS].get(key)
    assert json.loads(text)["controllers"][0]["diagnostics"] == "KeyError: 'something'"

    assert await hass.config_entries.async_unload(entry.entry_id)
    made = await hass.data[report.DATA_REPORTS].async_make(hass, "", {})
    assert "off or cannot be reached" in made["versions"]


async def test_only_for_administrators(
    hass: HomeAssistant,
    fpp: FakeFpp,
    hass_ws_client,
    hass_client,
    hass_read_only_access_token,
) -> None:
    await add(hass, fpp)
    made = await hass.data[report.DATA_REPORTS].async_make(hass, "", {})
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": "fpp/report"})
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
    assert (
        await (await hass_client(hass_read_only_access_token)).get(made["path"])
    ).status == 403
    web = await hass_client()
    assert (await web.get("/api/fpp/report/nothing/x.json")).status == 404


def test_forms() -> None:
    """The card fills in fields that have to be there."""
    root = Path(__file__).parent.parent
    card = (root / "custom_components/fpp/www/fpp-card.js").read_text()
    for name, fields in (
        ("bug_report", {"what", "versions"}),
        ("feature_request", set()),
    ):
        assert f"{name}.yml" in card
        form = yaml.safe_load((root / f".github/ISSUE_TEMPLATE/{name}.yml").read_text())
        ids = {one["id"] for one in form["body"] if "id" in one}
        assert fields <= ids
        assert all(f"{field}:" in card for field in fields)
