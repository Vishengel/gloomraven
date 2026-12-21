from urllib.error import URLError

import pytest

from gloomraven.data_model.ghs_game import GhsMonster
from gloomraven.gloomhaven_app_clients.ghs_client import monster_decks
from gloomraven.gloomhaven_app_clients.ghs_client.monster_decks import (
    MonsterDeckLoader,
    MonsterDecks,
    MonsterEditionData,
)

# Trimmed from Secretariat's assets/data/gh.json: the bandits share a deck, the guard has one of its own
EDITION_DATA = MonsterEditionData.model_validate(
    {
        "edition": "gh",
        "monsters": [
            {"name": "bandit-guard", "deck": "guard"},
            {"name": "bandit-archer", "deck": "archer"},
            {"name": "inox-shaman"},
        ],
        "decks": [
            {"name": "guard", "abilities": [{"initiative": 15}, {"initiative": 30}, {"initiative": 50}]},
            {"name": "inox-shaman", "abilities": [{"initiative": 8}, {"initiative": 23}]},
        ],
    }
)


@pytest.mark.parametrize(
    ("monster", "expected"),
    [
        (GhsMonster(name="bandit-guard", edition="gh", abilities=[2, 0, 1], ability=0), 50),
        (GhsMonster(name="inox-shaman", edition="gh", abilities=[1, 0], ability=1), 8),
        (GhsMonster(name="bandit-guard", edition="gh", abilities=[2, 0, 1], ability=-1), None),
        (GhsMonster(name="bandit-archer", edition="gh", abilities=[0], ability=0), None),  # No data for its deck
        (GhsMonster(name="bandit-guard", edition="gh", abilities=[7], ability=0), None),
    ],
)
def test_the_initiative_comes_from_the_card_drawn(monster: GhsMonster, expected: int | None):
    actual = MonsterDecks(EDITION_DATA).get_initiative(monster)

    assert actual == expected


def test_a_failed_fetch_is_not_retried_at_once(monkeypatch: pytest.MonkeyPatch):
    urls: list[str] = []

    def fail(url: str, timeout: float):
        urls.append(url)
        raise URLError("refused")

    monkeypatch.setattr(monster_decks, "urlopen", fail)
    loader = MonsterDeckLoader("127.0.0.1", 4569)
    monster = GhsMonster(name="bandit-guard", edition="gh", abilities=[0], ability=0)

    actual = [loader.get_initiative(monster), loader.get_initiative(monster)]

    assert actual == [None, None]
    assert urls == ["http://127.0.0.1:4569/assets/data/gh.json"]
