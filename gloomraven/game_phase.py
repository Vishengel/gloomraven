from enum import StrEnum
from typing import Protocol


class GamePhase(StrEnum):
    """The phases of a Gloomhaven session, in the order they are played. The only list of them in Gloomraven."""

    SETUP = "setup"
    TOWN = "town"
    CITY_EVENT = "city_event"
    ROAD_EVENT = "road_event"
    SCENARIO_INTRO = "scenario_intro"  # Setting up the scenario and reading its introduction
    SCENARIO_COMBAT = "scenario_combat"
    WRAP_UP = "wrap_up"


GAME_PHASE_TITLES: dict[GamePhase, str] = {
    GamePhase.SETUP: "Setup",
    GamePhase.TOWN: "Town",
    GamePhase.CITY_EVENT: "City event",
    GamePhase.ROAD_EVENT: "Road event",
    GamePhase.SCENARIO_INTRO: "Scenario intro",
    GamePhase.SCENARIO_COMBAT: "Combat",
    GamePhase.WRAP_UP: "Wrap-up",
}


class GamePhaseListener(Protocol):
    """Something that reacts to the game phase, like the lights or the music."""

    def on_game_phase_set(self, game_phase: GamePhase) -> None:
        """
        React to the phase picked in the web UI, which can be the one that was already set.

        This runs on the web UI's thread, so return quickly and leave slow work to your own thread. Handle your own
        errors: one listener failing must not keep the others from hearing about the change.
        """
