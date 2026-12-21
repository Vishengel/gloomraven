"""
The parts of a Gloomhaven Secretariat (GHS) game that Gloomraven reads: the party's campaign, and the scenario on the
table with its figures and elements. Field by field as in ghs-server's model (de.champonthis.ghs.server.model).

GHS sends much more, e.g. decks and ability cards, which Gloomraven doesn't use. GHS leaves out values that are null,
hence the defaults. Its enums are kept as strings, so a value added in a new GHS version doesn't make the whole game,
campaign included, unreadable.
"""

from pydantic import Field

from gloomraven.data_model.base_schema import BaseSchema


class GhsCharacterProgress(BaseSchema):
    """What a character keeps between scenarios."""

    experience: int = 0
    gold: int = 0
    battle_goals: int = 0  # Checkmarks from battle goals; every 3 give a perk
    perks: list[int] = Field(default_factory=list)  # How often each perk of the class was taken
    personal_quest: str = ""  # The card number
    personal_quest_progress: list[int] = Field(default_factory=list)
    retired: bool = False
    retirements: int = 0
    donations: int = 0  # Times this character donated to the sanctuary


class GhsEntityCondition(BaseSchema):
    name: str  # E.g. "poison" or "wound_x"
    value: int = 1
    state: str = "normal"  # new, normal, expire, roundExpire, removed or turn
    expired: bool = False

    @property
    def is_on(self) -> bool:
        return not self.expired and self.state != "removed"


class GhsSummon(BaseSchema):
    name: str = ""
    dead: bool = False
    health: int = 0


class GhsCharacter(BaseSchema):
    name: str  # The class id, e.g. "brute"
    edition: str
    title: str = ""  # The name the players gave the character; empty if they gave none
    level: int = 1
    # During a scenario
    initiative: int = 0
    health: int = 0
    max_health: int = 0
    experience: int = 0
    loot: int = 0  # Money tokens picked up
    treasures: list[str] = Field(default_factory=list)  # Treasures looted, by number
    exhausted: bool = False
    absent: bool = False  # Not at the table this session
    active: bool = False  # Taking its turn
    off: bool = False  # Its turn is over
    entity_conditions: list[GhsEntityCondition] = Field(default_factory=list)
    summons: list[GhsSummon] = Field(default_factory=list)
    progress: GhsCharacterProgress | None = None


class GhsMonsterEntity(BaseSchema):
    """One standee of a monster type."""

    number: int
    type: str = "normal"  # normal, elite or boss
    dead: bool = False
    health: int = 0
    max_health: int = 0
    entity_conditions: list[GhsEntityCondition] = Field(default_factory=list)


class GhsMonster(BaseSchema):
    name: str  # The monster id, e.g. "bandit-guard"
    edition: str
    level: int = 1
    active: bool = False
    off: bool = False
    is_ally: bool = False
    entities: list[GhsMonsterEntity] = Field(default_factory=list)
    abilities: list[int] = Field(default_factory=list)  # The ability deck in its order, as indexes in the deck's data
    ability: int = -1  # Index in abilities of the card drawn this round; -1 before a card is drawn


class GhsScenario(BaseSchema):
    index: str  # The scenario number
    edition: str
    group: str | None = None


class GhsElement(BaseSchema):
    type: str  # E.g. "fire". GHS also has "wild", which X-Haven hasn't
    state: str = "inert"


class GhsParty(BaseSchema):
    name: str = ""
    edition: str | None = None
    campaign_mode: bool = False
    prosperity: int = 0  # Checkmarks on the prosperity track, not the level
    reputation: int = 0
    donations: int = 0  # Donations to the sanctuary, of 10 gold each
    envelope_b: bool = Field(default=False, alias="envelopeB")  # Opened at 100 gold donated, gives a checkmark
    achievements_list: list[str] = Field(default_factory=list)  # Party achievements
    global_achievements_list: list[str] = Field(default_factory=list)
    retirements: list[GhsCharacter] = Field(default_factory=list)
    scenarios: list[GhsScenario] = Field(default_factory=list)  # Completed
    manual_scenarios: list[GhsScenario] = Field(default_factory=list)  # Put on the map by hand
    weeks: int = 0


class GhsGame(BaseSchema):
    revision: int = 0
    edition: str | None = None
    state: str = "draw"  # draw while the players pick their cards, next while the turns are played
    round: int = 0
    scenario: GhsScenario | None = None  # None between scenarios
    figures: list[str] = Field(default_factory=list)  # The turn order, as "<edition>-<name>" of each figure
    characters: list[GhsCharacter] = Field(default_factory=list)
    monsters: list[GhsMonster] = Field(default_factory=list)
    party: GhsParty = Field(default_factory=GhsParty)
    element_board: list[GhsElement] = Field(default_factory=list)
