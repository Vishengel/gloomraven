from gloomraven.data_model.characters import CharacterOrMonster, MonsterCharacter
from gloomraven.data_model.enums import (
    Condition,
    MonsterType,
    RoundState,
    TurnState as XHavenTurnState,
)
from gloomraven.data_model.game_state import GameState
from gloomraven.table_state import StandeeStatus, TableState, TurnEntry, TurnState, get_condition_words

HIDDEN_CONDITIONS: frozenset[Condition] = frozenset({Condition.SHIELD, Condition.RETALIATE})


def table_state_from_game_state(game_state: GameState) -> TableState:
    return TableState(
        scenario=game_state.scenario,
        campaign=game_state.current_campaign,
        round=game_state.round,
        choosing_initiative=game_state.round_state == RoundState.CHOOSE_INITIATIVE,
        elements=game_state.element_state,
        # A monster type without standees isn't on the board (yet), so it has no turn
        turn_order=[
            _get_turn_entry(item)
            for item in game_state.current_list
            if not isinstance(item, MonsterCharacter) or item.monster_instances
        ],
    )


def _condition_words(conditions: list[Condition]) -> list[str]:
    # The conditions that stand for a character (an escort's target) mean nothing on their own. Shield and retaliate
    # are left out as with Secretariat, which keeps them hidden: the players read them off the cards
    return get_condition_words(
        [
            condition.name
            for condition in conditions
            if not condition.name.startswith("CHARACTER") and condition not in HIDDEN_CONDITIONS
        ]
    )


def _get_turn_entry(item: CharacterOrMonster) -> TurnEntry:
    turn_state = TurnState[XHavenTurnState(item.turn_state).name]
    if isinstance(item, MonsterCharacter):
        return TurnEntry(
            name=item.type,
            character_class=None,
            is_character=False,
            turn_state=turn_state,
            is_ally=item.is_ally,
            conditions=[],
            initiative=None,
            health=None,
            max_health=None,
            level=None,
            xp=None,
            summons=0,
            standees=[
                StandeeStatus(
                    number=instance.standee_nr,
                    health=instance.health,
                    max_health=instance.max_health,
                    is_elite=instance.type == MonsterType.ELITE,
                    conditions=_condition_words(instance.conditions),
                )
                for instance in sorted(item.monster_instances, key=lambda instance: instance.standee_nr)
            ],
        )
    state = item.character_state
    return TurnEntry(
        name=state.display or item.character_class,
        character_class=item.character_class,
        is_character=True,
        turn_state=turn_state,
        is_ally=True,
        conditions=_condition_words(state.conditions),
        initiative=state.initiative,
        health=state.health,
        max_health=state.max_health,
        level=state.level,
        xp=state.xp,
        summons=len(state.summon_list),
        standees=[],
    )
