"""
Log in to Spotify once, so Gloomraven can control playback.

On the Pi: docker exec -it gloomraven python -m gloomraven.music.authorize
"""

import sys

from gloomraven.music.config import CONFIG
from gloomraven.music.spotify_client import SpotifyClient, SpotifyError

if __name__ == "__main__":
    if not CONFIG.spotify_configured:
        sys.exit("Set SPOTIPY_CLIENT_ID and SPOTIPY_CLIENT_SECRET in .env first")
    client = SpotifyClient()
    try:
        user_name = client.authorize()
        playlists = client.fetch_my_playlists()
    except SpotifyError as exc:
        sys.exit(str(exc))
    print(f"Logged in as {user_name}. The token is saved in {CONFIG.spotify_token_path}")
    print(f"Found {len(playlists)} playlists:")
    print("\n".join(f"  {playlist.name} ({playlist.n_items} songs)" for playlist in playlists))
