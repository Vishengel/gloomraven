import pytest

from gloomraven.campaign.campaign_rules import (
    checkmarks_for_next_level,
    prosperity_checkmarks,
    prosperity_level,
    shop_price_modifier,
)
from gloomraven.data_model.ghs_game import GhsParty


@pytest.mark.parametrize(
    ("checkmarks", "expected_level", "expected_next"),
    [(0, 1, 4), (3, 1, 4), (4, 2, 9), (63, 8, 64), (64, 9, None)],
)
def test_prosperity_level(checkmarks: int, expected_level: int, expected_next: int | None):
    assert prosperity_level(checkmarks) == expected_level
    assert checkmarks_for_next_level(checkmarks) == expected_next


@pytest.mark.parametrize(
    ("donations", "envelope_b", "expected"),
    [
        (9, False, 2),  # 90 gold: nothing yet
        (10, True, 3),  # 100 gold opens envelope B
        (15, True, 4),  # 150 gold
        (40, True, 9),  # 400 gold
        (50, True, 10),  # 500 gold
    ],
)
def test_donations_give_checkmarks(donations: int, envelope_b: bool, expected: int):
    party = GhsParty(prosperity=2, donations=donations, envelope_b=envelope_b)

    assert prosperity_checkmarks(party, "gh") == expected


@pytest.mark.parametrize(
    ("reputation", "expected"),
    [(0, 0), (2, 0), (3, -1), (6, -1), (7, -2), (-2, 0), (-3, 1), (-7, 2), (20, -5)],
)
def test_shop_price_modifier(reputation: int, expected: int):
    assert shop_price_modifier(reputation) == expected
