import logging

import pytest
import requests
from spotipy import SpotifyOauthError

from gloomraven.music.spotify_client import SpotifyClient, SpotifyError  # Importing it also quiets spotipy


def test_spotipy_never_logs_requests():
    # At DEBUG spotipy logs each request with its headers, so the client secret and tokens
    assert logging.getLogger("spotipy").getEffectiveLevel() >= logging.INFO


class _LoggedInAuthManager:
    cache_handler = None

    def validate_token(self, _token):
        return {"access_token": "token"}


def _client_that_raises(exc: Exception) -> SpotifyClient:
    client = object.__new__(SpotifyClient)  # Skips the real login and config
    client._auth_manager = _LoggedInAuthManager()  # type: ignore[assignment]
    client._auth_manager.cache_handler = type("Cache", (), {"get_cached_token": lambda self: None})()

    def fail() -> None:
        raise exc

    client._fail = fail  # type: ignore[attr-defined]
    return client


def test_refused_login_is_not_called_unreachable():
    exc = SpotifyOauthError("error: invalid_client", error="invalid_client", error_description="Invalid client secret")
    client = _client_that_raises(exc)

    with pytest.raises(SpotifyError, match=r"refused the login \(Invalid client secret\)"):
        client._call(client._fail)  # type: ignore[attr-defined]


def test_unreachable_spotify_names_the_error_type_only():
    client = _client_that_raises(requests.ConnectionError("HTTPSConnectionPool(host='api.spotify.com', port=443)"))

    with pytest.raises(SpotifyError, match=r"^Could not reach Spotify \(ConnectionError\)\. See the logs") as error:
        client._call(client._fail)  # type: ignore[attr-defined]
    assert "HTTPSConnectionPool" not in str(error.value)


def test_dropped_connection_is_tried_once_more():
    client = _client_that_raises(requests.ConnectionError("Remote end closed connection without response"))
    n_calls = 0

    def fail_once() -> str:
        nonlocal n_calls
        n_calls += 1
        if n_calls == 1:
            client._fail()  # type: ignore[attr-defined]
        return "played"

    assert client._call(fail_once) == "played"
    assert n_calls == 2
