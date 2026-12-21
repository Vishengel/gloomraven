import pytest

from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.data_model.ghs_game import GhsElement, GhsEntityCondition, GhsGame, GhsMonster, GhsScenario
from gloomraven.gloomhaven_app_clients.ghs_client.table_state import (
    get_consumed_elements,
    get_element_levels,
    get_scenario_name,
    table_state_from_ghs_game,
)
from gloomraven.table_state import TurnState

# A Gloomhaven combat as ghs-server sends it, trimmed to what Gloomraven reads
COMBAT_GAME = {
    "revision": 12,
    "edition": "gh",
    "state": "next",
    "round": 3,
    "scenario": {"index": "3", "edition": "gh"},
    "figures": ["gh-brute", "gh-bandit-guard", "gh-sun", "gh-captain-of-the-guard", "gh-living-bones"],
    "characters": [
        {
            "name": "brute",
            "edition": "gh",
            "title": "Grok",
            "level": 2,
            "initiative": 12,
            "health": 9,
            "maxHealth": 12,
            "experience": 7,
            "off": True,
            "entityConditions": [
                {"name": "poison_x", "value": 2, "state": "normal", "lastState": "normal"},
                {"name": "wound", "state": "removed", "lastState": "normal"},
            ],
            "summons": [
                {"name": "bear", "color": "blue", "state": "true", "dead": False},
                {"name": "decoy", "color": "green", "state": "true", "dead": True},
            ],
        },
        {"name": "sun", "edition": "gh", "level": 1, "initiative": 45, "health": 10, "maxHealth": 10},
        {"name": "tinkerer", "edition": "gh", "absent": True},
    ],
    "monsters": [
        {
            "name": "bandit-guard",
            "edition": "gh",
            "active": True,
            "entities": [
                {"number": 3, "summon": "false", "type": "normal", "health": 5, "maxHealth": 5},
                {
                    "number": 1,
                    "summon": "false",
                    "type": "elite",
                    "health": 7,
                    "maxHealth": 9,
                    "entityConditions": [{"name": "strengthen", "state": "new", "lastState": "new"}],
                },
                {"number": 2, "summon": "false", "type": "normal", "dead": True, "health": 0, "maxHealth": 5},
            ],
        },
        {
            "name": "captain-of-the-guard",
            "edition": "gh",
            "entities": [{"number": 1, "summon": "false", "type": "boss", "health": 20, "maxHealth": 20}],
        },
        {
            "name": "living-bones",
            "edition": "gh",
            "entities": [{"number": 1, "summon": "false", "type": "normal", "dead": True}],
        },
    ],
    "elementBoard": [
        {"type": "fire", "state": "new"},
        {"type": "ice", "state": "waning"},
        {"type": "air", "state": "inert"},
    ],
    "party": {"name": "Party People"},
}


def test_combat_is_read_from_secretariat():
    actual = table_state_from_ghs_game(GhsGame.model_validate(COMBAT_GAME))

    assert (actual.scenario, actual.campaign, actual.round) == ("#3 Inox Encampment", "Gloomhaven", 3)
    assert actual.choosing_initiative is False
    assert actual.active_elements == {Element.FIRE: ElementLevel.FULL, Element.ICE: ElementLevel.HALF}
    assert [(entry.name, entry.character_class, entry.turn_state) for entry in actual.turn_order] == [
        ("Grok", "Brute", TurnState.DONE),
        ("Bandit Guard", None, TurnState.CURRENT),
        ("Sunkeeper", "Sunkeeper", TurnState.NOT_DONE),
        ("Captain of the Guard", None, TurnState.NOT_DONE),
    ]


def test_a_character_is_read_with_its_conditions_and_living_summons():
    brute = table_state_from_ghs_game(GhsGame.model_validate(COMBAT_GAME)).turn_order[0]

    assert (brute.initiative, brute.health, brute.max_health, brute.level, brute.xp) == (12, 9, 12, 2, 7)
    assert (brute.conditions, brute.summons) == (["poison"], 1)


def test_the_living_standees_are_read_by_number():
    bandits = table_state_from_ghs_game(GhsGame.model_validate(COMBAT_GAME)).turn_order[1]

    assert [(standee.number, standee.health, standee.is_elite) for standee in bandits.standees] == [
        (1, 7, True),
        (3, 5, False),
    ]
    assert bandits.standees[0].conditions == ["strengthen"]


def test_without_a_scenario_the_elements_and_figures_are_still_read():
    actual = table_state_from_ghs_game(GhsGame.model_validate({**COMBAT_GAME, "scenario": None}))

    assert (actual.scenario, actual.campaign, actual.round) == (None, None, None)
    assert actual.active_elements == {Element.FIRE: ElementLevel.FULL, Element.ICE: ElementLevel.HALF}
    assert len(actual.turn_order) == 4


def test_the_conditions_secretariat_hides_are_left_out():
    game = GhsGame.model_validate(COMBAT_GAME)
    brute = game.characters[0]
    brute.entity_conditions += [GhsEntityCondition(name=name) for name in ("shield", "retaliate", "bless", "heal")]

    actual = table_state_from_ghs_game(game).turn_order[0].conditions

    assert actual == ["poison"]


def test_a_monster_has_the_initiative_of_its_card_once_the_turns_are_played():
    def get_monster_initiative(monster: GhsMonster) -> int | None:
        return 32 if monster.name == "bandit-guard" else None

    playing = table_state_from_ghs_game(GhsGame.model_validate(COMBAT_GAME), get_monster_initiative)
    picking = table_state_from_ghs_game(
        GhsGame.model_validate({**COMBAT_GAME, "state": "draw"}), get_monster_initiative
    )

    assert [entry.initiative for entry in playing.turn_order] == [12, 32, 45, None]
    assert [entry.initiative for entry in picking.turn_order] == [12, None, 45, None]


def test_picking_cards_is_read_from_the_draw_state():
    assert table_state_from_ghs_game(GhsGame.model_validate({**COMBAT_GAME, "state": "draw"})).choosing_initiative


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        (GhsScenario(index="1", edition="gh"), "#1 Black Barrow"),
        (GhsScenario(index="200", edition="gh"), "#200"),
        (GhsScenario(index="1", edition="fh"), "#1"),
    ],
)
def test_the_scenario_is_named_like_x_haven(scenario: GhsScenario, expected: str):
    assert get_scenario_name(scenario) == expected


def test_every_element_state_is_read_as_an_x_haven_level():
    states = {"fire": "new", "ice": "strong", "air": "waning", "earth": "consumed", "light": "always", "dark": "inert"}

    actual = get_element_levels([GhsElement(type=element, state=state) for element, state in states.items()])

    assert actual == {
        Element.FIRE: ElementLevel.FULL,
        Element.ICE: ElementLevel.FULL,
        Element.AIR: ElementLevel.HALF,
        Element.EARTH: ElementLevel.INERT,
        Element.LIGHT: ElementLevel.FULL,
        Element.DARK: ElementLevel.INERT,
    }


def test_an_unknown_element_or_state_is_left_out():
    actual = get_element_levels([GhsElement(type="wild", state="strong"), GhsElement(type="fire", state="smouldering")])

    assert actual == {}


def test_a_consumed_element_is_read_as_consumed():
    states = {"fire": "consumed", "ice": "partlyConsumed", "air": "waning", "wild": "consumed"}

    actual = get_consumed_elements([GhsElement(type=element, state=state) for element, state in states.items()])

    assert actual == {Element.FIRE, Element.ICE}
