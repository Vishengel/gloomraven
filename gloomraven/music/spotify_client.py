import logging
from collections.abc import Callable
from typing import Any, ClassVar

from pydantic import BaseModel
from requests import RequestException
from spotipy import CacheFileHandler, Spotify, SpotifyException, SpotifyOAuth, SpotifyOauthError

from gloomraven.music.config import CONFIG
from gloomraven.music.playlist_tags import read_tags, write_tags

logger = logging.getLogger(__name__)


class SpotifyError(Exception):
    """Spotify could not be reached, or refused the request."""


class SpotifyNotAuthorizedError(SpotifyError):
    """No Spotify login yet. Run `python -m gloomraven.music.authorize` once."""


class SpotifyNoActiveDeviceError(SpotifyError):
    """Spotify isn't playing anywhere, so there's no device to start the music on."""


class SpotifyPlaylist(BaseModel):
    id: str
    name: str
    description: str
    uri: str
    n_items: int
    tags: list[str]  # From the description, see playlist_tags

    @classmethod
    def from_spotify_dict(cls, playlist: dict[str, Any]) -> "SpotifyPlaylist":
        # Spotify renamed "tracks" to "items" in February 2026; accept both
        items = playlist.get("items") or playlist.get("tracks") or {}
        description = playlist.get("description") or ""
        return cls(
            id=playlist["id"],
            name=playlist["name"],
            description=description,
            uri=playlist["uri"],
            n_items=items.get("total", 0),
            tags=read_tags(description),
        )


class SpotifyClient:
    """
    The Spotify Web API, for the account that logged in with `python -m gloomraven.music.authorize`.

    Never asks for a login itself: Gloomraven runs without a terminal, so it raises SpotifyNotAuthorizedError instead.
    """

    SCOPE: ClassVar[list[str]] = [
        "user-read-playback-state",
        "user-modify-playback-state",
        "playlist-read-private",
        "playlist-read-collaborative",
        "playlist-modify-private",  # To write tags to the description
        "playlist-modify-public",
    ]
    GET_ITEM_LIMIT: ClassVar[int] = 50  # The most the Spotify API returns per request

    def __init__(self) -> None:
        self._auth_manager = SpotifyOAuth(
            client_id=CONFIG.spotipy_client_id,
            client_secret=CONFIG.spotipy_client_secret.get_secret_value(),
            redirect_uri=CONFIG.spotipy_redirect_uri,
            scope=self.SCOPE,
            cache_handler=CacheFileHandler(cache_path=str(CONFIG.spotify_token_path)),
            open_browser=False,
        )
        self._spotify = Spotify(auth_manager=self._auth_manager, requests_timeout=10, retries=2)

    def authorize(self) -> str:
        """
        Log in through the terminal: open the printed URL, then paste the URL it lands on.

        Returns the user's name.
        """
        try:
            self._auth_manager.get_access_token(as_dict=False)
        except (SpotifyOauthError, RequestException) as exc:
            raise SpotifyError(f"Could not log in to Spotify: {exc!r}") from exc
        user = self._call(self._spotify.current_user)
        return user.get("display_name") or user["id"]

    def fetch_my_playlists(self) -> list[SpotifyPlaylist]:
        """Fetch the playlists in the user's library: their own and the ones they follow."""
        playlists = self._fetch_paginated_items(self._spotify.current_user_playlists, limit=self.GET_ITEM_LIMIT)
        return [SpotifyPlaylist.from_spotify_dict(playlist) for playlist in playlists if playlist]

    def set_playlist_tags(self, playlist_id: str, tags: list[str]) -> SpotifyPlaylist:
        """Write the tags to the playlist's description, keeping the rest of it. Only works on your own playlists."""
        description = self._call(self._spotify.playlist, playlist_id, fields="description")["description"] or ""
        self._call(self._spotify.playlist_change_details, playlist_id, description=write_tags(description, tags))
        return SpotifyPlaylist.from_spotify_dict(self._call(self._spotify.playlist, playlist_id))

    def play_playlist(self, playlist_id: str) -> str:
        """
        Shuffle the playlist on the device Spotify is playing on, e.g. a phone casting to the TV.

        Returns the device's name.
        """
        devices = self._call(self._spotify.devices)["devices"]
        device = next((device for device in devices if device["is_active"]), None)
        if device is None:
            found = ", ".join(device["name"] for device in devices) or "none"
            raise SpotifyNoActiveDeviceError(
                f"Spotify isn't playing anywhere. Play something on the device to use first (devices found: {found})"
            )
        self._call(self._spotify.shuffle, True, device_id=device["id"])
        self._call(self._spotify.start_playback, device_id=device["id"], context_uri=f"spotify:playlist:{playlist_id}")
        return device["name"]

    def _fetch_paginated_items(self, fetch_function: Callable[..., Any], *args: Any, **kwargs: Any) -> list[dict]:
        result = self._call(fetch_function, *args, **kwargs)
        items = list(result["items"])
        while result.get("next"):
            result = self._call(self._spotify.next, result)
            items.extend(result["items"])
        return items

    def _call(self, function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Call the Spotify API, turning spotipy's and requests' errors into a SpotifyError."""
        try:
            # Checked first, because without a token spotipy would wait for a login typed into a terminal
            if self._auth_manager.validate_token(self._auth_manager.cache_handler.get_cached_token()) is None:
                raise SpotifyNotAuthorizedError("Not logged in to Spotify. Run `python -m gloomraven.music.authorize`")
            return function(*args, **kwargs)
        except SpotifyException as exc:
            raise SpotifyError(f"Spotify refused the request ({exc.http_status}): {exc.msg}") from exc
        except (SpotifyOauthError, RequestException) as exc:
            raise SpotifyError(f"Could not reach Spotify: {exc!r}") from exc
