from dataclasses import dataclass
from enum import StrEnum

from gloomraven.game_phase import GAME_PHASE_TITLES, GamePhase
from gloomraven.settings import LightScene, LightScenes
from gloomraven.smartlight_control.scenario_surroundings import find_surroundings
from gloomraven.smartlight_control.surroundings import SURROUNDINGS_LIGHTS, Surroundings

# The phases in which a scenario's own scene is used instead of the phase's
SCENARIO_PHASES = frozenset({GamePhase.SCENARIO_INTRO, GamePhase.SCENARIO_COMBAT})


class SceneSource(StrEnum):
    """Where the scene that shows comes from, in the order they are tried."""

    SCENARIO = "scenario"  # The scenario's own scene
    SURROUNDINGS = "surroundings"  # The scene of the scenario's surroundings, see find_surroundings
    PHASE = "phase"  # The phase's scene
    PREVIEW = "preview"  # A scene being tried out from the web UI, shown instead of all others


@dataclass(frozen=True)
class ChosenScene:
    scene: LightScene
    source: SceneSource
    name: str  # The scenario, surroundings or phase whose scene it is


def get_surroundings_scene(surroundings: Surroundings) -> LightScene:
    light = SURROUNDINGS_LIGHTS[surroundings]
    return LightScene(color=light.color, brightness=light.brightness, effect=light.effect)


def choose_scene(
    light_scenes: LightScenes, game_phase: GamePhase | None, scenario: str | None, campaign: str | None = None
) -> ChosenScene | None:
    """
    Pick the scene to show, or None to leave the lights their own state.

    During a scenario that is the scenario's own scene, else that of its surroundings. Otherwise, or when neither
    exists, it is the phase's.
    """
    if game_phase is None:
        return None
    if game_phase in SCENARIO_PHASES and scenario is not None:
        if scenario in light_scenes.scenario_scenes:
            return ChosenScene(light_scenes.scenario_scenes[scenario], SceneSource.SCENARIO, scenario)
        if light_scenes.scenario_surroundings and (surroundings := find_surroundings(scenario, campaign)):
            return ChosenScene(
                scene=get_surroundings_scene(surroundings),
                source=SceneSource.SURROUNDINGS,
                name=SURROUNDINGS_LIGHTS[surroundings].title,
            )
    if game_phase in light_scenes.phase_scenes:
        return ChosenScene(light_scenes.phase_scenes[game_phase], SceneSource.PHASE, GAME_PHASE_TITLES[game_phase])
    return None
