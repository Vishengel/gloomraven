from pathlib import Path

import pytest

from gloomraven.campaign.reminders import ReminderBook
from gloomraven.campaign.scenario_book import EditionData, ScenarioBook, ScenarioData
from gloomraven.data_model.ghs_game import GhsGame, GhsParty, GhsScenario

FIXTURE = Path(__file__).parents[1] / "fixtures" / "ghs" / "game.json"

# Made-up scenarios and achievements, in Secretariat's format
BOOK = ScenarioBook(
    EditionData(
        edition="gh",
        scenarios=[
            ScenarioData(index="1", edition="gh", initial=True, unlocks=["2", "3"]),
            ScenarioData(index="2", edition="gh", unlocks=["4"], blocks=["3"]),
            ScenarioData(index="3", edition="gh", requirements=[{"global": ["!a-global-feat"]}]),
            ScenarioData(index="4", edition="gh", requirements=[{"party": ["a-party-feat"]}, {"global": ["count:2"]}]),
            ScenarioData(index="5", edition="gh"),
        ],
    )
)


def _party(completed: list[str], party: list[str] | None = None, global_: list[str] | None = None) -> GhsParty:
    return GhsParty(
        scenarios=[GhsScenario(index=index, edition="gh") for index in completed],
        achievements_list=party or [],
        global_achievements_list=global_ or [],
    )


def test_on_map():
    assert BOOK.on_map(_party([])) == {"1"}
    assert BOOK.on_map(_party(["1", "2"])) == {"3", "4"}


@pytest.mark.parametrize(
    ("party", "expected"),
    [
        (_party(["1"]), {"2", "3"}),
        (_party(["1"], global_=["a-global-feat"]), {"2"}),  # 3 needs it missing
        (_party(["1", "2"]), set()),  # 2 blocks 3, and 4 needs an achievement
        (_party(["1", "2"], party=["a-party-feat"]), {"4"}),
        (_party(["1", "2"], global_=["count", "count"]), {"4"}),  # The other option: twice
    ],
)
def test_playable(party: GhsParty, expected: set[str]):
    assert BOOK.playable(party) == expected


def test_achievement_reminder_names_scenarios_on_the_map(tmp_path: Path):
    game = GhsGame.model_validate_json(FIXTURE.read_text())
    game.party.achievements_list = []
    game.party.global_achievements_list = []
    game.party.scenarios = [GhsScenario(index="1", edition="gh")]
    book = ReminderBook(tmp_path / "reminders.json", get_scenario_book=lambda _: BOOK)
    book.on_game(game)
    game.party.global_achievements_list = ["a-global-feat"]

    book.on_game(game)

    assert [reminder.text for reminder in book.get_open()] == [
        "New achievement: A global feat (global). Scenario 3 on your map can't be played any more."
    ]


def test_achievement_without_change_on_the_map(tmp_path: Path):
    game = GhsGame.model_validate_json(FIXTURE.read_text())
    game.party.scenarios = [GhsScenario(index="1", edition="gh")]
    book = ReminderBook(tmp_path / "reminders.json", get_scenario_book=lambda _: BOOK)
    book.on_game(game)
    game.party.achievements_list = [*game.party.achievements_list, "a-party-feat"]

    book.on_game(game)

    assert [reminder.text for reminder in book.get_open()] == [
        "New achievement: A party feat (party). No scenario on your map opens or closes."
    ]
