from pathlib import Path

import pytest

from gloomraven.campaign.campaign_tracker import CampaignTracker
from gloomraven.data_model.ghs_game import GhsGame, GhsScenario

FIXTURE = Path(__file__).parents[1] / "fixtures" / "ghs" / "game.json"


@pytest.fixture
def game() -> GhsGame:
    return GhsGame.model_validate_json(FIXTURE.read_text())


def test_party(game: GhsGame):
    tracker = CampaignTracker()

    tracker.on_game(game)
    actual = tracker.get_party()

    assert actual is not None
    assert actual.name == "Party People"
    assert (actual.prosperity_ticks, actual.prosperity_level, actual.next_level_at) == (4, 2, 9)
    assert actual.shop_modifier == -1
    assert actual.donations_gold == 100
    assert [character.name for character in actual.characters] == ["Grimbold", "Scoundrel"]
    assert actual.characters[0].experience == 52
    assert actual.characters[1].absent is True


def test_gains_of_a_finished_scenario(game: GhsGame):
    tracker = CampaignTracker()
    in_scenario = game.model_copy(deep=True)
    in_scenario.scenario = GhsScenario(index="2", edition="gh")
    tracker.on_game(in_scenario)
    brute = in_scenario.characters[0]
    brute.loot = 4
    brute.treasures = ["7"]
    brute.experience = 5
    tracker.on_game(in_scenario)
    finished = game.model_copy(deep=True)
    progress = finished.characters[0].progress
    assert progress is not None
    progress.gold += 8
    progress.experience += 11
    progress.battle_goals += 1

    tracker.on_game(finished)
    actual = tracker.last_scenario

    assert actual is not None
    assert actual.scenario == "2"
    assert actual.name == "#2 Barrow Lair"
    gains = actual.characters[0]
    assert (gains.gold_gained, gains.experience_gained, gains.battle_goal_checks_gained) == (8, 11, 1)
    assert gains.scenario_experience == 5
    assert gains.loot == ["4 coins", "treasure 7"]
    assert actual.characters[1].gold_gained == 0


def test_no_gains_without_a_scenario(game: GhsGame):
    tracker = CampaignTracker()

    tracker.on_game(game)

    assert tracker.last_scenario is None
