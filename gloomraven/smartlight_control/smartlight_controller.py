import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event, Lock, Thread
from types import TracebackType
from typing import Self
from urllib.error import URLError
from urllib.request import Request, urlopen

from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.game_phase import GamePhase
from gloomraven.log_config import get_update_id, set_update_id
from gloomraven.settings import LightScene, Settings
from gloomraven.smartlight_control.light_color import LightColor
from gloomraven.smartlight_control.light_effects import LightEffect, apply_effect
from gloomraven.smartlight_control.light_modes import (
    LightFrame,
    animate_elements,
    build_flare_frame,
    build_light_frame,
    is_animated,
)
from gloomraven.smartlight_control.light_shows import LightShow, get_show_colors
from gloomraven.smartlight_control.scenes import ChosenScene, SceneSource, choose_scene
from gloomraven.smartlight_control.smartlight_clients.config import CONFIG as SMARTLIGHT_CONFIG
from gloomraven.smartlight_control.smartlight_clients.smartlight_client import (
    SmartlightClient,
)

logger = logging.getLogger(__name__)

DEMO_DURATION = 120.0  # Seconds a demo runs before the lights go back to the game
PREVIEW_DURATION = 30.0  # Seconds a scene is tried out before the lights go back to the game
FLARE_DURATION = 1.5  # Seconds
SHOW_FRAME_INTERVAL = 0.1  # Seconds between two looks at a running light show; only changed lights are sent
ANIMATION_INTERVAL = 0.5  # Seconds between two steps of the living elements; the bulbs can't keep up with much less
# The phases in which the lights show the game's elements. In the others they keep their own state
ELEMENT_PHASES = frozenset({GamePhase.SCENARIO_COMBAT})
OFF_COLOR = LightColor(0, 0, 0, brightness=0)
WEBHOOK_TIMEOUT = 5.0  # Seconds


# A demo and a preview are each replaced as a whole, so the light thread never sees new elements with an old end time


@dataclass(frozen=True)
class _Demo:
    elements: dict[Element, ElementLevel]
    ends_at: float  # time.monotonic()


@dataclass(frozen=True)
class _Preview:
    scene: LightScene
    ends_at: float  # time.monotonic()


@dataclass(frozen=True)
class _RunningShow:
    show: LightShow
    started_at: float  # time.monotonic()


