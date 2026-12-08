from typing import Annotated, Any

from pydantic import Discriminator, Field, Tag

from gloomraven.data_model.base_schema import BaseSchema
from gloomraven.data_model.decks import ModifierDeck
from gloomraven.data_model.enums import Condition, MonsterType, TurnState


class MonsterInstance(BaseSchema):
    """A monster standee, or a character's summon."""

    health: int
    max_health: int
    level: int
    standee_nr: int
    move: int  # Move, attack and range are only used for summons
    attack: int
    range: int
    name: str
    gfx: str
    round_summoned: int
    type: MonsterType
    chill: int
    plague: int
    conditions: list[Condition]
    conditions_added_this_turn: list[Condition]
    conditions_added_previous_turn: list[Condition]


class CharacterState(BaseSchema):
    initiative: int
    health: int
    max_health: int
    level: int
    xp: int
    chill: int
    display: str
    modifier_deck: ModifierDeck
    summon_list: list[MonsterInstance]
    use_fh_perks: bool = Field(alias="useFHPerks")
    perk_list: list[bool]
    conditions: list[Condition]
    conditions_added_this_turn: list[Condition]
    conditions_added_previous_turn: list[Condition]


class ListItem(BaseSchema):
    """An entry in X-Haven's initiative list: a character or a monster type."""

    id: str
    turn_state: TurnState
    note: str


class PlayerCharacter(ListItem):
    character_state: CharacterState
    character_class: str  # The class id
    edition: str


class MonsterCharacter(ListItem):
    is_active: bool
    type: str  # The monster's name, e.g. "Bandit Guard"
    monster_instances: list[MonsterInstance]
    is_ally: bool
    version: int = Field(alias="v")
    level: int


def _get_list_item_kind(value: Any) -> str:
    """Tell a character from a monster: X-Haven sends no type, but only characters have a character state."""
    if isinstance(value, dict):
        return "character" if "characterState" in value or "character_state" in value else "monster"
    return "character" if isinstance(value, PlayerCharacter) else "monster"


CharacterOrMonster = Annotated[
    Annotated[PlayerCharacter, Tag("character")] | Annotated[MonsterCharacter, Tag("monster")],
    Discriminator(_get_list_item_kind),
]
