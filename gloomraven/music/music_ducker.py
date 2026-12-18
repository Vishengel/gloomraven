import logging
from threading import Event, Thread

from gloomraven.music.spotify_client import SpotifyClient, SpotifyError

logger = logging.getLogger(__name__)

DUCKED_VOLUME_FRACTION = 0.3  # Of the music's volume, while a sound plays


class MusicDucker:
    """
    Turn the Spotify music down while a sound plays, and back up after it. A Ducker for the SoundPlayer.

    Spotify can take a moment, so it's called from a thread of its own, and the sound doesn't wait for it.
    """

    def __init__(self, spotify_client: SpotifyClient):
        self.spotify_client = spotify_client
        self._wants_ducked = False
        self._ducked: tuple[str, int] | None = None  # The device that was turned down, and its volume before
        self._wake_event = Event()
        Thread(target=self._duck_loop, daemon=True, name="music-ducker").start()

    def duck(self) -> None:
        self._wants_ducked = True
        self._wake_event.set()

    def restore(self) -> None:
        self._wants_ducked = False
        self._wake_event.set()

    def _duck_loop(self) -> None:
        while True:
            self._wake_event.wait()
            self._wake_event.clear()
            try:
                self.apply()
            except SpotifyError as exc:
                logger.warning("Could not turn the music %s: %s", "down" if self._wants_ducked else "back up", exc)

    def apply(self) -> None:
        """Turn the music down or back up, as last asked. Called by the thread."""
        if self._wants_ducked and self._ducked is None:
            playing = self.spotify_client.fetch_playing_volume()
            if playing is None:
                return
            self._ducked = playing
            device_id, volume = playing
            self.spotify_client.set_volume(device_id, round(volume * DUCKED_VOLUME_FRACTION))
        elif not self._wants_ducked and self._ducked is not None:
            device_id, volume = self._ducked
            self._ducked = None
            self.spotify_client.set_volume(device_id, volume)
