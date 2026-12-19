import re

from gloomraven.smartlight_control.surroundings import Surroundings, guess_surroundings

S = Surroundings

# Where each scenario of the Gloomhaven campaign takes place, by number only, so nothing is spoiled
GLOOMHAVEN_SURROUNDINGS: dict[int, Surroundings] = {
    1: S.CRYPT, 2: S.CRYPT, 3: S.CAMP, 4: S.CRYPT, 5: S.CRYPT,
    6: S.CRYPT, 7: S.CAVE, 8: S.CITY, 9: S.CAVE, 10: S.OTHERWORLD,
    11: S.CITY, 12: S.CITY, 13: S.TEMPLE, 14: S.ICE, 15: S.TEMPLE,
    16: S.MOUNTAIN, 17: S.WATER, 18: S.CAVE, 19: S.CRYPT, 20: S.CRYPT,
    21: S.FIRE, 22: S.TEMPLE, 23: S.CAVE, 24: S.CAVE, 25: S.ICE,
    26: S.WATER, 27: S.OTHERWORLD, 28: S.TEMPLE, 29: S.OTHERWORLD, 30: S.WATER,
    31: S.OTHERWORLD, 32: S.FOREST, 33: S.CITY, 34: S.FIRE, 35: S.CITY,
    36: S.CITY, 37: S.WATER, 38: S.CITY, 39: S.MOUNTAIN, 40: S.CAVE,
    41: S.CRYPT, 42: S.OTHERWORLD, 43: S.CAVE, 44: S.CAMP, 45: S.FOREST,
    46: S.MOUNTAIN, 47: S.CAVE, 48: S.FOREST, 49: S.FOREST, 50: S.OTHERWORLD,
    51: S.OTHERWORLD, 52: S.CRYPT, 53: S.CRYPT, 54: S.ICE, 55: S.FOREST,
    56: S.FOREST, 57: S.CITY, 58: S.FOREST, 59: S.FOREST, 60: S.CITY,
    61: S.WATER, 62: S.CRYPT, 63: S.FIRE, 64: S.WATER, 65: S.CAVE,
    66: S.WATER, 67: S.TEMPLE, 68: S.FOREST, 69: S.CAVE, 70: S.WATER,
    71: S.MOUNTAIN, 72: S.FOREST, 73: S.MOUNTAIN, 74: S.WATER, 75: S.CRYPT,
    76: S.HIVE, 77: S.CITY, 78: S.CRYPT, 79: S.TEMPLE, 80: S.CITY,
    81: S.TEMPLE, 82: S.FIRE, 83: S.OTHERWORLD, 84: S.CAVE, 85: S.TEMPLE,
    86: S.CAMP, 87: S.WATER, 88: S.WATER, 89: S.CITY, 90: S.OTHERWORLD,
    91: S.FOREST, 92: S.CITY, 93: S.WATER, 94: S.HIVE, 95: S.OTHERWORLD,
}  # fmt: skip

# The X-Haven campaigns whose scenarios are numbered as above
GLOOMHAVEN_CAMPAIGNS = frozenset({"Gloomhaven"})


def find_surroundings(scenario: str, campaign: str | None) -> Surroundings | None:
    """
    Where a scenario takes place: from the table above when it is a Gloomhaven one, like "#1 ..." or Secretariat's
    "#1", else guessed from its name. None when unclear.
    """
    if campaign in GLOOMHAVEN_CAMPAIGNS and (match := re.match(r"#(\d+)\b", scenario)):
        surroundings = GLOOMHAVEN_SURROUNDINGS.get(int(match.group(1)))
        if surroundings is not None:
            return surroundings
    return guess_surroundings(scenario)
