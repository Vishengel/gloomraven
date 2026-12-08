import logging
from pathlib import Path

import pytest

from gloomraven.data_model.characters import MonsterCharacter, PlayerCharacter
from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.data_model.enums import Condition, MonsterType, RoundState, TurnState
from gloomraven.gloomhaven_app_clients.x_haven_client.x_haven_client import UnreadableGameStateError, XHavenClient

FIXTURES_PATH = Path(__file__).parents[1] / "fixtures" / "x_haven"


def _read_fixture(name: str) -> str:
    return (FIXTURES_PATH / name).read_text(encoding="utf-8")


@pytest.fixture
def client() -> XHavenClient:
    return XHavenClient("127.0.0.1", 4567)


def test_combat_state(client: XHavenClient):
    actual = client.process_server_message(_read_fixture("combat_server.txt"))

    assert actual is not None
    assert actual.scenario == "#1 Black Barrow"
    assert actual.round_state == RoundState.PLAY_TURNS
    assert actual.element_state[Element.FIRE] == ElementLevel.FULL
    assert actual.element_state[Element.ICE] == ElementLevel.HALF
    assert actual.element_state[Element.DARK] == ElementLevel.INERT
    assert actual.scenario_special_rules[1].entries == [2, 4]
    assert actual.loot_deck.has_card_1418 is False


def test_characters_and_monsters_are_told_apart(client: XHavenClient):
    actual = client.process_server_message(_read_fixture("combat_server.txt"))

    assert actual is not None
    assert [type(item) for item in actual.current_list] == [
        PlayerCharacter,
        MonsterCharacter,
        PlayerCharacter,
        MonsterCharacter,
    ]
    brute, bandits, mindthief, _ = actual.current_list
    assert isinstance(brute, PlayerCharacter) and brute.turn_state == TurnState.DONE
    assert isinstance(bandits, MonsterCharacter) and bandits.monster_instances[0].type == MonsterType.ELITE
    assert bandits.monster_instances[0].conditions == [Condition.WOUND]
    assert isinstance(mindthief, PlayerCharacter)
    assert mindthief.character_state.summon_list[0].type == MonsterType.SUMMON


def test_no_game_loaded(client: XHavenClient, caplog: pytest.LogCaptureFixture):
    with caplog.at_level(logging.INFO):
        actual = client.process_server_message(_read_fixture("empty_server.txt"))

    assert actual is None
    assert "no game loaded" in caplog.text
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


def test_the_last_of_several_states_in_one_read_wins(client: XHavenClient):
    combat = _read_fixture("combat_server.txt")
    older = combat.replace("#1 Black Barrow", "#2 Barrow Lair")

    actual = client.process_server_message(older + "S3nD:ping[EOM]" + combat)

    assert actual is not None
    assert actual.scenario == "#1 Black Barrow"


def test_non_state_messages_are_ignored(client: XHavenClient):
    assert client.process_server_message("S3nD:ping[EOM]") is None


def test_a_state_that_doesnt_fit_raises(client: XHavenClient):
    broken = _read_fixture("combat_server.txt").replace('\\"round\\":3', '\\"round\\":\\"three\\"')

    with pytest.raises(UnreadableGameStateError, match="1 values don't fit, the first is round"):
        client.process_server_message(broken)
