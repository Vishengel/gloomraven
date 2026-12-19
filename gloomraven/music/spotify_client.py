import logging
import time
from collections.abc import Callable
from typing import Any, ClassVar

from pydantic import BaseModel
from requests import (
    ConnectionError as RequestsConnectionError,
    RequestException,
    Timeout,
)
from spotipy import CacheFileHandler, Spotify, SpotifyException, SpotifyOAuth, SpotifyOauthError

from gloomraven.music.config import CONFIG
from gloomraven.music.playlist_tags import is_gloomraven_playlist, read_tags, write_tags

logger = logging.getLogger(__name__)
# spotipy logs each request with its headers and body at DEBUG, so the client secret and tokens
logging.getLogger("spotipy").setLevel(logging.INFO)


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
    in_gloomraven: bool  # Can be picked in the web UI: "Gloomraven" is in the name or description

    @classmethod
    def from_spotify_dict(cls, playlist: dict[str, Any]) -> "SpotifyPlaylist":
        # Spotify renamed "tracks" to "items" in February 2026; accept both
        items = playlist.get("items") or playlist.get("tracks") or {}
        description = playlist.get("description") or ""
        return cls(
            id=playlist["id"],
            name=playlist["name"],
            in_gloomraven=is_gloomraven_playlist(playlist["name"], description),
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
        # For the speaker page, which plays the music on the Pi itself with Spotify's Web Playback SDK
        "streaming",
        "user-read-email",
        "user-read-private",
    ]
    GET_ITEM_LIMIT: ClassVar[int] = 50  # The most the Spotify API returns per request
    # A big library takes a request per 50 playlists, so they're kept this long
    PLAYLIST_CACHE_SECONDS: ClassVar[float] = 300.0
    PLAY_TRACK_LIMIT: ClassVar[int] = 500  # Songs sent in one play request; Spotify refuses much longer lists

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
        # The playlists by id and when they were fetched (time.monotonic()). Replaced as a whole, as the web UI and
        # the music player use it from different threads
        self._playlist_cache: tuple[dict[str, SpotifyPlaylist], float] | None = None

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

    def fetch_player_token(self) -> str:
        """Fetch an access token for the Web Playback SDK in the speaker page, renewed when it ran out."""
        return self._call(self._auth_manager.get_access_token, as_dict=False)

    def fetch_my_playlists(self, refresh: bool = False) -> list[SpotifyPlaylist]:
        """
        Fetch the playlists in the user's library: their own and the ones they follow.

        Comes from the cache when it was fetched less than PLAYLIST_CACHE_SECONDS ago, unless refresh is set.
        """
        cache = self._playlist_cache
        if refresh or cache is None or time.monotonic() - cache[1] > self.PLAYLIST_CACHE_SECONDS:
            playlists = self._fetch_paginated_items(self._spotify.current_user_playlists, limit=self.GET_ITEM_LIMIT)
            parsed = (SpotifyPlaylist.from_spotify_dict(playlist) for playlist in playlists if playlist)
            cache = ({playlist.id: playlist for playlist in parsed}, time.monotonic())
            self._playlist_cache = cache
            logger.info("Fetched %s playlists from Spotify", len(cache[0]))
        return list(cache[0].values())

    def set_playlist_tags(self, playlist_id: str, tags: list[str]) -> SpotifyPlaylist:
        """
        Write Gloomraven's YAML with these tags to the playlist's description, keeping the rest of it.

        That also makes it a Gloomraven playlist. Only works on your own playlists.
        """
        playlist_dict = self._call(self._spotify.playlist, playlist_id)
        description = write_tags(playlist_dict.get("description") or "", tags)
        self._call(self._spotify.playlist_change_details, playlist_id, description=description)
        # Built from what was written: fetching the playlist right away can still return the old description
        playlist = SpotifyPlaylist.from_spotify_dict({**playlist_dict, "description": description})
        if (cache := self._playlist_cache) is not None:
            self._playlist_cache = ({**cache[0], playlist.id: playlist}, cache[1])
        return playlist

    def fetch_track_uris(self, playlist_id: str) -> list[str]:
        """Fetch the URIs of the songs in a playlist, leaving out local files, which Spotify can't play remotely."""
        entries = self._fetch_paginated_items(
            self._spotify.playlist_items, playlist_id, limit=self.GET_ITEM_LIMIT, additional_types=("track",)
        )
        # Spotify renamed each entry's "track" to "item" in February 2026; accept both
        tracks = [entry.get("item") or entry.get("track") for entry in entries if entry]
        return [track["uri"] for track in tracks if track and track.get("uri") and not track.get("is_local")]

    def play_playlist(self, playlist_id: str) -> str:
        """
        Shuffle the playlist on the device Spotify is playing on, e.g. a phone casting to the TV.

        Returns the device's name.
        """
        device = self._find_active_device()
        self._call(self._spotify.shuffle, True, device_id=device["id"])
        self._call(self._spotify.start_playback, device_id=device["id"], context_uri=f"spotify:playlist:{playlist_id}")
        return device["name"]

    def play_tracks(self, track_uris: list[str]) -> str:
        """Play these songs, in this order, on the device Spotify is playing on. Returns the device's name."""
        device = self._find_active_device()
        self._call(self._spotify.start_playback, device_id=device["id"], uris=track_uris[: self.PLAY_TRACK_LIMIT])
        return device["name"]

    def fetch_playing_volume(self) -> tuple[str, int] | None:
        """
        Fetch the device Spotify is playing on and its volume in %.

        None when nothing plays, or the device's volume can't be set, like on some cast devices.
        """
        playback = self._call(self._spotify.current_playback)
        if not playback or not playback.get("is_playing"):
            return None
        device = playback.get("device") or {}
        if not device.get("id") or device.get("volume_percent") is None or device.get("supports_volume") is False:
            return None
        return device["id"], device["volume_percent"]

    def set_volume(self, device_id: str, volume_percent: int) -> None:
        self._call(self._spotify.volume, volume_percent, device_id=device_id)

    def _find_active_device(self) -> dict[str, Any]:
        devices = self._call(self._spotify.devices)["devices"]
        device = next((device for device in devices if device["is_active"]), None)
        if device is None:
            found = ", ".join(device["name"] for device in devices) or "none"
            raise SpotifyNoActiveDeviceError(
                f"Spotify isn't playing anywhere. Play something on the device to use first (devices found: {found})"
            )
        return device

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
            try:
                return self._call_once(function, *args, **kwargs)
            except (RequestsConnectionError, Timeout) as exc:
                # Spotify drops connections that lay idle, and spotipy doesn't retry those, so once more on a new one
                logger.info("Lost the connection to Spotify, trying once more: %r", exc)
                return self._call_once(function, *args, **kwargs)
        except SpotifyException as exc:
            logger.warning("Spotify refused the request: %r", exc)
            raise SpotifyError(f"Spotify refused the request ({exc.http_status}): {exc.reason or exc.msg}") from exc
        except SpotifyOauthError as exc:
            # Spotify was reached, but refused to renew the login, e.g. after the client secret changed
            logger.warning("Spotify refused the login: %r", exc)
            raise SpotifyError(
                f"Spotify refused the login ({exc.error_description or exc.error}). Check SPOTIPY_CLIENT_ID and "
                "SPOTIPY_CLIENT_SECRET in .env, or log in again with `python -m gloomraven.music.authorize`"
            ) from exc
        except RequestException as exc:
            logger.warning("Could not reach Spotify: %r", exc)
            raise SpotifyError(f"Could not reach Spotify ({type(exc).__name__}). See the logs for the details") from exc

    def _call_once(self, function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        # Checked first, because without a token spotipy would wait for a login typed into a terminal
        if self._auth_manager.validate_token(self._auth_manager.cache_handler.get_cached_token()) is None:
            raise SpotifyNotAuthorizedError("Not logged in to Spotify. Run `python -m gloomraven.music.authorize`")
        return function(*args, **kwargs)
