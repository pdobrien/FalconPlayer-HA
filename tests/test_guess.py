"""Recognizing machines and moving heads by the names of their models."""

from __future__ import annotations

import pytest

from custom_components.fpp.api import parse_sent_channels
from custom_components.fpp.guess import guess_kind, readable


@pytest.mark.parametrize(
    ("name", "channels", "kind"),
    [
        ("Snow_Machine", 1, "snow"),
        ("SnowMachine2", 1, "snow"),
        ("SNOW", 1, "snow"),
        ("Roof Snow-Maker", 4, "snow"),
        ("Mega_Tree_Snow_Machine", 1, "snow"),
        ("Snow_Storm", 4, "snow"),
        ("Schneemaschine", 1, "snow"),
        ("Machine à neige", 1, "snow"),
        ("Fogger", 1, "fog"),
        ("FOG1", 1, "fog"),
        ("Graveyard_Fog", 2, "fog"),
        ("Hazer L", 2, "fog"),
        ("SmokeMachine", 1, "fog"),
        ("Nebelmaschine", 1, "fog"),
        ("Bubbler", 1, "bubbles"),
        ("Bubble_Machine_1", 1, "bubbles"),
        ("Moving Head 1", 16, "light"),
        ("MovingHead-L", 13, "light"),
        ("MH_2", 9, "light"),
        ("Mover 3", 16, "light"),
        ("Spot_1", 16, "light"),
        # Props with such a word in their name
        ("Snowman", 1, None),
        ("Snow_Flake_1", 16, None),
        ("Snowflake-3", 1, None),
        ("Let_it_Snow_Sign", 1, None),
        ("Snow Globe", 1, None),
        ("Snow", 300, None),
        ("Fog_Horn", 1, None),
        ("Smoke_Stack", 1, None),
        ("Bubble_Lights", 1, None),
        ("Spot 2", 1, None),
        ("Moving_Head_Group", 128, None),
        ("Moving Head", 1, None),
        ("Candy Cane", 50, None),
        ("", 1, None),
    ],
)
def test_names(name: str, channels: int, kind: str | None) -> None:
    assert guess_kind(name, channels) == kind


def test_pixels() -> None:
    """Three channels for each node are lights, unless the name is clear."""
    assert guess_kind("Snow", 3, 3) is None
    assert guess_kind("Snow machine", 3, 3) == "snow"


def test_readable() -> None:
    assert readable("Snow_Machine-1") == "Snow Machine 1"
    assert readable("movingHead2") == "Moving Head 2"
    assert readable("Porch fogger_2") == "Porch fogger_2"
    assert readable("___") == "___"
    assert len(readable("x" * 200)) == 60


def test_sent_channels() -> None:
    outputs = [
        {"enabled": 1, "type": "DMX-Pro", "startChannel": 4001, "channelCount": 24},
        {"enabled": 0, "type": "DMX-Open", "startChannel": 1, "channelCount": 512},
        {
            "enabled": 1,
            "type": "BBBSerial",
            "startChannel": 1,
            "outputs": [
                {"outputType": "DMX", "startChannel": 6001},
                {"outputType": "off", "startChannel": 1, "channelCount": 4096},
            ],
        },
        {"enabled": 1, "type": "BBB48String", "outputs": [{"portNumber": 0}]},
        {
            "enabled": 1,
            "type": "universes",
            "universes": [
                {"active": 1, "startChannel": 513, "channelCount": "512"},
                {"active": 0, "startChannel": 1, "channelCount": 512},
            ],
        },
    ]
    found = parse_sent_channels({"channelOutputs": outputs})
    assert found == [(4001, 4024), (6001, 6512), (513, 1024)]
    assert parse_sent_channels({}) == []
