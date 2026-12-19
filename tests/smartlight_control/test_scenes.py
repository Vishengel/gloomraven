import pytest

from gloomraven.game_phase import GamePhase
from gloomraven.settings import LightScene, LightScenes
from gloomraven.smartlight_control.scenes import ChosenScene, SceneSource, choose_scene

CRYPT_SCENARIO = "#1 Black Barrow"
OWN_SCENE = LightScene(color="#123456", brightness=40)


@pytest.fixture
def light_scenes() -> LightScenes:
    return LightScenes(scenario_scenes={"#2 Barrow Lair": OWN_SCENE})


def test_no_phase_leaves_the_lights_alone(light_scenes: LightScenes):
    assert choose_scene(light_scenes, None, CRYPT_SCENARIO) is None


def test_setup_has_no_default_scene(light_scenes: LightScenes):
    assert choose_scene(light_scenes, GamePhase.SETUP, None) is None


def test_outside_a_scenario_the_phase_scene_shows(light_scenes: LightScenes):
    actual = choose_scene(light_scenes, GamePhase.TOWN, CRYPT_SCENARIO)

    assert actual == ChosenScene(light_scenes.phase_scenes[GamePhase.TOWN], SceneSource.PHASE, "Town")


@pytest.mark.parametrize("game_phase", [GamePhase.SCENARIO_INTRO, GamePhase.SCENARIO_COMBAT])
def test_a_scenario_scene_wins_during_the_scenario(light_scenes: LightScenes, game_phase: GamePhase):
    actual = choose_scene(light_scenes, game_phase, "#2 Barrow Lair")

    assert actual == ChosenScene(OWN_SCENE, SceneSource.SCENARIO, "#2 Barrow Lair")


def test_secretariat_finds_the_scene_saved_under_the_x_haven_name(light_scenes: LightScenes):
    actual = choose_scene(light_scenes, GamePhase.SCENARIO_COMBAT, "#2")

    assert actual == ChosenScene(OWN_SCENE, SceneSource.SCENARIO, "#2 Barrow Lair")


def test_x_haven_finds_the_scene_saved_under_the_secretariat_number():
    light_scenes = LightScenes(scenario_scenes={"#2": OWN_SCENE})

    actual = choose_scene(light_scenes, GamePhase.SCENARIO_COMBAT, "#2 Barrow Lair")

    assert actual == ChosenScene(OWN_SCENE, SceneSource.SCENARIO, "#2")


def test_another_number_is_not_matched(light_scenes: LightScenes):
    actual = choose_scene(light_scenes, GamePhase.SCENARIO_COMBAT, "#21", "Gloomhaven")

    assert actual is not None
    assert actual.source == SceneSource.SURROUNDINGS


def test_without_its_own_scene_a_scenario_gets_its_surroundings(light_scenes: LightScenes):
    actual = choose_scene(light_scenes, GamePhase.SCENARIO_COMBAT, CRYPT_SCENARIO)

    assert actual is not None
    assert (actual.source, actual.name) == (SceneSource.SURROUNDINGS, "Crypt")


def test_surroundings_can_be_switched_off(light_scenes: LightScenes):
    light_scenes.scenario_surroundings = False

    actual = choose_scene(light_scenes, GamePhase.SCENARIO_COMBAT, CRYPT_SCENARIO)

    assert actual is not None
    assert actual.source == SceneSource.PHASE
