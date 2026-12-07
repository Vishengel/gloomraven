import logging
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from threading import Lock

from pydantic import BaseModel, Field, ValidationError

from gloomraven.config import PROJECT_ROOT_PATH, BaseConfig
from gloomraven.data_model.element_state import Element
from gloomraven.game_phase import GAME_PHASE_TITLES, GamePhase
from gloomraven.smartlight_control.light_color import LightColor
from gloomraven.smartlight_control.light_effects import LightEffect
from gloomraven.smartlight_control.light_modes import LightMode
from gloomraven.smartlight_control.surroundings import SURROUNDINGS_LIGHTS, Surroundings, guess_surroundings
from gloomraven.util import write_text_atomically

logger = logging.getLogger(__name__)


class Config(BaseConfig):
    settings_path: Path = PROJECT_ROOT_PATH / "resources" / "settings.json"


CONFIG = Config()


class ElementColor(BaseModel):
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")  # Hex, as the web UI's colour picker gives it
    brightness: int = Field(ge=1, le=100)  # Percentage

    def to_light_color(self) -> LightColor:
        return LightColor.from_hex(self.color, self.brightness)


# One field per element, so the saved settings read {"fire": ...} instead of the element numbers. The defaults are
# immersive but easy on the eyes: no fully saturated colour at full brightness
class ElementColors(BaseModel):
    fire: ElementColor = ElementColor(color="#ff6a2a", brightness=80)  # Embers
    ice: ElementColor = ElementColor(color="#7fd8ff", brightness=75)
    air: ElementColor = ElementColor(color="#cfe8f0", brightness=70)  # A pale silvery blue
    earth: ElementColor = ElementColor(color="#4caf3a", brightness=75)  # Moss
    light: ElementColor = ElementColor(color="#ffd23f", brightness=80)  # Warm gold
    dark: ElementColor = ElementColor(color="#7b3cff", brightness=45)

    def get_light_color(self, element: Element) -> LightColor:
        element_color: ElementColor = getattr(self, element.name.lower())
        return element_color.to_light_color()


class LightScene(ElementColor):
    """What the lights show while no element does: a colour, and an effect that moves its brightness."""

    effect: LightEffect = Field(
        default=LightEffect.STEADY,
        title="Effect",
        json_schema_extra={
            "option_titles": {
                LightEffect.STEADY: "Steady",
                LightEffect.FLICKER: "Flicker",
                LightEffect.BREATHE: "Breathe",
                LightEffect.SHIMMER: "Shimmer",
            },
        },
    )


class SceneSource(StrEnum):
    """Where the scene that shows comes from, in the order they are tried."""

    SCENARIO = "scenario"  # The scenario's own scene
    SURROUNDINGS = "surroundings"  # The scene of the surroundings that the scenario's name suggests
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


# The phases in which a scenario's own scene is used instead of the phase's
SCENARIO_PHASES = frozenset({GamePhase.SCENARIO_INTRO, GamePhase.SCENARIO_COMBAT})


def _get_default_phase_scenes() -> dict[GamePhase, LightScene]:
    """Subtle scenes, at 30-50% so the elements stand out over them. Setup keeps the lights' own state."""
    return {
        GamePhase.TOWN: LightScene(color="#ffa04d", brightness=50),  # A warm inn
        # Lanterns in the streets at night
        GamePhase.CITY_EVENT: LightScene(color="#6f8fc7", brightness=40, effect=LightEffect.BREATHE),
        GamePhase.ROAD_EVENT: LightScene(color="#8fb36b", brightness=40, effect=LightEffect.SHIMMER),  # Forest
        # Candlelight to read the introduction by
        GamePhase.SCENARIO_INTRO: LightScene(color="#ffb060", brightness=30, effect=LightEffect.BREATHE),
        # Torchlight, under the elements
        GamePhase.SCENARIO_COMBAT: LightScene(color="#ff7a2e", brightness=35, effect=LightEffect.SHIMMER),
        GamePhase.WRAP_UP: LightScene(color="#ffd08a", brightness=50),
    }


