import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.game_phase import GamePhase
from gloomraven.settings import LightScene, LightScenes, Settings
from gloomraven.smartlight_control import smartlight_controller
from gloomraven.smartlight_control.light_effects import LightEffect
from gloomraven.smartlight_control.light_shows import SHOW_STEPS, LightShow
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


def test_a_consumed_element_keeps_its_light_until_the_end_of_the_turn(controller: SmartlightController):
    controller.update(
        "#1 Black Barrow", "Gloomhaven", {Element.FIRE: ElementLevel.HALF, Element.ICE: ElementLevel.FULL}
    )

    controller.update(
        "#1 Black Barrow",
        "Gloomhaven",
        {Element.FIRE: ElementLevel.INERT, Element.ICE: ElementLevel.FULL},
        frozenset({Element.FIRE}),
    )
    consumed = controller.game_elements
    controller.update(
        "#1 Black Barrow", "Gloomhaven", {Element.FIRE: ElementLevel.INERT, Element.ICE: ElementLevel.FULL}
    )
    turn_over = controller.game_elements

    assert consumed == {Element.FIRE: ElementLevel.HALF, Element.ICE: ElementLevel.FULL}
    assert turn_over == {Element.ICE: ElementLevel.FULL}


def test_an_element_consumed_before_it_was_seen_stays_off(controller: SmartlightController):
    controller.update("#1 Black Barrow", "Gloomhaven", {Element.FIRE: ElementLevel.INERT}, frozenset({Element.FIRE}))

    assert controller.game_elements == {}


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
    controller.apply_settings(Settings(infusion_flare=False, light_shows=False))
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


def test_the_combat_start_show_plays_only_when_combat_starts(controller: SmartlightController):
    controller.on_game_phase_set(GamePhase.SCENARIO_COMBAT)
    first_show = controller._show
    controller.on_game_phase_set(GamePhase.SCENARIO_COMBAT)

    assert first_show is not None and first_show.show == LightShow.COMBAT_START
    assert controller._show is first_show


def test_no_light_shows_when_they_are_switched_off(controller: SmartlightController):
    controller.apply_settings(Settings(light_shows=False))

    controller.on_game_phase_set(GamePhase.SCENARIO_COMBAT)
    controller.on_scenario_won()

    assert controller._show is None


def test_the_victory_show_plays_over_the_scene_and_then_gives_the_lights_back(
    controller: SmartlightController, smartlight_client: FakeSmartlightClient, monkeypatch: pytest.MonkeyPatch
):
    gold = SHOW_STEPS[LightShow.VICTORY][-1].color
    monkeypatch.setitem(SHOW_STEPS, LightShow.VICTORY, [SHOW_STEPS[LightShow.VICTORY][-1]])
    controller.apply_settings(Settings(light_scenes=LightScenes(phase_scenes={GamePhase.WRAP_UP: SCENE})))
    controller.on_game_phase_set(GamePhase.WRAP_UP)

    with controller:
        controller.on_scenario_won()
        _wait_for(lambda: set(smartlight_client.colors.values()) == {gold})
        assert set(smartlight_client.colors.values()) == {gold}

        _wait_for(lambda: set(smartlight_client.colors.values()) == {SCENE.to_light_color()}, seconds=3)
        assert set(smartlight_client.colors.values()) == {SCENE.to_light_color()}
        assert controller._show is None


def _wait_for(condition: Callable[[], bool], seconds: float = 2) -> None:
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)


def test_switched_off_lights_are_turned_off_once_and_left_alone(
    controller: SmartlightController, smartlight_client: FakeSmartlightClient
):
    shimmer = LightScene(color="#ff8800", brightness=40, effect=LightEffect.SHIMMER)
    controller.apply_settings(Settings(light_scenes=LightScenes(phase_scenes={GamePhase.TOWN: shimmer})))
    controller.on_game_phase_set(GamePhase.TOWN)
    off = smartlight_controller.OFF_COLOR

    with controller:
        controller.switch_off()
        _wait_for(lambda: set(smartlight_client.colors.values()) == {off})
        assert set(smartlight_client.colors.values()) == {off}

        smartlight_client.colors = {}  # E.g. the lights were turned on in the brand's own app
        time.sleep(smartlight_controller.ANIMATION_INTERVAL * 2)
        assert smartlight_client.colors == {}

        controller.switch_on()
        _wait_for(lambda: bool(smartlight_client.colors) and off not in smartlight_client.colors.values())
        assert smartlight_client.colors and off not in smartlight_client.colors.values()
        controller.switch_off()
        _wait_for(lambda: set(smartlight_client.colors.values()) == {off})
        n_restores = smartlight_client.n_restores

    assert smartlight_client.n_restores == n_restores  # Stopping leaves the lights off


def test_with_a_webhook_switching_off_calls_it_once_and_leaves_the_lights_on(smartlight_client: FakeSmartlightClient):
    calls: list[str] = []

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            calls.append(self.path)
            self.send_response(200)
            self.end_headers()

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    controller = SmartlightController(
        smartlight_client, f"http://127.0.0.1:{server.server_port}/api/webhook/lights_off"
    )
    controller.apply_settings(Settings(light_scenes=LightScenes(phase_scenes={GamePhase.TOWN: SCENE})))
    controller.on_game_phase_set(GamePhase.TOWN)

    with controller:
        _wait_for(lambda: bool(smartlight_client.colors))
        controller.switch_off()
        _wait_for(lambda: bool(calls))
        controller.update("#1 Black Barrow", "Gloomhaven", {Element.FIRE: ElementLevel.FULL})  # Wakes the lights again
        time.sleep(smartlight_controller.ANIMATION_INTERVAL * 2)
    server.shutdown()

    assert calls == ["/api/webhook/lights_off"]
    assert smartlight_controller.OFF_COLOR not in smartlight_client.colors.values()
