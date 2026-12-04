from pathlib import Path

from pydantic import SecretStr

from gloomraven.config import PROJECT_ROOT_PATH, BaseConfig


class Config(BaseConfig):
    # From your app on developer.spotify.com, named as in TasteBud. Gloomraven plays no music while these are empty
    spotipy_client_id: str = ""
    spotipy_client_secret: SecretStr = SecretStr("")
    # Must also be listed in the app's settings. Nothing needs to listen there: you paste the URL it lands on
    spotipy_redirect_uri: str = "http://127.0.0.1:8888/callback"
    spotify_token_path: Path = PROJECT_ROOT_PATH / "resources" / "spotify_token.json"

    @property
    def spotify_configured(self) -> bool:
        return bool(self.spotipy_client_id and self.spotipy_client_secret.get_secret_value())


CONFIG = Config()