class LightScenes(BaseModel):
    # In a phase without a scene, the lights keep their own state
    phase_scenes: dict[GamePhase, LightScene] = Field(default_factory=_get_default_phase_scenes)
    # By X-Haven scenario name, e.g. "#1 Black Barrow". Used instead of the phase's scene in SCENARIO_PHASES
    scenario_scenes: dict[str, LightScene] = Field(default_factory=dict)
    # Without its own scene, a scenario gets the scene of the surroundings its name suggests, see guess_surroundings
    scenario_surroundings: bool = Field(
        default=True,
        title="Guess a scenario's scene from its name",
        description="E.g. fire for a summit that's scorched. Only the name is used, so nothing is spoiled",
    )

    def get_scene(self, game_phase: GamePhase | None, scenario: str | None) -> ChosenScene | None:
        """
        Pick the scene to show, or None to leave the lights their own state.

        During a scenario that is the scenario's own scene, else that of its surroundings. Otherwise, or when neither
        exists, it is the phase's.
        """
        if game_phase is None:
            return None
        if game_phase in SCENARIO_PHASES and scenario is not None:
            if scenario in self.scenario_scenes:
                return ChosenScene(self.scenario_scenes[scenario], SceneSource.SCENARIO, scenario)
            if self.scenario_surroundings and (surroundings := guess_surroundings(scenario)):
                return ChosenScene(
                    get_surroundings_scene(surroundings),
                    SceneSource.SURROUNDINGS,
                    SURROUNDINGS_LIGHTS[surroundings].title,
                )
        if game_phase in self.phase_scenes:
            return ChosenScene(self.phase_scenes[game_phase], SceneSource.PHASE, GAME_PHASE_TITLES[game_phase])
        return None


class MusicSettings(BaseModel):
    # Spotify playlist id per phase. In a phase without one, the music is left alone
    phase_playlists: dict[GamePhase, str] = Field(default_factory=dict)
    # A playlist tag. Each phase then plays only its playlist's songs that are in a playlist with this tag, if any
    theme: str | None = None


# Settings changed from the web UI. The UI builds its form from this model's JSON schema, so a new setting only
# needs a field here (with a title, and for a slider ge/le) and a place where it is applied
class Settings(BaseModel):
    light_mode: LightMode = Field(
        default=LightMode.CYCLE,
        title="Light mode",
        json_schema_extra={
            "option_titles": {
                LightMode.CYCLE: "Cycle",
                LightMode.SPLIT: "Split",
                LightMode.TINT: "Tint",
                LightMode.MIX: "Mix",
            },
            "option_descriptions": {
                LightMode.CYCLE: "All lights take turns showing each active element",
                LightMode.SPLIT: "Each active element gets its own lights",
                LightMode.TINT: "Lights keep their own colour, shifted part of the way towards the element's",
                LightMode.MIX: "All lights show one blend of the active elements, e.g. fire and ice make purple",
            },
        },
    )
    element_cycle_interval: int = Field(
        default=30,
        ge=5,
        le=120,
        title="Time per element",
        description="How long each element's colour is shown when several elements are active",
        json_schema_extra={"unit": "s", "modes": [LightMode.CYCLE, LightMode.SPLIT, LightMode.TINT]},
    )
    tint_strength: int = Field(
        default=40,
        ge=5,
        le=100,
        title="Tint strength",
        description="How far the lights move from their own colour towards the element's",
        json_schema_extra={"unit": "%", "modes": [LightMode.TINT]},
    )
    waning_brightness: int = Field(
        default=50,
        ge=10,
        le=100,
        title="Waning brightness",
        description="How bright a waning element is, compared to a strong one",
        json_schema_extra={"unit": "%"},
    )
    infusion_flare: bool = Field(
        default=True,
        title="Infusion flare",
        description="Flash the lights brightly for a moment when an element is infused",
    )
    living_elements: bool = Field(
        default=False,
        title="Living elements",
        description="Fire flickers and dark breathes. This sends a lot more to the bulbs",
    )
    element_colors: ElementColors = Field(default_factory=ElementColors, title="Element colours")
    light_scenes: LightScenes = Field(default_factory=LightScenes, title="Light scenes")
    music: MusicSettings = Field(default_factory=MusicSettings, title="Music")


class SettingsStore:
    def __init__(self, path: Path = CONFIG.settings_path):
        self.path = path
        self._lock = Lock()  # The web UI can save from several threads at once

    def load(self) -> Settings:
        if not self.path.exists():
            return Settings()
        try:
            return Settings.model_validate_json(self.path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            logger.error("Using the default settings, the ones in %s are invalid: %s", self.path, exc)
            return Settings()

    def save(self, settings: Settings) -> None:
        with self._lock:
            write_text_atomically(self.path, settings.model_dump_json(indent=2))
        logger.info("Saved settings to %s: %s", self.path, settings)
