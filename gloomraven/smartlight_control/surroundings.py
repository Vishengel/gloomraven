import re
from dataclasses import dataclass
from enum import StrEnum

from gloomraven.smartlight_control.light_effects import LightEffect


class Surroundings(StrEnum):
    """Where a scenario takes place, as far as its name gives away. Only the name, so nothing is spoiled."""

    FIRE = "fire"
    ICE = "ice"
    CRYPT = "crypt"
    TEMPLE = "temple"
    WATER = "water"
    CAVE = "cave"
    HIVE = "hive"
    FOREST = "forest"
    MOUNTAIN = "mountain"
    OTHERWORLD = "otherworld"
    CAMP = "camp"
    CITY = "city"


@dataclass(frozen=True)
class SurroundingsLight:
    title: str
    color: str  # Hex, like a scene's
    brightness: int  # Percentage
    effect: LightEffect
    # A scenario is in these surroundings when a word of its name starts with one of these, e.g. "icecrag" for "ice"
    keywords: tuple[str, ...]


# Checked in this order, so the first match wins: "Scorched Summit" is fire, not mountain. Subtle, like the phase scenes
SURROUNDINGS_LIGHTS: dict[Surroundings, SurroundingsLight] = {
    Surroundings.FIRE: SurroundingsLight(
        "Fire", "#ff5a1f", 45, LightEffect.FLICKER,
        ("infernal", "scorch", "burn", "volcan", "magma", "lava", "fire", "flame", "forge", "ember", "ash", "smoulder"),
    ),
    Surroundings.ICE: SurroundingsLight(
        "Ice", "#9fd6ff", 45, LightEffect.STEADY, ("frozen", "ice", "snow", "frost", "glacier", "cold", "winter")
    ),
    Surroundings.CRYPT: SurroundingsLight(
        "Crypt", "#7088a8", 35, LightEffect.BREATHE,
        ("crypt", "tomb", "barrow", "grave", "catacomb", "necropolis", "mausoleum", "ossuary", "burial"),
    ),
    Surroundings.TEMPLE: SurroundingsLight(
        "Temple", "#ffcf7a", 45, LightEffect.BREATHE,
        ("temple", "shrine", "sanctuary", "sanctum", "chapel", "altar", "cathedral", "monastery", "abbey"),
    ),
    Surroundings.WATER: SurroundingsLight(
        "Water", "#2f7fd0", 40, LightEffect.SHIMMER,
        ("cistern", "lake", "sea", "island", "depths", "harbo", "coast", "river", "flood", "sunken", "drown", "reef"),
    ),
    Surroundings.CAVE: SurroundingsLight(
        "Cave", "#2f9e8a", 35, LightEffect.SHIMMER,
        ("cave", "cavern", "grotto", "mine", "tunnel", "underground", "deep", "rift", "chasm", "trench", "sewer"),
    ),
    Surroundings.HIVE: SurroundingsLight(
        "Hive or nest", "#b5c23a", 35, LightEffect.SHIMMER, ("hive", "nest", "lair", "den")
    ),
    Surroundings.FOREST: SurroundingsLight(
        "Forest or swamp", "#5c8a3a", 40, LightEffect.SHIMMER,
        ("wood", "weald", "forest", "grove", "swamp", "marsh", "bog", "jungle", "thicket", "glade", "overgrown"),
    ),
    Surroundings.MOUNTAIN: SurroundingsLight(
        "Mountain", "#c9d8f0", 45, LightEffect.STEADY,
        ("mountain", "peak", "pass", "summit", "cliff", "crag", "ridge", "ascent", "highland"),
    ),
    Surroundings.OTHERWORLD: SurroundingsLight(
        "Otherworld", "#6a4cff", 35, LightEffect.BREATHE,
        ("plane", "void", "realm", "dream", "nightmare", "night", "shadow", "astral", "spirit", "ghost", "aether"),
    ),
    Surroundings.CAMP: SurroundingsLight(
        "Camp", "#ff9a4a", 45, LightEffect.FLICKER, ("camp", "encampment", "outpost", "village", "hamlet")
    ),
    Surroundings.CITY: SurroundingsLight(
        "City", "#e8a050", 45, LightEffect.STEADY,
        ("gloomhaven", "city", "square", "warehouse", "battlement", "market", "street", "manor", "mansion", "palace",
         "armory", "armoury", "prison", "pens", "dock", "keep", "fortress", "castle", "tower"),
    ),
}  # fmt: skip


def guess_surroundings(scenario: str) -> Surroundings | None:
    """Guess where a scenario takes place from the words of its name, like "#1 Black Barrow". None when unclear."""
    words = re.findall(r"[a-z]+", scenario.lower())
    for surroundings, light in SURROUNDINGS_LIGHTS.items():
        if any(word.startswith(keyword) for word in words for keyword in light.keywords):
            return surroundings
    return None
