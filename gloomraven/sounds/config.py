from pathlib import Path

from gloomraven.config import PROJECT_ROOT_PATH, BaseConfig


class Config(BaseConfig):
    # Your own sound files. They stay out of the repository: /data/sounds on the Pi
    sounds_path: Path = PROJECT_ROOT_PATH / "resources" / "sounds"
    # SoX's audio driver: alsa, or pulseaudio to mix with other sounds on the Pi, e.g. Spotify, through PipeWire
    sound_driver: str = "alsa"
    # The device the sounds play on, for that driver. "default" is the driver's own default
    sound_device: str = "default"


CONFIG = Config()
