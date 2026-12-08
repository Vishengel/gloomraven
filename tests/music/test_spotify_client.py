import logging

from gloomraven.music import spotify_client  # noqa: F401  Importing it quiets spotipy


def test_spotipy_never_logs_requests():
    # At DEBUG spotipy logs each request with its headers, so the client secret and tokens
    assert logging.getLogger("spotipy").getEffectiveLevel() >= logging.INFO
