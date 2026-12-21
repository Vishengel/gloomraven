from collections.abc import Callable

from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.data_model.ghs_game import (
    GhsCharacter,
    GhsElement,
    GhsEntityCondition,
    GhsGame,
    GhsMonster,
    GhsScenario,
)
from gloomraven.gloomhaven_app_clients.ghs_client.gloomhaven_names import (
    GLOOMHAVEN_CLASS_NAMES,
    GLOOMHAVEN_SCENARIO_NAMES,
)
from gloomraven.table_state import StandeeStatus, TableState, TurnEntry, TurnState, get_condition_words

GLOOMHAVEN_EDITION = "gh"
# The X-Haven campaign of each GHS edition, so a scenario is named and lit as X-Haven would
GHS_EDITION_CAMPAIGNS: dict[str, str] = {GLOOMHAVEN_EDITION: "Gloomhaven"}
# GHS's element states as X-Haven's levels. "new" is infused this turn and "always" is a scenario rule; both are
# strong. A (partly) consumed element is gone at the end of the turn
GHS_ELEMENT_LEVELS: dict[str, ElementLevel] = {
    "new": ElementLevel.FULL,
    "strong": ElementLevel.FULL,
    "always": ElementLevel.FULL,
    "waning": ElementLevel.HALF,
    "inert": ElementLevel.INERT,
    "consumed": ElementLevel.INERT,
    "partlyConsumed": ElementLevel.INERT,
}
GHS_CONSUMED_ELEMENT_STATES: frozenset[str] = frozenset({"consumed", "partlyConsumed"})
LOWER_CASE_NAME_WORDS = frozenset({"of", "the"})  # E.g. "Captain of the Guard"
# The conditions Secretariat keeps out of sight, ConditionType.hidden in its Condition.ts: helpers for an action, like
# shield and retaliate, and the ones that go into the attack modifier deck, like bless
GHS_HIDDEN_CONDITIONS: frozenset[str] = frozenset(
    {"heal", "shield", "retaliate", "push", "pull", "bless", "curse", "empower", "enfeeble", "invalid"}
)


def table_state_from_ghs_game(
    game: GhsGame,
    get_monster_initiative: Callable[[GhsMonster], int | None] | None = None,
) -> TableState:
    """
    Read what is on the table from Secretariat's game.

    :param get_monster_initiative: Gives the initiative on a monster's card this round; without it monsters have none.
    """
    # Without a scenario the table can still have elements and figures, e.g. while trying Secretariat out
    scenario = game.scenario
    return TableState(
        scenario=get_scenario_name(scenario) if scenario else None,
        campaign=GHS_EDITION_CAMPAIGNS.get(scenario.edition) if scenario else None,
        round=game.round if scenario else None,
        choosing_initiative=game.state == "draw",
        elements=get_element_levels(game.element_board),
        consumed_elements=get_consumed_elements(game.element_board),
        turn_order=_get_turn_order(game, get_monster_initiative),
    )


def get_scenario_name(scenario: GhsScenario) -> str:
    """Name the scenario as X-Haven does, e.g. "#1 Black Barrow", so the scenes saved under those names are found."""
    name = GLOOMHAVEN_SCENARIO_NAMES.get(int(scenario.index)) if scenario.index.isdigit() else None
    if scenario.edition != GLOOMHAVEN_EDITION or name is None:
        return f"#{scenario.index}"
    return f"#{scenario.index} {name}"


def get_element_levels(element_board: list[GhsElement]) -> dict[Element, ElementLevel]:
    """Read the elements as X-Haven sends them. An element or state X-Haven lacks is left out, i.e. inert."""
    return {
        Element[element.type.upper()]: GHS_ELEMENT_LEVELS[element.state]
        for element in element_board
        if element.type.upper() in Element.__members__ and element.state in GHS_ELEMENT_LEVELS
    }


