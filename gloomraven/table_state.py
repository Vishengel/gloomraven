"""
What is on the table during a scenario, whichever app the players use for it: X-Haven or Secretariat.

Each app's client turns its own game into a TableState, so the lights, the sounds and the web UI never depend on one
app's model.
"""

from dataclasses import dataclass, field
from enum import StrEnum

from gloomraven.data_model.element_state import Element, ElementLevel


class TurnState(StrEnum):
    NOT_DONE = "NOT_DONE"
    CURRENT = "CURRENT"
    DONE = "DONE"


@dataclass(frozen=True)
class StandeeStatus:
    """One monster standee on the board."""

    number: int
    health: int
    max_health: int
    is_elite: bool
    conditions: list[str]  # Like TurnEntry.conditions


@dataclass(frozen=True)
class TurnEntry:
    """A character or a monster type in the initiative list, as the TV shows it."""

    name: str  # For a character the name the players gave it, else its class
    character_class: str | None  # Characters only, e.g. "Brute"
    is_character: bool
    turn_state: TurnState
    is_ally: bool
    conditions: list[str]  # E.g. ["poison", "strengthen"]. For a monster, see its standees
    # For a monster, from its ability card when Secretariat's deck data could be read; X-Haven sends none
    initiative: int | None
    # Characters only: a monster's health is per standee
    health: int | None
    max_health: int | None
    level: int | None
    xp: int | None  # Gained in this scenario
    summons: int
    standees: list[StandeeStatus]  # Monsters only, by number


@dataclass(frozen=True)
class TableState:
    scenario: str | None  # As X-Haven names it, e.g. "#1 Black Barrow". None between scenarios
    campaign: str | None  # As X-Haven names it, e.g. "Gloomhaven"
    round: int | None
    choosing_initiative: bool  # While the players pick their cards, before the turns of a round are played
    elements: dict[Element, ElementLevel] = field(default_factory=dict)
    turn_order: list[TurnEntry] = field(default_factory=list)  # Empty without a scenario
    # Used this turn: inert in elements, but only gone at the end of the turn. Secretariat only, X-Haven lacks the state
    consumed_elements: frozenset[Element] = frozenset()

    @property
    def active_elements(self) -> dict[Element, ElementLevel]:
        return {element: level for element, level in self.elements.items() if level != ElementLevel.INERT}


def get_condition_words(condition_names: list[str]) -> list[str]:
    """
    Name the conditions as the players say them, once each: wound 2 is a wound to them, poison 3 a poison.

    :param condition_names: The app's names, any case, e.g. "POISON3" from X-Haven or "poison_x" from Secretariat.
    """
    return list(dict.fromkeys(name.lower().removesuffix("_x").rstrip("234") for name in condition_names))
