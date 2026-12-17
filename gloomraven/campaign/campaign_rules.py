"""The campaign rules of Gloomhaven (1st edition) that Gloomraven needs, as Secretariat applies them."""

from math import ceil, floor

from gloomraven.data_model.ghs_game import GhsParty

# Checkmarks on the prosperity track after which the next level starts: level 2 needs more than 3
PROSPERITY_STEPS = [3, 8, 14, 21, 29, 38, 49, 63]
GLOOMHAVEN_EDITION = "gh"


def prosperity_checkmarks(party: GhsParty, edition: str | None) -> int:
    """Count the party's checkmarks, with those the sanctuary donations give (not on Secretariat's track)."""
    checkmarks = party.prosperity
    if party.envelope_b and edition == GLOOMHAVEN_EDITION:
        checkmarks += 1  # For opening envelope B, at 100 gold
        # One more per 50 gold up to 400 gold, then per 100 gold. Donations count in 10 gold
        if party.donations > 10:
            checkmarks += floor(min(party.donations - 10, 30) / 5)
        if party.donations > 40:
            checkmarks += floor((party.donations - 40) / 10)
    return checkmarks


def prosperity_level(checkmarks: int) -> int:
    return 1 + sum(checkmarks > step for step in PROSPERITY_STEPS)


def checkmarks_for_next_level(checkmarks: int) -> int | None:
    """Give the checkmarks the next prosperity level needs, or None at the highest level."""
    return next((step + 1 for step in PROSPERITY_STEPS if checkmarks <= step), None)


def shop_price_modifier(reputation: int) -> int:
    """Gold added to each item's price: -1 per 4 reputation from 3 up, +1 per 4 reputation from -3 down."""
    if reputation >= 0:
        return -ceil((reputation - 2) / 4)
    return -floor((reputation + 2) / 4)


# Experience needed for each level from level 2
LEVEL_EXPERIENCE = [45, 95, 150, 210, 280, 350, 420, 500]


def level_for_experience(experience: int) -> int:
    return 1 + sum(experience >= needed for needed in LEVEL_EXPERIENCE)
