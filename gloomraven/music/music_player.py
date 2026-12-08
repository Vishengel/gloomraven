import logging
import random
from threading import Event, Thread

from gloomraven.game_phase import GAME_PHASE_TITLES, GamePhase
from gloomraven.music.spotify_client import SpotifyClient, SpotifyError
from gloomraven.settings import MusicSettings

logger = logging.getLogger(__name__)


class MusicPlayer:
    """Play the playlist of each picked game phase on Spotify, within the theme if one is set. A phase listener."""

    def __init__(self, spotify_client: SpotifyClient):
        self.spotify_client = spotify_client
        self.settings = MusicSettings()
        self.status: str | None = None  # What the music did last, for the web UI. Replaced as a whole

        # Spotify can take seconds, so it's called from a thread of its own. When the phase changes again in the
        # meantime, only the latest phase is played
        self._requested_phase: GamePhase | None = None
        self._wake_event = Event()
        self._thread = Thread(target=self._play_loop, daemon=True, name="music")
        self._thread.start()

    @property
    def is_running(self) -> bool:
        """Whether the thread that plays the music runs. It stops on an error nobody expected."""
        return self._thread.is_alive()

    def apply_settings(self, settings: MusicSettings) -> None:
        old_settings, self.settings = self.settings, settings
        game_phase = self._requested_phase
        # Play the current phase again when what it should play changed
        if game_phase is not None and (
            settings.theme != old_settings.theme
            or settings.phase_playlists.get(game_phase) != old_settings.phase_playlists.get(game_phase)
        ):
            self._wake_event.set()

    def on_game_phase_set(self, game_phase: GamePhase) -> None:
        self._requested_phase = game_phase
        self._wake_event.set()

    def _play_loop(self) -> None:
        while True:
            self._wake_event.wait()
            self._wake_event.clear()
            if (game_phase := self._requested_phase) is not None:
                self._play(game_phase)

    def _play(self, game_phase: GamePhase) -> None:
        title = GAME_PHASE_TITLES[game_phase]
        settings = self.settings
        playlist_id = settings.phase_playlists.get(game_phase)
        if playlist_id is None:
            self.status = f"No playlist for {title}, so the music is left alone"
            return
        try:
            if settings.theme and (track_uris := self._find_theme_tracks(playlist_id, settings.theme)):
                device_name = self.spotify_client.play_tracks(random.sample(track_uris, len(track_uris)))
                status = (
                    f"Playing the {len(track_uris)} {settings.theme} songs of the {title} playlist on {device_name}"
                )
            else:
                device_name = self.spotify_client.play_playlist(playlist_id)
                status = f"Playing the {title} playlist on {device_name}"
                if settings.theme:
                    status += f". It has no {settings.theme} songs, so all of them"
        except SpotifyError as exc:
            logger.warning("Could not play the playlist for %s: %s", title, exc)
            self.status = f"No music: {exc}"
            return
        logger.info("%s (playlist %s)", status, playlist_id)
        self.status = status

    def _find_theme_tracks(self, playlist_id: str, theme: str) -> list[str]:
        """Find the playlist's songs that are also in a playlist tagged with the theme, whatever the tag's case."""
        theme_playlist_ids = [
            playlist.id
            for playlist in self.spotify_client.fetch_my_playlists()
            if playlist.in_gloomraven and theme.casefold() in (tag.casefold() for tag in playlist.tags)
        ]
        theme_uris = {uri for theme_id in theme_playlist_ids for uri in self.spotify_client.fetch_track_uris(theme_id)}
        # dict.fromkeys drops a song that's in the playlist twice, keeping the order
        return list(
            dict.fromkeys(uri for uri in self.spotify_client.fetch_track_uris(playlist_id) if uri in theme_uris)
        )
