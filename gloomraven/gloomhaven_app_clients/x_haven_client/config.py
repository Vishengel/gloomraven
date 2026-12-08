from gloomraven.config import BaseConfig


class Config(BaseConfig):
    socket_buffer_size: int = 8192
    # Log each whole game state at DEBUG. Off by default: they are large, and push the older logs out of the log file
    log_full_game_states: bool = False


CONFIG = Config()
