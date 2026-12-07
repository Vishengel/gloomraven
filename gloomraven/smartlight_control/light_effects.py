import math
import random
from enum import StrEnum

from gloomraven.smartlight_control.light_color import LightColor

FLICKER_DEPTH = 0.25  # Fraction of the brightness that a flicker can take away
BREATH_PERIOD = 6.0  # Seconds to breathe in and out once
BREATH_DEPTH = 0.25  # Fraction of the brightness that is breathed away at the dimmest
SHIMMER_PERIOD = 9.0  # Seconds for one light to drift down and up again
SHIMMER_DEPTH = 0.2  # Fraction of the brightness that a shimmer can take away
SHIMMER_PHASE_STEP = 2.4  # Radians between neighbouring lights, so they never drift in step


class LightEffect(StrEnum):
    """A way for a light's brightness to move over time. The colour itself stays, so it is still recognisable."""

    STEADY = "steady"  # No movement
    FLICKER = "flicker"  # Small random dips, like a candle or a torch
    BREATHE = "breathe"  # A slow swell down and up again, all lights together
    SHIMMER = "shimmer"  # A slow drift, each light at its own moment, like light on water


def apply_effect(effect: LightEffect, color: LightColor, now: float, light_id: int) -> LightColor:
    """
    Return the colour a light shows at this moment of the effect.

    :param now: time.monotonic(), so the slow effects move smoothly from one call to the next.
    :param light_id: Which light it is, for effects in which the lights don't move together.
    """
    if effect == LightEffect.STEADY or color.is_off:
        return color
    if effect == LightEffect.FLICKER:
        dip = random.uniform(0, FLICKER_DEPTH)
    elif effect == LightEffect.BREATHE:
        # Starts and ends a breath at full brightness
        dip = BREATH_DEPTH * (1 - math.cos(2 * math.pi * now / BREATH_PERIOD)) / 2
    elif effect == LightEffect.SHIMMER:
        phase = light_id * SHIMMER_PHASE_STEP
        dip = SHIMMER_DEPTH * (1 - math.cos(2 * math.pi * now / SHIMMER_PERIOD + phase)) / 2
    else:
        raise ValueError(f"Light effect not implemented: {effect}")
    return color.with_brightness(max(1, round(color.brightness * (1 - dip))))
