import pytest

from gloomraven.smartlight_control.surroundings import Surroundings, guess_surroundings


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("#1 Black Barrow", Surroundings.CRYPT),
        ("#3 Inox Encampment", Surroundings.CAMP),
        ("Scorched Summit", Surroundings.FIRE),  # Fire is checked before mountain
        ("#12 Frozen Hollow", Surroundings.ICE),
        ("Gloomhaven Warehouse", Surroundings.CITY),
        ("Seemingly Nothing At All", None),
    ],
)
def test_guess_surroundings(scenario: str, expected: Surroundings | None):
    assert guess_surroundings(scenario) == expected


def test_a_keyword_has_to_start_a_word():
    assert guess_surroundings("Crash") is None  # Contains "ash", but doesn't start with it
