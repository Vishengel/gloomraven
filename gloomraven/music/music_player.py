import logging
from threading import Event, Thread

from gloomraven.game_phase import GAME_PHASE_TITLES, GamePhase
from gloomraven.music.spotify_client import SpotifyClient, SpotifyError
from gloomraven.settings import MusicSettings

logger = logging.getLogger(__name__)


class MusicPlayer:
    """Play the playlist of each new game phase on Spotify. A game phase listener."""

    def __init__(self, spotify_client: SpotifyClient):
        self.spotify_client = spotify_client
        self.settings = MusicSettings()
        self.status: str | None = None  # What the music did last, for the web UI. Replaced as a whole

        # Spotify can take seconds, so it's called from a thread of its own. When the phase changes again in the
        # meantime, only the latest phase is played
        self._requested_phase: GamePhase | None = None
        self._wake_event = Event()
        Thread(target=self._play_loop, daemon=True, name="music").start()

    def apply_settings(self, settings: MusicSettings) -> None:
        self.settings = settings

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
        playlist_id = self.settings.phase_playlists.get(game_phase)
        if playlist_id is None:
            self.status = f"No playlist for {title}, so the music is left alone"
            return
        try:
            device_name = self.spotify_client.play_playlist(playlist_id)
        except SpotifyError as exc:
            logger.warning("Could not play the playlist for %s: %s", title, exc)
            self.status = f"No music: {exc}"
            return
        logger.info("Playing playlist %s for %s on %s", playlist_id, title, device_name)
        self.status = f"Playing the {title} playlist on {device_name}"
