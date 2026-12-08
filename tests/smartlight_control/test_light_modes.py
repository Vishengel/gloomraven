import pytest

from gloomraven.data_model.element_state import Element
from gloomraven.smartlight_control.light_color import LightColor
from gloomraven.smartlight_control.light_modes import (
    LightFrame,
    LightMode,
    animate_elements,
    build_flare_frame,
    build_light_frame,
    is_animated,
)

RED = LightColor(255, 0, 0, brightness=80)
BLUE = LightColor(0, 0, 255, brightness=60)
WARM = LightColor(255, 200, 150, brightness=50)
ELEMENT_COLORS = [(Element.FIRE, RED), (Element.ICE, BLUE)]


def _build(mode: LightMode, light_ids: list[int], cycle_index: int = 0, tint_strength: float = 0.5):
    return build_light_frame(
        mode=mode,
        light_ids=light_ids,
        element_colors=ELEMENT_COLORS,
        cycle_index=cycle_index,
        base_colors=dict.fromkeys(light_ids, WARM),
        tint_strength=tint_strength,
    )


@pytest.mark.parametrize("mode", list(LightMode))
def test_no_elements_or_lights_give_an_empty_frame(mode: LightMode):
    assert build_light_frame(mode, [1, 2], [], 0, {}, 0.5) == {}
    assert build_light_frame(mode, [], ELEMENT_COLORS, 0, {}, 0.5) == {}


def test_cycle_shows_one_element_on_all_lights_taking_turns():
    assert _build(LightMode.CYCLE, [1, 2]) == {1: (Element.FIRE, RED), 2: (Element.FIRE, RED)}
    assert _build(LightMode.CYCLE, [1, 2], cycle_index=1) == {1: (Element.ICE, BLUE), 2: (Element.ICE, BLUE)}
    assert _build(LightMode.CYCLE, [1, 2], cycle_index=2) == _build(LightMode.CYCLE, [1, 2])


def test_split_gives_each_element_its_own_lights():
    expected = {1: (Element.FIRE, RED), 2: (Element.ICE, BLUE), 3: (Element.FIRE, RED)}

    assert _build(LightMode.SPLIT, [1, 2, 3]) == expected
    assert _build(LightMode.SPLIT, [1, 2, 3], cycle_index=1) == expected  # Enough lights, so no turns


def test_split_takes_turns_with_fewer_lights_than_elements():
    assert _build(LightMode.SPLIT, [1]) == {1: (Element.FIRE, RED)}
    assert _build(LightMode.SPLIT, [1], cycle_index=1) == {1: (Element.ICE, BLUE)}


def test_tint_moves_the_base_colour_towards_the_element():
    actual = _build(LightMode.TINT, [1], tint_strength=0.5)

    assert actual == {1: (Element.FIRE, WARM.blend_towards(RED, 0.5))}


def test_tint_of_a_light_without_a_base_colour_starts_from_white():
    actual = build_light_frame(LightMode.TINT, [1], ELEMENT_COLORS, 0, {}, 1.0)

    assert actual == {1: (Element.FIRE, RED)}


def test_mix_blends_all_elements():
    actual = _build(LightMode.MIX, [1, 2])

    expected_color = LightColor(255, 0, 255, brightness=80)
    assert actual == {1: (None, expected_color), 2: (None, expected_color)}


def test_mix_of_one_element_keeps_the_element():
    actual = build_light_frame(LightMode.MIX, [1], [(Element.FIRE, RED)], 0, {}, 0.5)

    assert actual == {1: (Element.FIRE, RED)}


def test_flare_is_bright_and_whiter():
    actual = build_flare_frame([1, 2], RED)

    assert actual[1] == actual[2]
    assert actual[1].brightness == 100
    assert actual[1].rgb == (255, 128, 128)


def test_only_living_elements_are_animated():
    assert is_animated({1: (Element.FIRE, RED)})
    assert not is_animated({1: (Element.ICE, BLUE), 2: (None, RED)})


def test_animate_elements_leaves_steady_elements_alone():
    frame: LightFrame = {1: (Element.ICE, BLUE), 2: (None, RED)}

    assert animate_elements(frame, now=12.3) == frame
