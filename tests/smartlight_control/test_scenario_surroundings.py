from gloomraven.smartlight_control.scenario_surroundings import GLOOMHAVEN_SURROUNDINGS, find_surroundings
from gloomraven.smartlight_control.surroundings import Surroundings


def test_every_gloomhaven_scenario_has_surroundings():
    assert sorted(GLOOMHAVEN_SURROUNDINGS) == list(range(1, 96))


def test_a_gloomhaven_scenario_is_looked_up_by_its_number():
    # The name would suggest fire, but number 30 is under water
    assert find_surroundings("#30 Burning Place", "Gloomhaven") == Surroundings.WATER


def test_other_campaigns_are_guessed_from_the_name():
    assert find_surroundings("#30 Burning Place", "Frosthaven") == Surroundings.FIRE


def test_without_a_campaign_the_name_is_guessed():
    assert find_surroundings("#30 Burning Place", None) == Surroundings.FIRE


def test_an_unknown_number_is_guessed_from_the_name():
    assert find_surroundings("#200 Burning Place", "Gloomhaven") == Surroundings.FIRE


def test_a_bare_number_from_secretariat_is_looked_up():
    assert find_surroundings("#30", "Gloomhaven") == Surroundings.WATER
