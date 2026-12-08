import pytest

from gloomraven.smartlight_control.light_color import LightColor, mix_colors


def test_hex_round_trip():
    color = LightColor.from_hex("#ff6a2a", brightness=80)

    assert color == LightColor(255, 106, 42, brightness=80)
    assert color.to_hex() == "#ff6a2a"


@pytest.mark.parametrize(
    ("color", "expected"),
    [
        (LightColor(255, 0, 0, brightness=0), True),
        (LightColor(0, 0, 0, brightness=50), True),
        (LightColor(255, 0, 0, brightness=1), False),
    ],
)
def test_is_off(color: LightColor, expected: bool):
    assert color.is_off == expected


def test_with_brightness_is_clamped():
    assert LightColor(1, 2, 3, 50).with_brightness(150).brightness == 100
    assert LightColor(1, 2, 3, 50).with_brightness(-5).brightness == 0


def test_blend_towards():
    actual = LightColor(100, 0, 200, brightness=20).blend_towards(LightColor(200, 100, 0, brightness=60), 0.5)

    assert actual == LightColor(150, 50, 100, brightness=40)


def test_blend_from_an_off_light_only_fades_in():
    actual = LightColor(0, 0, 0, brightness=0).blend_towards(LightColor(255, 0, 0, brightness=80), 0.25)

    assert actual == LightColor(255, 0, 0, brightness=20)


def test_mix_scales_the_strongest_channel_back_to_full():
    actual = mix_colors([LightColor(255, 0, 0, 40), LightColor(0, 0, 255, 70)])

    assert actual == LightColor(255, 0, 255, brightness=70)


def test_mix_of_nothing_raises():
    with pytest.raises(ValueError, match="at least one"):
        mix_colors([])


def test_warm_white_from_kelvin():
    actual = LightColor.from_kelvin(2700, brightness=50)

    assert actual.red == 255
    assert actual.green > actual.blue
