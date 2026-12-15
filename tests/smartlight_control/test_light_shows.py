import pytest

from gloomraven.smartlight_control.light_shows import (
    SHOW_STEPS,
    LightShow,
    get_show_colors,
    get_show_duration,
)

LIGHT_IDS = [0, 1, 2]


@pytest.mark.parametrize("show", list(LightShow))
def test_a_show_is_over_after_its_duration(show: LightShow):
    assert get_show_colors(show, LIGHT_IDS, elapsed=get_show_duration(show, len(LIGHT_IDS))) is None


@pytest.mark.parametrize("show", list(LightShow))
def test_a_show_ends_on_its_last_step_for_every_light(show: LightShow):
    actual = get_show_colors(show, LIGHT_IDS, elapsed=get_show_duration(show, len(LIGHT_IDS)) - 0.01)

    assert actual == dict.fromkeys(LIGHT_IDS, SHOW_STEPS[show][-1].color)


def test_the_combat_start_lights_the_torches_one_by_one():
    dark, torch = (step.color for step in SHOW_STEPS[LightShow.COMBAT_START])

    assert get_show_colors(LightShow.COMBAT_START, LIGHT_IDS, elapsed=0.0) == dict.fromkeys(LIGHT_IDS, dark)
    assert get_show_colors(LightShow.COMBAT_START, LIGHT_IDS, elapsed=1.6) == {0: torch, 1: dark, 2: dark}


def test_the_victory_leaves_lights_that_did_not_turn_gold_yet_alone():
    gold = SHOW_STEPS[LightShow.VICTORY][0].color

    assert get_show_colors(LightShow.VICTORY, LIGHT_IDS, elapsed=0.35) == {0: gold, 1: gold}


def test_a_show_without_lights_is_over_at_once():
    assert get_show_colors(LightShow.VICTORY, [], elapsed=get_show_duration(LightShow.VICTORY, 0)) is None


@pytest.mark.parametrize("show", list(LightShow))
def test_no_show_step_is_fully_bright(show: LightShow):
    assert all(step.color.brightness <= 70 for step in SHOW_STEPS[show])
