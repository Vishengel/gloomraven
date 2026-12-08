from pydantic import Field, field_validator

from gloomraven.data_model.base_schema import BaseSchema
from gloomraven.data_model.characters import CharacterOrMonster
from gloomraven.data_model.decks import AbilityDeck, LootDeck, ModifierDeck, SanctuaryDeck
from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.data_model.enums import RoundState


class SpecialRule(BaseSchema):
    # Mirrors X-Haven's SpecialRule, with the same defaults for fields it leaves out
    type: str
    name: str = ""
    note: str = ""
    health: str = ""  # X-Haven sends this as a string, also when it is a number or formula
    condition: str = ""
    init: int = 99
    level: int = 0
    start_of_round: bool = True
    entries: list[str | int] = Field(default_factory=list, alias="list")  # Monster names or rounds, by rule type


class GameState(BaseSchema):
    """
    X-Haven's whole game state, as of X-Haven 1.14.4 (lib/Resource/state/game_state.dart, toJson).

    Pin the X-Haven server version in compose.yaml and update this model with it: a state that doesn't fit is
    rejected as a whole.
    """

    level: int
    solo: bool
    auto_scenario_level: bool
    difficulty: int
    round_state: RoundState
    round: int
    total_rounds: int
    scenario: str
    toast_message: str
    scenario_special_rules: list[SpecialRule]
    scenario_sections_added: list[str]
    current_campaign: str
    current_list: list[CharacterOrMonster]
    current_ability_decks: list[AbilityDeck]
    sanctuary_deck: SanctuaryDeck
    modifier_deck: ModifierDeck
    modifier_deck_allies: ModifierDeck
    loot_deck: LootDeck
    unlocked_classes: list[str]
    show_ally_deck: bool
    ally_deck_in_og_gloom: bool = Field(alias="allyDeckInOGGloom")
    element_state: dict[Element, ElementLevel]

    @field_validator("element_state", mode="before")
    @classmethod
    def convert_element_keys(cls, value: object) -> object:
        # JSON object keys are always strings, here the element's index, e.g. {"0": 2}
        if not isinstance(value, dict):
            return value
        try:
            return {int(element): level for element, level in value.items()}
        except ValueError as exc:
            raise ValueError(f"Element keys must be numbers, got {list(value)}") from exc
