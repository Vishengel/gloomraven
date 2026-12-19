import re
from dataclasses import dataclass
from enum import StrEnum

from gloomraven.game_phase import GAME_PHASE_TITLES, GamePhase
from gloomraven.settings import LightScene, LightScenes
from gloomraven.smartlight_control.scenario_surroundings import find_surroundings
from gloomraven.smartlight_control.surroundings import SURROUNDINGS_LIGHTS, Surroundings

# The phases in which a scenario's own scene is used instead of the phase's
SCENARIO_PHASES = frozenset({GamePhase.SCENARIO_INTRO, GamePhase.SCENARIO_COMBAT})
# The number at the start of a scenario's name: X-Haven sends "#3 Barrow Lair", Secretariat only "#3"
SCENARIO_NUMBER_PATTERN = re.compile(r"#(\d+)\b")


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


def find_scenario_scene(scenario_scenes: dict[str, LightScene], scenario: str) -> tuple[str, LightScene] | None:
    """Find the scenario's own scene and the name it was saved under: by its whole name, else by its number."""
    if scenario in scenario_scenes:
        return scenario, scenario_scenes[scenario]
    if not (match := SCENARIO_NUMBER_PATTERN.match(scenario)):
        return None
    for name, scene in scenario_scenes.items():
        if (saved_match := SCENARIO_NUMBER_PATTERN.match(name)) and saved_match.group(1) == match.group(1):
            return name, scene
    return None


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
        if found := find_scenario_scene(light_scenes.scenario_scenes, scenario):
            name, scene = found
            return ChosenScene(scene, SceneSource.SCENARIO, name)
        if light_scenes.scenario_surroundings and (surroundings := find_surroundings(scenario, campaign)):
            return ChosenScene(
                scene=get_surroundings_scene(surroundings),
                source=SceneSource.SURROUNDINGS,
                name=SURROUNDINGS_LIGHTS[surroundings].title,
            )
    if game_phase in light_scenes.phase_scenes:
        return ChosenScene(light_scenes.phase_scenes[game_phase], SceneSource.PHASE, GAME_PHASE_TITLES[game_phase])
    return None
