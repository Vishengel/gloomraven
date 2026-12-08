import pytest

from gloomraven.music.playlist_tags import is_gloomraven_playlist, read_tags, write_tags


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("Town music {gloomraven: {tags: [Zelda, Calm]}}", ["Zelda", "Calm"]),
        ("Town music {Gloomraven: {tags: [2]}}", ["2"]),
        ("Escaped {gloomraven: {tags: [A&#x2F;B]}}", ["A/B"]),
        ("No yaml here", []),
        ("Broken {gloomraven: {tags: [}", []),
    ],
)
def test_read_tags(description: str, expected: list[str]):
    assert read_tags(description) == expected


def test_write_tags_replaces_the_old_yaml():
    actual = write_tags("Town music {gloomraven: {tags: [Old]}}", ["Zelda"])

    assert actual == "Town music {gloomraven: {tags: [Zelda]}}"
    assert read_tags(actual) == ["Zelda"]


def test_write_tags_to_an_empty_description():
    assert write_tags("", ["Calm"]) == "{gloomraven: {tags: [Calm]}}"


def test_is_gloomraven_playlist():
    assert is_gloomraven_playlist("Gloomraven town", "")
    assert is_gloomraven_playlist("Town", "{gloomraven: {tags: []}}")
    assert not is_gloomraven_playlist("Town", "Cosy tunes")
