import logging
import signal
import sys
from typing import Self

from pydantic import Field, ValidationError, model_validator
from pydantic_settings import CliImplicitFlag, SettingsConfigDict

from gloomraven.campaign.campaign_tracker import CampaignTracker
from gloomraven.campaign.reminders import ReminderBook
from gloomraven.config import BaseConfig
from gloomraven.gloomhaven_app_clients.ghs_client.ghs_client import GhsClient
from gloomraven.gloomhaven_app_clients.x_haven_client.x_haven_client import XHavenClient
from gloomraven.gloomraven_manager import GloomravenManager
from gloomraven.log_config import configure_logging
from gloomraven.music.config import CONFIG as MUSIC_CONFIG
from gloomraven.music.music_ducker import MusicDucker
from gloomraven.music.music_player import MusicPlayer
from gloomraven.music.spotify_client import SpotifyClient
from gloomraven.settings import SettingsStore
from gloomraven.smartlight_control.light_selection_store import LightSelectionStore
from gloomraven.smartlight_control.smartlight_clients.smartlight_types import (
    SupportedBrands,
    create_smartlight_client,
)
from gloomraven.sounds.sound_player import SoundPlayer
from gloomraven.web.web_app import start_web_server


class RunConfig(BaseConfig):
    """What to connect to. Read from the command line, else from .env or the environment, e.g. GL_IP."""

    list_lights: CliImplicitFlag[bool] = Field(
        default=False, description="Print the lights found for --sl_type, to fill in LIGHTS in .env, and exit"
    )
    sl_type: SupportedBrands | None = Field(
        default=None, description="Type of smartlight. Leave it out to run without lights, e.g. for the music only"
    )
    gl_ip: str | None = Field(default=None, description="IP address of the X-Haven server")
    gl_port: int = Field(default=4567, description="Port of the X-Haven server")
    sl_ip: str | None = Field(default=None, description="IP address of the smartlight bridge, for Hue")
    ghs_ip: str | None = Field(
        default=None, description="IP address of the Gloomhaven Secretariat server, for the campaign. Optional"
    )
    ghs_port: int = Field(default=4569, description="Port of the Gloomhaven Secretariat server")
    ghs_code: str | None = Field(default=None, description="Game code of the campaign in Secretariat")

    model_config = SettingsConfigDict(cli_parse_args=True, cli_prog_name="gloomraven")

    @model_validator(mode="after")
    def check_needed_values(self) -> Self:
        if self.list_lights and self.sl_type is None:
            raise ValueError("--list_lights needs --sl_type")
        if self.gl_ip is None and not self.list_lights:
            raise ValueError("--gl_ip is needed, the IP address of the X-Haven server")
        if self.sl_type == SupportedBrands.HUE and self.sl_ip is None:
            raise ValueError("--sl_type hue needs --sl_ip, the IP address of the bridge")
        return self


def _exit_on_sigterm(signum: int, _) -> None:
    # Unwind normally on SIGTERM (e.g. docker stop or systemd), so the lights are restored
    sys.exit(128 + signum)


if __name__ == "__main__":
    configure_logging()
    try:
        run_config = RunConfig()
    except ValidationError as exc:
        sys.exit(f"gloomraven: {'; '.join(error['msg'].removeprefix('Value error, ') for error in exc.errors())}")
    brand = run_config.sl_type
    smartlight_client = create_smartlight_client(brand, run_config.sl_ip) if brand else None
    if run_config.list_lights and smartlight_client:
        print("\n".join(f"{light.key} ({light.description})" for light in smartlight_client.list_available_lights()))
        sys.exit()
    light_selection_store = LightSelectionStore()
    if smartlight_client and brand:
        smartlight_client.select_lights(light_selection_store.load(brand))

    assert run_config.gl_ip is not None  # Checked by RunConfig
    x_haven_client = XHavenClient(run_config.gl_ip, run_config.gl_port)
    gloomraven_manager = GloomravenManager(x_haven_client, smartlight_client)
    settings_store = SettingsStore()
    settings = settings_store.load()
    if gloomraven_manager.smartlight_controller:
        gloomraven_manager.smartlight_controller.apply_settings(settings)
    spotify_client = SpotifyClient() if MUSIC_CONFIG.spotify_configured else None
    music_player = MusicPlayer(spotify_client) if spotify_client else None
    if music_player:
        music_player.apply_settings(settings.music)
        gloomraven_manager.add_game_phase_listener(music_player)
    # The music goes softer while a sound plays
    sound_player = SoundPlayer(ducker=MusicDucker(spotify_client) if spotify_client else None)
    gloomraven_manager.add_scenario_won_listener(sound_player)
    gloomraven_manager.add_game_phase_listener(sound_player)
    gloomraven_manager.add_game_state_listener(sound_player)
    campaign_tracker = CampaignTracker()
    reminder_book = ReminderBook()
    ghs_client = None
    if run_config.ghs_ip and not run_config.ghs_code:
        # Not a reason to stop: the lights and music work without the campaign
        logging.getLogger(__name__).warning("Not following Secretariat: --ghs_ip needs --ghs_code (GHS_CODE in .env)")
    elif run_config.ghs_ip and run_config.ghs_code:
        ghs_client = GhsClient(run_config.ghs_ip, run_config.ghs_port, run_config.ghs_code)
        ghs_client.add_game_listener(campaign_tracker.on_game)
        ghs_client.add_game_listener(reminder_book.on_game)
        ghs_client.start()
    start_web_server(
        gloomraven_manager,
        brand,
        light_selection_store,
        settings_store,
        music_player,
        sound_player,
        ghs_client,
        campaign_tracker,
        reminder_book,
    )
    signal.signal(signal.SIGTERM, _exit_on_sigterm)
    try:
        gloomraven_manager.run()
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Stopped by Ctrl+C")
