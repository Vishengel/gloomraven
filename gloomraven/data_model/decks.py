from pydantic import Field

from gloomraven.data_model.base_schema import BaseSchema
from gloomraven.data_model.enums import LootBaseValue, LootType


class DrawPileCard(BaseSchema):
    """A monster ability card."""

    nr: int
    deck: str


class AbilityDeck(BaseSchema):
    name: str
    draw_pile: list[DrawPileCard]
    discard_pile: list[DrawPileCard]
    last_round_drawn: int


class ModifierCard(BaseSchema):
    gfx: str  # Names the card, e.g. "minus1", "curse" or "bless"


class ModifierDeck(BaseSchema):
    added_minus_ones: int
    imbuement: int  # 0 when not imbued, else the imbuement's level
    bad_omen: int
    corrosive_spew: bool
    revealed: int  # How many cards on top of the draw pile are revealed
    cassandra: bool
    draw_pile: list[ModifierCard]
    removed_pile: list[ModifierCard]
    discard_pile: list[ModifierCard]


class SanctuaryDeck(BaseSchema):
    mult_pile: list[ModifierCard]
    flip_pile: list[ModifierCard]


class LootCard(BaseSchema):
    gfx: str
    owner: str  # The character that drew it, empty while nobody has
    id: int
    enhanced: int  # How many enhancement stickers the card has
    base_value: LootBaseValue
    loot_type: LootType


class LootDeck(BaseSchema):
    draw_pile: list[LootCard]
    discard_pile: list[LootCard]
    added_cards: list[int]  # How many of each extra card type were added
    enhancements: dict[str, int]
    # Whether the two special Frosthaven loot cards are in the deck
    has_card_1418: bool = Field(alias="1418")
    has_card_1419: bool = Field(alias="1419")
