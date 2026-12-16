"""
The parts of a Gloomhaven Secretariat (GHS) game that Gloomraven reads: the party's campaign and its characters.

GHS sends much more, e.g. monsters and decks. X-Haven stays the source for the scenario, so those are left out.
GHS leaves out values that are null, hence the defaults.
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


class GhsCharacter(BaseSchema):
    name: str  # The class id, e.g. "brute"
    edition: str
    title: str = ""  # The name the players gave the character; empty if they gave none
    level: int = 1
    # During a scenario
    experience: int = 0
    loot: int = 0  # Money tokens picked up
    treasures: list[str] = Field(default_factory=list)  # Treasures looted, by number
    exhausted: bool = False
    absent: bool = False  # Not at the table this session
    progress: GhsCharacterProgress | None = None


class GhsScenario(BaseSchema):
    index: str  # The scenario number
    edition: str
    group: str | None = None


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
    weeks: int = 0


class GhsGame(BaseSchema):
    revision: int = 0
    edition: str | None = None
    round: int = 0
    scenario: GhsScenario | None = None  # None between scenarios
    characters: list[GhsCharacter] = Field(default_factory=list)
    party: GhsParty = Field(default_factory=GhsParty)
