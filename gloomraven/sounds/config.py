from pathlib import Path

from gloomraven.config import PROJECT_ROOT_PATH, BaseConfig


class Config(BaseConfig):
    # Your own sound files. They stay out of the repository: /data/sounds on the Pi
    sounds_path: Path = PROJECT_ROOT_PATH / "resources" / "sounds"
    # The ALSA device the sounds play on. On the Pi 4 that's its first HDMI port, into the TV
    sound_device: str = "default"


CONFIG = Config()