def get_consumed_elements(element_board: list[GhsElement]) -> frozenset[Element]:
    return frozenset(
        Element[element.type.upper()]
        for element in element_board
        if element.type.upper() in Element.__members__ and element.state in GHS_CONSUMED_ELEMENT_STATES
    )


def _get_turn_order(
    game: GhsGame,
    get_monster_initiative: Callable[[GhsMonster], int | None] | None,
) -> list[TurnEntry]:
    figures: dict[str, GhsCharacter | GhsMonster] = {
        f"{figure.edition}-{figure.name}": figure for figure in [*game.characters, *game.monsters]
    }
    in_order = [figures[figure_id] for figure_id in game.figures if figure_id in figures]
    # ToDo: objectives and escorts, which X-Haven lists as characters, are left out
    return [
        _get_monster_entry(figure, _get_initiative_if_revealed(game, figure, get_monster_initiative))
        if isinstance(figure, GhsMonster)
        else _get_character_entry(figure)
        for figure in in_order
        if _is_on_the_board(figure)
    ]


def _is_on_the_board(figure: GhsCharacter | GhsMonster) -> bool:
    # A character away this session isn't at the table, and a monster type without standees has no turn
    if isinstance(figure, GhsCharacter):
        return not figure.absent
    return any(not entity.dead for entity in figure.entities)


def _get_turn_state(figure: GhsCharacter | GhsMonster) -> TurnState:
    if figure.active:
        return TurnState.CURRENT
    return TurnState.DONE if figure.off else TurnState.NOT_DONE


def _condition_words(conditions: list[GhsEntityCondition]) -> list[str]:
    return get_condition_words(
        [condition.name for condition in conditions if condition.is_on and condition.name not in GHS_HIDDEN_CONDITIONS]
    )


def _readable_id(figure_id: str) -> str:
    words = figure_id.split("-")
    return " ".join(
        word if index and word in LOWER_CASE_NAME_WORDS else word.capitalize() for index, word in enumerate(words)
    )


def _get_class_name(character: GhsCharacter) -> str:
    if character.edition == GLOOMHAVEN_EDITION and character.name in GLOOMHAVEN_CLASS_NAMES:
        return GLOOMHAVEN_CLASS_NAMES[character.name]
    return _readable_id(character.name)


def _get_character_entry(character: GhsCharacter) -> TurnEntry:
    class_name = _get_class_name(character)
    return TurnEntry(
        name=character.title or class_name,
        character_class=class_name,
        is_character=True,
        turn_state=_get_turn_state(character),
        is_ally=True,
        conditions=_condition_words(character.entity_conditions),
        initiative=character.initiative,
        health=character.health,
        max_health=character.max_health,
        level=character.level,
        xp=character.experience,
        summons=len([summon for summon in character.summons if not summon.dead]),
        standees=[],
    )


def _living_standees(monster: GhsMonster) -> list[StandeeStatus]:
    return [
        StandeeStatus(
            number=entity.number,
            health=entity.health,
            max_health=entity.max_health,
            is_elite=entity.type == "elite",
            conditions=_condition_words(entity.entity_conditions),
        )
        for entity in sorted(monster.entities, key=lambda entity: entity.number)
        if not entity.dead
    ]


def _get_initiative_if_revealed(
    game: GhsGame,
    monster: GhsMonster,
    get_monster_initiative: Callable[[GhsMonster], int | None] | None,
) -> int | None:
    # While the players pick their cards, the monster's card is still the one of the round before
    if get_monster_initiative is None or game.state != "next":
        return None
    return get_monster_initiative(monster)


def _get_monster_entry(monster: GhsMonster, initiative: int | None) -> TurnEntry:
    return TurnEntry(
        name=_readable_id(monster.name),
        character_class=None,
        is_character=False,
        turn_state=_get_turn_state(monster),
        is_ally=monster.is_ally,
        conditions=[],
        initiative=initiative,
        health=None,
        max_health=None,
        level=None,
        xp=None,
        summons=0,
        standees=_living_standees(monster),
    )
