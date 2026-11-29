import math
import random
from enum import StrEnum

from gloomraven.data_model.element_state import Element
from gloomraven.smartlight_control.light_color import LightColor, mix_colors

WHITE = LightColor(255, 255, 255, brightness=100)
FLARE_WHITENESS = 0.5  # How far an infusion flare moves the element's colour towards white
BREATH_PERIOD = 6.0  # Seconds for dark to breathe in and out once
BREATH_DEPTH = 0.45  # Fraction of the brightness that dark breathes away at its dimmest
FLICKER_DEPTH = 0.35  # Fraction of the brightness that fire can flicker away


class LightMode(StrEnum):
    CYCLE = "cycle"  # All lights show one element at a time, taking turns
    SPLIT = "split"  # Each element gets its own lights
    TINT = "tint"  # Lights keep their own colour, moved part of the way towards the element's
    MIX = "mix"  # All lights show one blend of every active element


# What one light shows: the element it shows (None for a blend of several) and its colour
LightFrame = dict[int, tuple[Element | None, LightColor]]


def build_light_frame(
    mode: LightMode,
    light_ids: list[int],
    element_colors: list[tuple[Element, LightColor]],
    cycle_index: int,
    base_colors: dict[int, LightColor],
    tint_strength: float,
) -> LightFrame:
    """
    Decide what each light shows for the active elements.

    :param element_colors: The colour of each active element, in the order they take turns.
    :param cycle_index: How many turns have passed. Only used by the modes that take turns.
    :param base_colors: The colour each light had before the game, for the tint mode.
    :param tint_strength: For the tint mode, how far (0-1) a light moves towards the element's colour.
    """
    if not element_colors or not light_ids:
        return {}
    n_elements = len(element_colors)
    shown_element, shown_color = element_colors[cycle_index % n_elements]

    if mode == LightMode.CYCLE:
        return dict.fromkeys(light_ids, (shown_element, shown_color))
    if mode == LightMode.SPLIT:
        # Elements only take turns when there are fewer lights than elements, so every element is seen
        offset = cycle_index if len(light_ids) < n_elements else 0
        return {light_id: element_colors[(i + offset) % n_elements] for i, light_id in enumerate(light_ids)}
    if mode == LightMode.TINT:
        return {
            light_id: (shown_element, base_colors.get(light_id, WHITE).blend_towards(shown_color, tint_strength))
            for light_id in light_ids
        }
    if mode == LightMode.MIX:
        mixed = mix_colors([color for _, color in element_colors])
        only_element = element_colors[0][0] if n_elements == 1 else None
        return dict.fromkeys(light_ids, (only_element, mixed))
    raise ValueError(f"Light mode not implemented: {mode}")


def build_flare_frame(light_ids: list[int], color: LightColor) -> dict[int, LightColor]:
    """Build a short bright burst in the element's colour, shown when an element is infused."""
    flare_color = color.blend_towards(WHITE, FLARE_WHITENESS).with_brightness(100)
    return dict.fromkeys(light_ids, flare_color)


def animate_elements(frame: LightFrame, now: float) -> LightFrame:
    """Make fire flicker like a candle and dark breathe slowly. Other elements stay as they are."""
    animated: LightFrame = {}
    for light_id, (element, color) in frame.items():
        if element == Element.FIRE:
            factor = 1 - random.uniform(0, FLICKER_DEPTH)
            color = color.with_brightness(round(color.brightness * factor))
        elif element == Element.DARK:
            # Starts and ends a breath at full brightness
            depth = BREATH_DEPTH * (1 - math.cos(2 * math.pi * now / BREATH_PERIOD)) / 2
            color = color.with_brightness(round(color.brightness * (1 - depth)))
        animated[light_id] = (element, color)
    return animated


def is_animated(frame: LightFrame) -> bool:
    return any(element in (Element.FIRE, Element.DARK) for element, _ in frame.values())
