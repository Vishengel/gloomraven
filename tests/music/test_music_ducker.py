from gloomraven.music.music_ducker import MusicDucker


class FakeSpotifyClient:
    def __init__(self, playing: tuple[str, int] | None):
        self.playing = playing
        self.volumes: list[tuple[str, int]] = []

    def fetch_playing_volume(self) -> tuple[str, int] | None:
        return self.playing

    def set_volume(self, device_id: str, volume_percent: int) -> None:
        self.volumes.append((device_id, volume_percent))


def _ducker(spotify_client: FakeSpotifyClient) -> MusicDucker:
    ducker = object.__new__(MusicDucker)  # Without its thread, so the test calls apply itself
    ducker.spotify_client = spotify_client  # type: ignore[assignment]
    ducker._wants_ducked = False
    ducker._ducked = None
    return ducker


def test_the_music_goes_down_and_back_to_its_volume():
    spotify_client = FakeSpotifyClient(playing=("pi", 80))
    ducker = _ducker(spotify_client)

    ducker._wants_ducked = True
    ducker.apply()
    ducker.apply()  # A second sound while it's down
    ducker._wants_ducked = False
    ducker.apply()

    assert spotify_client.volumes == [("pi", 24), ("pi", 80)]


def test_music_that_doesnt_play_is_left_alone():
    spotify_client = FakeSpotifyClient(playing=None)
    ducker = _ducker(spotify_client)

    ducker._wants_ducked = True
    ducker.apply()
    ducker._wants_ducked = False
    ducker.apply()

    assert spotify_client.volumes == []