class SmartlightController:
    """
    Show the scene of the phase or scenario on the smartlights, and the active elements over it.

    The elements take the lights in the light mode from the settings. The scene shows while no element does, and is
    the colour the tint mode tints. Without a scene the lights keep their own state.

    Use it as a context manager: the lights' state is saved on entry and restored on exit, also when the program
    exits through an exception or Ctrl+C.
    """

    def __init__(
        self,
        smartlight_client: SmartlightClient,
        lights_off_webhook_url: str | None = SMARTLIGHT_CONFIG.lights_off_webhook_url,
    ):
        self.smartlight_client = smartlight_client
        self.lights_off_webhook_url = lights_off_webhook_url
        self.light_ids = self.smartlight_client.get_all_light_ids()
        self.settings = Settings()

        # Each is replaced as a whole on every change, so the update thread never sees a half-built dict
        self.game_elements: dict[Element, ElementLevel] = {}
        self.game_elements_update_id: str | None = None  # The X-Haven update that set game_elements
        # None until a phase is picked in the web UI. The lights then follow the elements, as before there were phases
        self.game_phase: GamePhase | None = None
        self.scenario: str | None = None  # The X-Haven scenario on the table, e.g. "#1 Black Barrow"
        self.campaign: str | None = None  # The X-Haven campaign it is from, e.g. "Gloomhaven"
        # Elements set from the web UI to try the settings out. Shown instead of the game's while not None
        self._demo: _Demo | None = None
        # A scene set from the web UI to try it out. Shown instead of the game's scene and elements while not None
        self._preview: _Preview | None = None
        # A light show that plays over everything else, see play_show
        self._show: _RunningShow | None = None
        # Switched off from the web UI: the lights are turned off once and then left alone, see switch_off
        self._switched_off = False
        self._lights_off_webhook_called = False  # Once per switch off
        # Held while starting or ending a demo or preview, so one that runs out never ends one that just started
        self._demo_lock = Lock()

        self._cycle_index = 0  # How many turns the elements have taken
        self._next_turn_at = 0.0  # time.monotonic()
        self._shown_colors: dict[int, LightColor] | None = None  # None while the lights show their own state

        self._wake_event = Event()
        # Held while talking to the lights, so a change of lights from the web UI never interleaves with a color change
        self._lights_lock = Lock()
        self._stop_event = Event()
        self._thread = Thread(target=self._light_update_loop, daemon=True, name="lights")

    def __enter__(self) -> Self:
        self.smartlight_client.save_states()
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop()

    @property
    def is_running(self) -> bool:
        """Whether the thread that changes the lights runs. It stops on an error nobody expected."""
        return self._thread.is_alive()

    @property
    def switched_off(self) -> bool:
        return self._switched_off

    @property
    def follows_game_elements(self) -> bool:
        game_phase = self.game_phase
        return game_phase is None or game_phase in ELEMENT_PHASES

    @property
    def demo_elements(self) -> dict[Element, ElementLevel] | None:
        """The elements of the demo that runs, if any."""
        demo = self._demo
        return demo.elements if demo else None

    @property
    def preview_scene(self) -> LightScene | None:
        """The scene being tried out, if any."""
        preview = self._preview
        return preview.scene if preview else None

    @property
    def active_elements(self) -> dict[Element, ElementLevel]:
        """The demo's elements while one runs, else the game's if the phase shows them."""
        demo_elements = self.demo_elements
        if demo_elements is not None:
            return demo_elements
        if self.preview_scene is not None:
            return {}  # Leave the lights to the scene being tried out
        return self.game_elements if self.follows_game_elements else {}

    @property
    def chosen_scene(self) -> ChosenScene | None:
        """The scene being tried out, else that of the scenario or the phase, see `choose_scene`."""
        preview_scene = self.preview_scene
        if preview_scene is not None:
            return ChosenScene(preview_scene, SceneSource.PREVIEW, "Trying out a scene")
        return choose_scene(self.settings.light_scenes, self.game_phase, self.scenario, self.campaign)

    @property
    def scene(self) -> LightScene | None:
        chosen_scene = self.chosen_scene
        return chosen_scene.scene if chosen_scene else None

    @property
    def preview_seconds_left(self) -> int | None:
        preview = self._preview
        if preview is None:
            return None
        return max(0, math.ceil(preview.ends_at - time.monotonic()))

    @property
    def demo_seconds_left(self) -> int | None:
        demo = self._demo
        if demo is None:
            return None
        return max(0, math.ceil(demo.ends_at - time.monotonic()))

    def update(
        self,
        scenario: str | None,
        campaign: str | None,
        elements: dict[Element, ElementLevel],
        consumed_elements: frozenset[Element] = frozenset(),
    ) -> None:
        """
        Follow the game's scenario, as X-Haven names it, and its elements, from X-Haven or Secretariat.

        :param consumed_elements: Used this turn. The lights keep showing them as they were until the end of the turn.
        """
        if (scenario, campaign) != (self.scenario, self.campaign):
            logger.debug("Scenario is now %s of %s", scenario, campaign)
            self.scenario = scenario
            self.campaign = campaign
            self._wake_event.set()  # Show its scene right away
        game_elements = {
            element: element_level for element, element_level in elements.items() if element_level != ElementLevel.INERT
        }
        game_elements |= {
            element: self.game_elements[element]
            for element in consumed_elements
            if element in self.game_elements and element not in game_elements
        }
        if game_elements != self.game_elements:
            logger.debug("Change in elements detected. Currently active elements: %s", game_elements)
            self.game_elements_update_id = get_update_id()
            self.game_elements = game_elements
            self._wake_event.set()

    def on_game_phase_set(self, game_phase: GamePhase) -> None:
        starts_combat = game_phase == GamePhase.SCENARIO_COMBAT and self.game_phase != GamePhase.SCENARIO_COMBAT
        self.game_phase = game_phase
        if starts_combat and self.settings.light_shows:
            self.play_show(LightShow.COMBAT_START)
        self._wake_event.set()  # Show or clear the elements right away

    def on_scenario_won(self) -> None:
        if self.settings.light_shows:
            self.play_show(LightShow.VICTORY)

    def play_show(self, show: LightShow) -> None:
        """Play a short light show over the scene, the elements, a demo and a preview, then go back to them."""
        self._show = _RunningShow(show, started_at=time.monotonic())
        logger.info("Playing light show %s", show)
        self._wake_event.set()

    def switch_off(self) -> None:
        """Turn the lights off and leave them alone, so they can be used as usual, e.g. after the game."""
        self._switched_off = True
        logger.info("Lights switched off")
        self._wake_event.set()

    def switch_on(self) -> None:
        """Let the lights follow the game again."""
        self._switched_off = False
        self._lights_off_webhook_called = False
        logger.info("Lights follow the game again")
        self._wake_event.set()

    def apply_settings(self, settings: Settings) -> None:
        self.settings = settings
        self._wake_event.set()  # Show the new colours or mode right away

    def start_preview(self, scene: LightScene) -> None:
        """Show this scene instead of the game's scene and elements for a while, to try it out."""
        with self._demo_lock:
            self._demo = None
            self._preview = _Preview(scene, ends_at=time.monotonic() + PREVIEW_DURATION)
        logger.info("Trying out scene %s", scene)
        self._wake_event.set()

    def stop_preview(self, only_when_over: bool = False) -> None:
        """:param only_when_over: Only stop a preview whose time is up, e.g. not one that was started just now."""
        with self._demo_lock:
            preview = self._preview
            if preview is None or (only_when_over and time.monotonic() < preview.ends_at):
                return
            self._preview = None
        logger.info("Stopped trying out a scene")
        self._wake_event.set()

    def start_demo(self, elements: dict[Element, ElementLevel]) -> None:
        """Show these elements instead of the game's for a while, also when they're all inert."""
        demo_elements = {element: level for element, level in elements.items() if level != ElementLevel.INERT}
        with self._demo_lock:
            self._preview = None
            self._demo = _Demo(demo_elements, ends_at=time.monotonic() + DEMO_DURATION)
        logger.info("Demo of elements %s", demo_elements)
        self._wake_event.set()

    def stop_demo(self, only_when_over: bool = False) -> None:
        """:param only_when_over: Only stop a demo whose time is up, e.g. not one that was started just now."""
        with self._demo_lock:
            demo = self._demo
            if demo is None or (only_when_over and time.monotonic() < demo.ends_at):
                return
            self._demo = None
        logger.info("Demo stopped")
        self._wake_event.set()

    def select_lights(self, light_keys: list[str]) -> None:
        """Control other lights from now on. The lights that are dropped get their own state back."""
        self._reconfigure_lights(lambda: self.smartlight_client.select_lights(light_keys))

    def pulse_lights(self, light_keys: list[str]) -> None:
        with self._lights_lock:
            self.smartlight_client.pulse_lights(light_keys)
        if self._shown_colors is not None:
            self._shown_colors = {}  # A pulse can hit controlled lights too, so send their colours again
        self._wake_event.set()

    def read_light_color(self, light_key: str) -> LightColor:
        """Read the colour a light shows now, e.g. to copy one set in the brand's own app. Raises LightReadError."""
        with self._lights_lock:
            return self.smartlight_client.read_light_color(light_key)

    def rediscover_lights(self) -> None:
        self._reconfigure_lights(self.smartlight_client.rediscover_lights)

    def _reconfigure_lights(self, reconfigure: Callable[[], None]) -> None:
        with self._lights_lock:
            self.smartlight_client.restore_states()
            self._shown_colors = None
            reconfigure()
            self.light_ids = self.smartlight_client.get_all_light_ids()
            self.smartlight_client.save_states()
        logger.info("Now controlling %s lights", len(self.light_ids))
        self._wake_event.set()

    def _get_element_colors(self, active_elements: dict[Element, ElementLevel]) -> list[tuple[Element, LightColor]]:
        colors = []
        for element in sorted(active_elements, key=lambda element: element.value):
            color = self.settings.element_colors.get_light_color(element)
            if active_elements[element] == ElementLevel.HALF:
                color = color.with_brightness(max(1, color.brightness * self.settings.waning_brightness // 100))
            colors.append((element, color))
        return colors

    def _light_update_loop(self):
        shown_elements: dict[Element, ElementLevel] = {}

        while not self._stop_event.is_set():
            # A demo comes from the web UI, not from an X-Haven update
            set_update_id(self.game_elements_update_id if self.demo_elements is None else None)
            self.stop_demo(only_when_over=True)
            self.stop_preview(only_when_over=True)

            if self._switched_off:
                if self.lights_off_webhook_url:
                    self._release_lights_to_webhook_if_not_yet()
                else:
                    # Sent once: a light turned on in the brand's own app afterwards stays on
                    self._show_colors(dict.fromkeys(self.light_ids, OFF_COLOR))
                self._show = None
                shown_elements = {}
                self._wake_event.wait()
                self._wake_event.clear()
                continue

            if self._play_show_frame():
                continue

            active_elements = self.active_elements
            element_colors = self._get_element_colors(active_elements)
            now = time.monotonic()
            if active_elements != shown_elements:
                self._start_turns_with_new_element(element_colors, shown_elements)
                infused = [
                    color
                    for element, color in element_colors
                    if active_elements[element] == ElementLevel.FULL
                    and shown_elements.get(element) != ElementLevel.FULL
                ]
                if infused and self.settings.infusion_flare:
                    self._show_colors(build_flare_frame(self.light_ids, infused[0]))
                    self._stop_event.wait(FLARE_DURATION)
                shown_elements = active_elements
            elif now >= self._next_turn_at:
                self._cycle_index += 1
                self._next_turn_at = now + self.settings.element_cycle_interval

            colors, animate = self._build_colors(element_colors, self.scene, now)
            self._show_colors(colors, is_animation_frame=animate)

            timeout = self._next_turn_at - time.monotonic()
            if animate:
                timeout = min(timeout, ANIMATION_INTERVAL)
            if (demo := self._demo) is not None:
                timeout = min(timeout, demo.ends_at - time.monotonic())
            if (preview := self._preview) is not None:
                timeout = min(timeout, preview.ends_at - time.monotonic())
            self._wake_event.wait(timeout=max(timeout, 0.05))
            self._wake_event.clear()

    def _play_show_frame(self) -> bool:
        """Show the running light show as it is at this moment. Return False when none runs (anymore)."""
        running_show = self._show
        if running_show is None:
            return False
        colors = get_show_colors(running_show.show, self.light_ids, time.monotonic() - running_show.started_at)
        if colors is None:
            if self._show is running_show:  # Not a show that was started just now
                self._show = None
            return False
        self._show_colors(colors, is_animation_frame=True)
        self._wake_event.wait(timeout=SHOW_FRAME_INTERVAL)
        self._wake_event.clear()
        return True

    def _start_turns_with_new_element(
        self,
        element_colors: list[tuple[Element, LightColor]],
        shown_elements: dict[Element, ElementLevel],
    ) -> None:
        """Let a newly active element take the first turn, so it shows right away."""
        new_positions = [i for i, (element, _) in enumerate(element_colors) if element not in shown_elements]
        self._cycle_index = new_positions[0] if new_positions else 0
        self._next_turn_at = time.monotonic() + self.settings.element_cycle_interval

    def _build_colors(
        self, element_colors: list[tuple[Element, LightColor]], scene: LightScene | None, now: float
    ) -> tuple[dict[int, LightColor], bool]:
        """Decide the colour of each light at this moment, and whether it moves so has to be sent again soon."""
        if not element_colors:
            if scene is None:
                return {}, False
            scene_color = scene.to_light_color()
            colors = {light_id: apply_effect(scene.effect, scene_color, now, light_id) for light_id in self.light_ids}
            return colors, scene.effect != LightEffect.STEADY

        frame = self._build_frame(element_colors, scene)
        animate = self.settings.living_elements and is_animated(frame)
        if animate:
            frame = animate_elements(frame, now)
        return {light_id: color for light_id, (_, color) in frame.items()}, animate

    def _build_frame(self, element_colors: list[tuple[Element, LightColor]], scene: LightScene | None) -> LightFrame:
        # The tint mode tints the scene, or else the colour the lights had of their own
        base_colors = (
            dict.fromkeys(self.light_ids, scene.to_light_color())
            if scene
            else self.smartlight_client.get_saved_colors()
        )
        return build_light_frame(
            mode=self.settings.light_mode,
            light_ids=self.light_ids,
            element_colors=element_colors,
            cycle_index=self._cycle_index,
            base_colors=base_colors,
            tint_strength=self.settings.tint_strength / 100,
        )

    def _release_lights_to_webhook_if_not_yet(self) -> None:
        """Leave the lights in the state they show and let the webhook set them, e.g. to a Home Assistant scene."""
        if self._lights_off_webhook_called or not self.lights_off_webhook_url:
            return
        self._lights_off_webhook_called = True
        with self._lights_lock:
            self._shown_colors = None  # The webhook changes them, so all colours are sent again on switching on
        try:
            with urlopen(Request(self.lights_off_webhook_url, data=b"", method="POST"), timeout=WEBHOOK_TIMEOUT):
                logger.info("Lights switched off: called the webhook")
        except (URLError, OSError) as exc:
            logger.warning("Lights switched off, but the webhook at %s failed: %r", self.lights_off_webhook_url, exc)

    def _show_colors(self, colors: dict[int, LightColor], is_animation_frame: bool = False) -> None:
        """
        Send the colours, or give the lights their own state back when there are none. Skips what's shown.

        :param is_animation_frame: A step of living elements or a light show, sent every fraction of a second, so not
            logged: the change that started it already was.
        """
        with self._lights_lock:
            if not colors:
                if self._shown_colors is not None:
                    self.smartlight_client.restore_states()
                    self._shown_colors = None
                return
            shown_colors = self._shown_colors or {}
            changed = {light_id: color for light_id, color in colors.items() if shown_colors.get(light_id) != color}
            if not changed:
                return
            if not is_animation_frame:
                logger.debug("Changing the color of %s lights: %s", len(changed), changed)
            self.smartlight_client.set_light_colors(changed)
            self._shown_colors = colors

    def stop(self):
        self._stop_event.set()
        self._wake_event.set()  # Wake the update thread so it stops right away
        if self._thread.is_alive():
            self._thread.join()
        if self._switched_off:
            return  # Restoring would turn the lights on that were switched off
        with self._lights_lock:
            self.smartlight_client.restore_states()
