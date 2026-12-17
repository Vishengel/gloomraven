from pathlib import Path

import pytest

from gloomraven.campaign.reminders import ReminderBook
from gloomraven.data_model.ghs_game import GhsCharacterProgress, GhsGame

FIXTURE = Path(__file__).parents[1] / "fixtures" / "ghs" / "game.json"


@pytest.fixture
def game() -> GhsGame:
    return GhsGame.model_validate_json(FIXTURE.read_text())


def _progress(game: GhsGame, index: int = 0) -> GhsCharacterProgress:
    progress = game.characters[index].progress
    assert progress is not None
    return progress


def _texts(book: ReminderBook) -> list[str]:
    return [reminder.text for reminder in book.get_open()]


def test_first_game_gives_no_reminders(tmp_path: Path, game: GhsGame):
    book = ReminderBook(tmp_path / "reminders.json")

    book.on_game(game)

    assert _texts(book) == []


def test_changes_give_reminders(tmp_path: Path, game: GhsGame):
    book = ReminderBook(tmp_path / "reminders.json")
    book.on_game(game)
    changed = game.model_copy(deep=True)
    changed.party.prosperity = 8  # With the donations 9 checkmarks: level 3
    changed.party.reputation = 7
    changed.party.global_achievements_list = [*game.party.global_achievements_list, "An Example Feat"]
    _progress(changed).experience = 95
    _progress(changed).battle_goals = 6

    book.on_game(changed)

    assert _texts(book) == [
        "Prosperity 3: read the Town Records and see what is new in the shop. New characters can start at level 3.",
        "Reputation 7: shop prices are now -2 gold per item.",
        "New global achievement: An Example Feat. Check what it unlocks.",
        "Grimbold has the experience for level 3.",
        "Grimbold has 3 more battle goal checkmarks: pick a perk.",
    ]


def test_envelope_b_at_100_gold(tmp_path: Path, game: GhsGame):
    book = ReminderBook(tmp_path / "reminders.json")
    game.party.donations = 9
    game.party.envelope_b = False
    book.on_game(game)
    game.party.donations = 10

    book.on_game(game)

    assert _texts(book) == ["100 gold donated to the sanctuary: open envelope B, and tick it in Secretariat."]


def test_retirement(tmp_path: Path, game: GhsGame):
    book = ReminderBook(tmp_path / "reminders.json")
    book.on_game(game)
    _progress(game, 1).retired = True

    book.on_game(game)

    assert _texts(book) == [
        "Scoundrel retires: open what the personal quest unlocks, add a prosperity checkmark "
        "and pick a new personal quest for the next character."
    ]


def test_reminders_survive_a_restart_and_are_not_repeated(tmp_path: Path, game: GhsGame):
    path = tmp_path / "reminders.json"
    book = ReminderBook(path)
    book.on_game(game)
    game.party.achievements_list = [*game.party.achievements_list, "A Party Example"]
    book.on_game(game)

    restarted = ReminderBook(path)
    restarted.on_game(game)

    assert _texts(restarted) == ["New party achievement: A Party Example. Check what it unlocks."]


def test_ticked_off_reminder_is_gone(tmp_path: Path, game: GhsGame):
    book = ReminderBook(tmp_path / "reminders.json")
    book.on_game(game)
    game.party.reputation = -3
    book.on_game(game)

    book.mark_done(book.get_open()[0].id)

    assert _texts(book) == []
