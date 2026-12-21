import pytest

from gloomraven.game_phase import GamePhase
from gloomraven.music.music_player import MusicPlayer
from gloomraven.music.spotify_client import SpotifyPlaylist
from gloomraven.settings import MusicSettings


class _FakeSpotifyClient:
    """Two Gloomraven playlists: the combat one, and one tagged for crypts."""

    def __init__(self) -> None:
        self.played_tracks: list[str] | None = None
        self.played_playlist: str | None = None
        self.playlists = [
            _playlist("combat", tags=[]),
            _playlist("crypt-songs", tags=["Crypt"]),
        ]
        self.tracks = {"combat": ["spotify:track:c1"], "crypt-songs": ["spotify:track:k1", "spotify:track:k2"]}

    def fetch_my_playlists(self, refresh: bool = False) -> list[SpotifyPlaylist]:
        return self.playlists

    def fetch_track_uris(self, playlist_id: str) -> list[str]:
        return self.tracks[playlist_id]

    def play_tracks(self, track_uris: list[str]) -> str:
        self.played_tracks = track_uris
        return "SHIELD"

    def play_playlist(self, playlist_id: str) -> str:
        self.played_playlist = playlist_id
        return "SHIELD"


def _playlist(playlist_id: str, tags: list[str]) -> SpotifyPlaylist:
    return SpotifyPlaylist(
        id=playlist_id,
        name=f"Gloomraven {playlist_id}",
        description="",
        uri="",
        n_items=1,
        tags=tags,
        in_gloomraven=True,
    )


@pytest.fixture
def spotify_client() -> _FakeSpotifyClient:
    return _FakeSpotifyClient()


def _make_player(spotify_client: _FakeSpotifyClient, scenario: str | None) -> MusicPlayer:
    player = MusicPlayer(spotify_client, lambda: (scenario, "Gloomhaven"))  # type: ignore[arg-type]
    player.apply_settings(
        MusicSettings(phase_playlists={GamePhase.SCENARIO_COMBAT: "combat", GamePhase.TOWN: "combat"})
    )
    return player


def test_a_crypt_scenario_plays_the_crypt_songs_in_combat(spotify_client: _FakeSpotifyClient):
    player = _make_player(spotify_client, "#1 Black Barrow")

    player._play(GamePhase.SCENARIO_COMBAT)

    assert sorted(spotify_client.played_tracks or []) == ["spotify:track:k1", "spotify:track:k2"]
    assert spotify_client.played_playlist is None


@pytest.mark.parametrize(
    ("scenario", "game_phase"),
    [
        ("#1 Black Barrow", GamePhase.TOWN),  # Not a phase of the scenario itself
        ("#59 Forgotten Grove", GamePhase.SCENARIO_COMBAT),  # A forest: no playlist is tagged with it
        (None, GamePhase.SCENARIO_COMBAT),
    ],
)
def test_otherwise_the_playlist_of_the_phase_plays(
    spotify_client: _FakeSpotifyClient, scenario: str | None, game_phase: GamePhase
):
    player = _make_player(spotify_client, scenario)

    player._play(game_phase)

    assert spotify_client.played_playlist == "combat"
    assert spotify_client.played_tracks is None
