import pytest

from gloomraven.smartlight_control.light_color import LightColor
from gloomraven.smartlight_control.light_effects import (
    BREATH_DEPTH,
    BREATH_PERIOD,
    FLICKER_DEPTH,
    LightEffect,
    apply_effect,
)

COLOR = LightColor(255, 120, 40, brightness=80)


def test_steady_keeps_the_colour():
    assert apply_effect(LightEffect.STEADY, COLOR, now=3.0, light_id=1) == COLOR


@pytest.mark.parametrize("effect", list(LightEffect))
def test_effects_leave_an_off_light_off(effect: LightEffect):
    off = LightColor(0, 0, 0, brightness=0)

    assert apply_effect(effect, off, now=3.0, light_id=1) == off


@pytest.mark.parametrize("effect", list(LightEffect))
def test_effects_only_dim_and_keep_the_colour(effect: LightEffect):
    for now in (0.0, 1.7, 4.2, 8.9):
        actual = apply_effect(effect, COLOR, now=now, light_id=2)

        assert actual.rgb == COLOR.rgb
        assert 1 <= actual.brightness <= COLOR.brightness


def test_flicker_stays_within_its_depth():
    for _ in range(50):
        actual = apply_effect(LightEffect.FLICKER, COLOR, now=0.0, light_id=1)

        assert actual.brightness >= round(COLOR.brightness * (1 - FLICKER_DEPTH))


def test_breathe_is_dimmest_halfway():
    actual = apply_effect(LightEffect.BREATHE, COLOR, now=BREATH_PERIOD / 2, light_id=1)

    assert actual.brightness == round(COLOR.brightness * (1 - BREATH_DEPTH))
    assert apply_effect(LightEffect.BREATHE, COLOR, now=0.0, light_id=1) == COLOR


def test_shimmer_moves_lights_at_different_moments():
    brightnesses = {
        apply_effect(LightEffect.SHIMMER, COLOR, now=1.0, light_id=light_id).brightness for light_id in range(4)
    }

    assert len(brightnesses) > 1
