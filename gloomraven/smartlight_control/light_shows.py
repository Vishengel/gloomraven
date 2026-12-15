from dataclasses import dataclass
from enum import StrEnum

from gloomraven.smartlight_control.light_color import LightColor

EMBER = "#e8743a"
GOLD = "#ffc65c"  # A warm, pale gold rather than a saturated yellow


class LightShow(StrEnum):
    """A short show on all lights, at a moment of the game. Afterwards the lights go back to what they showed."""

    COMBAT_START = "combat_start"  # The lights go dark, then light up one by one like torches
    VICTORY = "victory"  # The lights turn gold one by one, then breathe twice


@dataclass(frozen=True)
class ShowStep:
    color: LightColor
    duration: float  # Seconds the last light holds this step before the next step starts
    stagger: float  # Seconds between one light starting this step and the next, 0 for all at once


SHOW_STEPS: dict[LightShow, list[ShowStep]] = {
    LightShow.COMBAT_START: [
        ShowStep(LightColor.from_hex(EMBER, 3), duration=1.5, stagger=0),
        ShowStep(LightColor.from_hex(EMBER, 60), duration=1.5, stagger=0.4),
    ],
    LightShow.VICTORY: [
        ShowStep(LightColor.from_hex(GOLD, 70), duration=1.0, stagger=0.3),
        ShowStep(LightColor.from_hex(GOLD, 35), duration=1.2, stagger=0),
        ShowStep(LightColor.from_hex(GOLD, 70), duration=1.2, stagger=0),
        ShowStep(LightColor.from_hex(GOLD, 35), duration=1.2, stagger=0),
        ShowStep(LightColor.from_hex(GOLD, 70), duration=1.5, stagger=0),
    ],
}


def _get_step_length(step: ShowStep, n_lights: int) -> float:
    """Seconds from the first light starting this step until the next step starts."""
    return step.stagger * max(n_lights - 1, 0) + step.duration


def get_show_duration(show: LightShow, n_lights: int) -> float:
    return sum(_get_step_length(step, n_lights) for step in SHOW_STEPS[show])


def get_show_colors(show: LightShow, light_ids: list[int], elapsed: float) -> dict[int, LightColor] | None:
    """
    Return the colour of each light at this moment of the show, or None once it is over.

    A light that has not reached the first step yet keeps None out of the result, so it shows what it showed.

    :param elapsed: Seconds since the show started.
    """
    if elapsed >= get_show_duration(show, len(light_ids)):
        return None
    colors: dict[int, LightColor] = {}
    step_start = 0.0
    for step in SHOW_STEPS[show]:
        if elapsed < step_start:
            break
        for position, light_id in enumerate(sorted(light_ids)):
            if elapsed >= step_start + position * step.stagger:
                colors[light_id] = step.color
        step_start += _get_step_length(step, len(light_ids))
    return colors
