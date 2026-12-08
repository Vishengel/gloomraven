import time

import pytest

from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.game_phase import GamePhase
from gloomraven.settings import LightScene, Settings
from gloomraven.smartlight_control import smartlight_controller
from gloomraven.smartlight_control.scenes import SceneSource
from gloomraven.smartlight_control.smartlight_controller import SmartlightController
from tests.conftest import FakeSmartlightClient

SCENE = LightScene(color="#ff8800", brightness=40)


@pytest.fixture
def controller(smartlight_client: FakeSmartlightClient) -> SmartlightController:
    return SmartlightController(smartlight_client)


def test_a_demo_shows_instead_of_the_game(controller: SmartlightController):
    controller.start_demo({Element.ICE: ElementLevel.FULL, Element.AIR: ElementLevel.INERT})

    assert controller.active_elements == {Element.ICE: ElementLevel.FULL}
    assert controller.demo_seconds_left == smartlight_controller.DEMO_DURATION


def test_a_demo_that_is_not_over_keeps_running(controller: SmartlightController):
    controller.start_demo({Element.ICE: ElementLevel.FULL})

    controller.stop_demo(only_when_over=True)

    assert controller.demo_elements is not None


def test_a_demo_that_is_over_stops(controller: SmartlightController, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(smartlight_controller, "DEMO_DURATION", 0.0)
    controller.start_demo({Element.ICE: ElementLevel.FULL})

    controller.stop_demo(only_when_over=True)

    assert controller.demo_elements is None
    assert controller.demo_seconds_left is None


def test_a_preview_ends_a_demo_and_hides_the_elements(controller: SmartlightController):
    controller.game_elements = {Element.FIRE: ElementLevel.FULL}
    controller.start_demo({Element.ICE: ElementLevel.FULL})

    controller.start_preview(SCENE)

    assert controller.demo_elements is None
    assert controller.active_elements == {}
    chosen_scene = controller.chosen_scene
    assert chosen_scene is not None and chosen_scene.source == SceneSource.PREVIEW


def test_elements_only_show_in_combat(controller: SmartlightController):
    controller.game_elements = {Element.FIRE: ElementLevel.FULL}

    controller.on_game_phase_set(GamePhase.TOWN)
    assert controller.active_elements == {}

    controller.on_game_phase_set(GamePhase.SCENARIO_COMBAT)
    assert controller.active_elements == {Element.FIRE: ElementLevel.FULL}


def test_the_lights_follow_the_elements_and_are_restored(
    controller: SmartlightController, smartlight_client: FakeSmartlightClient
):
    earth = Settings().element_colors.get_light_color(Element.EARTH)
    controller.apply_settings(Settings(infusion_flare=False))
    controller.on_game_phase_set(GamePhase.SCENARIO_COMBAT)

    with controller:
        controller.game_elements = {Element.EARTH: ElementLevel.FULL}
        controller._wake_event.set()
        deadline = time.monotonic() + 2
        while set(smartlight_client.colors.values()) != {earth} and time.monotonic() < deadline:
            time.sleep(0.01)
        assert controller.is_running
        assert set(smartlight_client.colors.values()) == {earth}

    assert not controller.is_running
    assert smartlight_client.n_restores >= 1
