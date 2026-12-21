import logging
import random
from collections.abc import Callable
from threading import Event, Thread

from gloomraven.game_phase import GAME_PHASE_TITLES, GamePhase
from gloomraven.music.spotify_client import SpotifyClient, SpotifyError
from gloomraven.settings import MusicSettings
from gloomraven.smartlight_control.scenario_surroundings import find_surroundings
from gloomraven.smartlight_control.surroundings import Surroundings

logger = logging.getLogger(__name__)

# The phases of the scenario itself, which play the songs of its surroundings when a playlist is tagged with them
SURROUNDINGS_PHASES: frozenset[GamePhase] = frozenset({GamePhase.SCENARIO_INTRO, GamePhase.SCENARIO_COMBAT})


class MusicPlayer:
    """
    Play the playlist of each picked game phase on Spotify, within the theme if one is set. A phase listener.

    In the scenario's own phases, the songs of the playlists tagged with its surroundings, e.g. "crypt", if there are.
    """

    def __init__(
        self,
        spotify_client: SpotifyClient,
        get_scenario: Callable[[], tuple[str | None, str | None]] | None = None,
    ):
        """:param get_scenario: Gives the scenario on the table and its campaign, as X-Haven names them."""
        self.spotify_client = spotify_client
        self.get_scenario = get_scenario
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
            if surroundings_status := self._play_surroundings_if_tagged(game_phase):
                logger.info(surroundings_status)
                self.status = surroundings_status
                return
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

    def _play_surroundings_if_tagged(self, game_phase: GamePhase) -> str | None:
        """Play the songs for the scenario's surroundings, if the phase and a tagged playlist call for it; say what."""
        if game_phase not in SURROUNDINGS_PHASES or self.get_scenario is None:
            return None
        scenario, campaign = self.get_scenario()
        surroundings = find_surroundings(scenario, campaign) if scenario else None
        if surroundings is None or not (track_uris := self._find_tagged_tracks(surroundings)):
            return None
        device_name = self.spotify_client.play_tracks(random.sample(track_uris, len(track_uris)))
        return f"Playing the {len(track_uris)} {surroundings.value} songs for {scenario} on {device_name}"

    def _find_tagged_tracks(self, surroundings: Surroundings) -> list[str]:
        """Find the songs of the Gloomraven playlists tagged with the surroundings, whatever the tag's case."""
        tagged_ids = [
            playlist.id
            for playlist in self.spotify_client.fetch_my_playlists()
            if playlist.in_gloomraven and surroundings.value in (tag.casefold() for tag in playlist.tags)
        ]
        # dict.fromkeys drops a song that's in two of the playlists, keeping the order
        return list(
            dict.fromkeys(
                uri for playlist_id in tagged_ids for uri in self.spotify_client.fetch_track_uris(playlist_id)
            )
        )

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
