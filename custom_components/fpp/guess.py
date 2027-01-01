"""Recognizes snow machines, moving heads and the like by the names of their models.

FPP only knows the name and the channels of a model. But people call things what they
are. This only suggests: a person decides, and sees what it is about before that.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .api import FppLights

SNOW, FOG, BUBBLES, LIGHT = "snow", "fog", "bubbles", "light"

# More channels than that are many pixels, whatever they are called.
MOST_CHANNELS = 64
# With a name that could also be a prop
FEW_CHANNELS = 16
# Pan, tilt, a dimmer and a color at least, and most have many more
HEAD_CHANNELS = 4
DMX_LIGHT_CHANNELS = 8


@dataclass(frozen=True, slots=True)
class _Words:
    """What people call one kind of device."""

    # Written in one word or more, these mean nothing else.
    sure: tuple[str, ...]
    # These count as a word of their own, and only without one of the others.
    maybe: frozenset[str] = frozenset()
    unless: frozenset[str] = frozenset()


# Props that have weather or a machine in their name, but are lights
_PROPS = frozenset(
    [
        "arch",
        "arches",
        "letter",
        "letters",
        "matrix",
        "pixel",
        "pixels",
        "sign",
        "string",
        "strings",
        "text",
        "tree",
        "trees",
        "tune",
        "wall",
        "word",
        "words",
    ]
)
_KNOWN = {
    SNOW: _Words(
        sure=(
            *("snowmachine", "snowmaker", "snowmaking", "snowblower", "snowgun"),
            *("snowcannon", "snowjet", "snowstorm", "snowmaster", "snowgenerator"),
            *("snoweffect", "snowfx", "flurrymachine", "schneemaschine"),
            *("schneekanone", "sneeuwmachine", "machineaneige", "canonaneige"),
        ),
        maybe=frozenset({"snow", "sno", "flurry", "flurries", "blizzard"}),
        unless=_PROPS
        | frozenset(
            [
                "angel",
                "angels",
                "ball",
                "balls",
                "bank",
                "bear",
                "boy",
                "drift",
                "fall",
                "family",
                "flake",
                "flakes",
                "girl",
                "globe",
                "globes",
                "kid",
                "kids",
                "king",
                "man",
                "men",
                "mobile",
                "owl",
                "people",
                "plow",
                "princess",
                "queen",
                "shovel",
                "village",
                "white",
            ]
        ),
    ),
    FOG: _Words(
        sure=(
            *("fogmachine", "fogmaker", "fogger", "fogstorm", "fogjet", "fogcannon"),
            *("foggenerator", "fogeffect", "fogfx", "groundfog", "lowfog", "lowlying"),
            *("hazemachine", "hazer", "fazemachine", "fazer", "smokemachine"),
            *("smokemaker", "smokegenerator", "dryice"),
            *("nebelmaschine", "hazemaschine", "rookmachine", "mistmachine"),
            *("machineafumee", "machineabrouillard"),
        ),
        maybe=frozenset(
            {"fog", "haze", "faze", "smoke", "smoker", "mist", "geyser", "nebel"}
        ),
        unless=_PROPS
        | frozenset(
            [
                "alarm",
                "bear",
                "chimney",
                "detector",
                "horn",
                "lamp",
                "light",
                "lights",
                "ring",
                "rings",
                "stack",
                "stacks",
                "train",
            ]
        ),
    ),
    BUBBLES: _Words(
        sure=(
            *("bubblemachine", "bubblemaker", "bubbler", "bubbleblower"),
            *("bubblegenerator", "bubblemaster", "bubbleeffect", "bubblefx"),
            *("seifenblasenmaschine", "bellenblaasmachine", "machineabulles"),
        ),
        maybe=frozenset({"bubble", "bubbles"}),
        unless=_PROPS
        | frozenset(
            [
                "bulb",
                "bulbs",
                "candle",
                "candles",
                "fish",
                "gum",
                "lamp",
                "light",
                "lights",
                "tube",
                "tubes",
            ]
        ),
    ),
    LIGHT: _Words(
        sure=(
            *("movinghead", "movinglight", "movingspot", "movingbeam", "movingwash"),
            *("movingyoke", "moverhead", "beamhead", "headmover", "sharpy"),
            "lyrebeam",
        ),
        maybe=frozenset(
            {"mh", "mhs", "mhead", "mheads", "mover", "movers", "lyre", "lyres"}
        ),
        unless=_PROPS,
    ),
}
# Any light can be one, so only with as many channels as no other light has.
_DMX_LIGHTS = frozenset({"beam", "beams", "spot", "spots", "wash", "washes"})

_PARTS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_ACCENTS = str.maketrans("àâäçéèêëîïôöùûü", "aaaceeeeiioouuu")


def split(name: str) -> list[str]:
    """Return the words of a name such as Snow_Machine-1 or MovingHead2."""
    return _PARTS.findall(name.lower() if name.isupper() else name)


def readable(name: str) -> str:
    """Return the name of a model as a person would write it.

    xLights and FPP have no spaces there.
    """
    if " " in name.strip():
        return name.strip()[:60]
    words: list[str] = []
    for word in re.split(r"[_\-.]+", name):
        words += split(word) if re.search(r"[a-z][A-Z]|[a-z]\d", word) else [word]
    plain = " ".join(filter(None, words))
    return (plain[:1].upper() + plain[1:])[:60] or name[:60]


def guess_kind(name: str, channels: int, per_node: int = 1) -> str | None:
    """Return what a model probably is, or None if it is a prop like others."""
    if channels > MOST_CHANNELS:
        return None
    words = [
        word.translate(_ACCENTS) for word in map(str.lower, split(_plain_case(name)))
    ]
    # "Snow machine", "Snow_Machine_2" and "snowmachine" are all the same.
    joined = "".join(word for word in words if not word.isdigit())
    for kind, known in _KNOWN.items():
        if any(name in joined for name in known.sure) and (
            kind != LIGHT or channels >= HEAD_CHANNELS
        ):
            return kind
    # Pixels have more channels for each node, and machines do not.
    if per_node != 1:
        return None
    found = set(words)
    for kind, known in _KNOWN.items():
        if not found & known.maybe or found & known.unless:
            continue
        if kind == LIGHT:
            if channels >= HEAD_CHANNELS:
                return kind
        elif channels <= FEW_CHANNELS:
            return kind
    if channels >= DMX_LIGHT_CHANNELS and found & _DMX_LIGHTS and not found & _PROPS:
        return LIGHT
    return None


def guess_of(model: FppLights) -> str | None:
    """Return what a model of FPP probably is."""
    if not model.ranges:
        return None
    channels = sum(last - first + 1 for first, last in model.ranges)
    return guess_kind(model.name, channels, model.channels_per_node)


def _plain_case(name: str) -> str:
    """Keep letters with accents together with the others of their word."""
    return "".join(
        char.lower().translate(_ACCENTS) if not char.isascii() else char
        for char in name
    )
