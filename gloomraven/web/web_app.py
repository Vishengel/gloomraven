import logging
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from threading import Thread
from typing import Annotated, Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from gloomraven.campaign.campaign_tracker import CampaignStatus, CampaignTracker
from gloomraven.campaign.reminders import ReminderBook, UnknownReminderError
from gloomraven.data_model.characters import CharacterOrMonster, MonsterCharacter
from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.data_model.enums import Condition, MonsterType, RoundState, TurnState
from gloomraven.data_model.game_state import GameState
from gloomraven.game_phase import GAME_PHASE_TITLES, GamePhase
from gloomraven.gloomhaven_app_clients.ghs_client.ghs_client import GhsClient
from gloomraven.gloomraven_manager import GloomravenManager
from gloomraven.log_reader import read_log_records
from gloomraven.music.music_player import MusicPlayer
from gloomraven.music.spotify_client import SpotifyError, SpotifyNotAuthorizedError, SpotifyPlaylist
from gloomraven.settings import ElementColor, LightScene, Settings, SettingsStore
from gloomraven.smartlight_control.light_selection_store import LightSelectionStore
from gloomraven.smartlight_control.light_shows import LightShow
from gloomraven.smartlight_control.scenes import SceneSource
from gloomraven.smartlight_control.smartlight_clients.smartlight_client import (
    AvailableLight,
    LightReadError,
    UnknownLightError,
)
from gloomraven.smartlight_control.smartlight_clients.smartlight_types import SupportedBrands
from gloomraven.smartlight_control.smartlight_controller import SmartlightController
from gloomraven.sounds.sound_player import Sound, SoundError, SoundOptions, SoundPlayer, UnknownSoundError
from gloomraven.web.config import CONFIG

logger = logging.getLogger(__name__)

STATIC_PATH = Path(__file__).parent / "static"
MAX_SOUND_FILE_BYTES = 20_000_000  # Plenty for a fanfare, too little to fill the Pi's SD card by mistake
LOCAL_HOSTS = ("127.0.0.1", "::1")  # The Pi itself, as seen from Gloomraven on the host network


class SceneStatus(BaseModel):
    scene: LightScene
    source: SceneSource
    name: str  # The scenario, surroundings or phase whose scene it is


class TvScreen(StrEnum):
    """What the TV shows, picked on the phone."""

    OFF = "off"  # No TV page: the kiosk script on the Pi closes the browser (deploy/tv-kiosk)
    GAME = "game"  # The game: scenario, elements, party and enemies, the route
    DARK = "dark"  # Black, so the TV gives off no light in the room
    RAVEN = "raven"  # A calm waiting screen with the logo, e.g. while the table is set up


class TvScreenRequest(BaseModel):
    screen: TvScreen


class LightsSwitch(StrEnum):
    """Whether the lights follow the game, picked on the phone."""

    OFF = "off"  # Turned off once and then left alone, so they can be used as usual, e.g. after the game
    GAME = "game"


class LightsSwitchRequest(BaseModel):
    switch: LightsSwitch


class StandeeStatus(BaseModel):
    """One monster standee on the board."""

    number: int
    health: int
    max_health: int
    is_elite: bool
    conditions: list[str]


class TurnEntry(BaseModel):
    """A character or a monster type in X-Haven's initiative list, as the TV shows it."""

    name: str  # For a character the name the players gave it in X-Haven, else its class
    character_class: str | None  # Characters only
    is_character: bool
    turn_state: str  # NOT_DONE, CURRENT or DONE
    is_ally: bool
    conditions: list[str]  # E.g. ["poison", "strengthen"]. For a monster, see its standees
    # Characters only: X-Haven sends no initiative for monsters, and their health is per standee
    initiative: int | None
    health: int | None
    max_health: int | None
    level: int | None
    xp: int | None
    summons: int
    standees: list[StandeeStatus]  # Monsters only, by number


class Status(BaseModel):
    x_haven_address: str
    connected_to_x_haven: bool
    game_state_error: str | None  # Why X-Haven's newest game state couldn't be read, see GloomravenManager
    scenario: str | None
    round: int | None
    game_phase: GamePhase | None
    game_phase_since: datetime | None
    victory_at: datetime | None  # The TV celebrates when this changes
    active_elements: dict[str, str]  # Element name to level name, e.g. {"FIRE": "HALF"}
    choosing_initiative: bool  # While the players pick their cards, before the turns of a round are played
    turn_order: list[TurnEntry]  # Empty without a scenario
    n_controlled_lights: int
    lights_follow_elements: bool  # False in phases without elements, see ELEMENT_PHASES
    light_scene: SceneStatus | None  # The scene the lights show while no element does. None: their own state
    demo_elements: dict[str, str] | None  # Like active_elements, while a demo runs
    demo_seconds_left: int | None
    preview_seconds_left: int | None  # While a scene is tried out, see light_scene
    music_status: str | None  # None while Spotify isn't set up or no phase was picked
    # Whether the threads that change the lights and play the music still run. None without lights or Spotify
    lights_running: bool | None
    music_running: bool | None
    lights_switch: LightsSwitch | None  # None without lights
    tv_screen: TvScreen


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class GamePhaseOption(BaseModel):
    phase: GamePhase
    title: str


class GamePhaseRequest(BaseModel):
    phase: GamePhase


class LoopRequest(BaseModel):
    loop_from: float | None = Field(ge=0)  # Seconds into the sound, or None to play it once


class PlayerToken(BaseModel):
    access_token: str


class TagsRequest(BaseModel):
    tags: list[str]


class Lights(BaseModel):
    brand: SupportedBrands
    lights: list[AvailableLight]
    names: dict[str, str]  # See LightSelection.names_by_brand


class LightSelectionRequest(BaseModel):
    # At least one: an empty selection means all lights, which is not what unchecking everything suggests
    light_keys: list[str] = Field(min_length=1)


class SettingsResponse(BaseModel):
    values: Settings
    json_schema: dict[str, Any]  # The web UI builds its settings form from this


class PulseRequest(BaseModel):
    light_keys: list[str] = Field(min_length=1)


class DemoRequest(BaseModel):
    elements: dict[str, str]  # Element name to level name, like Status.active_elements


class NamesRequest(BaseModel):
    names: dict[str, str]


def _get_status(manager: GloomravenManager, music_player: MusicPlayer | None, tv_screen: TvScreen) -> Status:
    game_state = manager.last_game_state
    controller = manager.smartlight_controller
    return Status(
        x_haven_address=f"{manager.gloomhaven_client.server_ip}:{manager.gloomhaven_client.server_port}",
        connected_to_x_haven=manager.connected_to_x_haven,
        game_state_error=manager.game_state_error,
        scenario=game_state.scenario if game_state else None,
        round=game_state.round if game_state else None,
        game_phase=manager.game_phase,
        game_phase_since=manager.game_phase_since,
        victory_at=manager.victory_at,
        active_elements={
            element.name: level.name
            for element, level in (game_state.element_state.items() if game_state else [])
            if level != ElementLevel.INERT
        },
        choosing_initiative=game_state.round_state == RoundState.CHOOSE_INITIATIVE if game_state else False,
        turn_order=_get_turn_order(game_state),
        n_controlled_lights=len(controller.light_ids) if controller else 0,
        lights_follow_elements=controller.follows_game_elements if controller else False,
        light_scene=_get_scene_status(controller),
        demo_elements=(
            {element.name: level.name for element, level in controller.demo_elements.items()}
            if controller and controller.demo_elements is not None
            else None
        ),
        demo_seconds_left=controller.demo_seconds_left if controller else None,
        preview_seconds_left=controller.preview_seconds_left if controller else None,
        music_status=music_player.status if music_player else None,
        lights_running=controller.is_running if controller else None,
        music_running=music_player.is_running if music_player else None,
        lights_switch=(LightsSwitch.OFF if controller.switched_off else LightsSwitch.GAME) if controller else None,
        tv_screen=tv_screen,
    )


def _get_turn_order(game_state: GameState | None) -> list[TurnEntry]:
    if game_state is None:
        return []
    # A monster type without standees isn't on the board (yet), so it has no turn
    return [
        _get_turn_entry(item)
        for item in game_state.current_list
        if not isinstance(item, MonsterCharacter) or item.monster_instances
    ]


def _condition_words(conditions: list[Condition]) -> list[str]:
    # The stronger kinds are the same condition to the players: wound 2 is a wound, poison 3 a poison. The conditions
    # that stand for a character (an escort's target) mean nothing on their own, so they are left out
    return list(
        dict.fromkeys(
            condition.name.lower().rstrip("234")
            for condition in conditions
            if not condition.name.startswith("CHARACTER")
        )
    )


def _get_turn_entry(item: CharacterOrMonster) -> TurnEntry:
    if isinstance(item, MonsterCharacter):
        return TurnEntry(
            name=item.type,
            character_class=None,
            is_character=False,
            turn_state=TurnState(item.turn_state).name,
            is_ally=item.is_ally,
            conditions=[],
            initiative=None,
            health=None,
            max_health=None,
            level=None,
            xp=None,
            summons=0,
            standees=[
                StandeeStatus(
                    number=instance.standee_nr,
                    health=instance.health,
                    max_health=instance.max_health,
                    is_elite=instance.type == MonsterType.ELITE,
                    conditions=_condition_words(instance.conditions),
                )
                for instance in sorted(item.monster_instances, key=lambda instance: instance.standee_nr)
            ],
        )
    state = item.character_state
    return TurnEntry(
        name=state.display or item.character_class,
        character_class=item.character_class,
        is_character=True,
        turn_state=TurnState(item.turn_state).name,
        is_ally=True,
        conditions=_condition_words(state.conditions),
        initiative=state.initiative,
        health=state.health,
        max_health=state.max_health,
        level=state.level,
        xp=state.xp,
        summons=len(state.summon_list),
        standees=[],
    )


def _get_scene_status(controller: SmartlightController | None) -> SceneStatus | None:
    chosen_scene = controller.chosen_scene if controller else None
    if chosen_scene is None:
        return None
    return SceneStatus(scene=chosen_scene.scene, source=chosen_scene.source, name=chosen_scene.name)


def _parse_elements(elements: dict[str, str]) -> dict[Element, ElementLevel]:
    try:
        return {Element[element]: ElementLevel[level] for element, level in elements.items()}
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=f"Unknown element or level: {exc}") from exc


def _get_music_player(music_player: MusicPlayer | None) -> MusicPlayer:
    if music_player is None:
        raise HTTPException(
            status_code=409, detail="Spotify is not set up. Set SPOTIPY_CLIENT_ID and SPOTIPY_CLIENT_SECRET in .env"
        )
    return music_player


def _get_controller(manager: GloomravenManager) -> SmartlightController:
    if manager.smartlight_controller is None:
        raise HTTPException(status_code=409, detail="No smartlights configured. Start gloomraven with --sl_type")
    return manager.smartlight_controller


def create_app(
    manager: GloomravenManager,
    brand: SupportedBrands | None,
    light_selection_store: LightSelectionStore,
    settings_store: SettingsStore,
    music_player: MusicPlayer | None,
    sound_player: SoundPlayer,
    ghs_client: GhsClient | None,
    campaign_tracker: CampaignTracker,
    reminder_book: ReminderBook,
) -> FastAPI:
    app = FastAPI(title="Gloomraven")
    # Not saved: after a restart the TV is off, so the Pi opens no browser until the phone asks for it
    tv_screen = TvScreen.OFF

    def get_brand() -> SupportedBrands:
        if brand is None:
            raise HTTPException(status_code=409, detail="No smartlights configured. Start gloomraven with --sl_type")
        return brand

    def get_lights() -> Lights:
        controller, light_brand = _get_controller(manager), get_brand()
        return Lights(
            brand=light_brand,
            lights=controller.smartlight_client.list_available_lights(),
            names=light_selection_store.load_names(light_brand),
        )

    @app.get("/")
    def get_index() -> FileResponse:
        return FileResponse(STATIC_PATH / "index.html")

    @app.get("/tv")
    def get_tv() -> FileResponse:
        """Serve the screen for the TV, which shows the game to the table while the phones keep the controls."""
        return FileResponse(STATIC_PATH / "tv.html")

    @app.get("/speaker")
    def get_speaker() -> FileResponse:
        """Serve the Pi's Spotify speaker Woonkamer, which a hidden browser on the Pi keeps open."""
        return FileResponse(STATIC_PATH / "speaker.html")

    app.mount("/static", StaticFiles(directory=STATIC_PATH), name="static")  # E.g. the fonts

    @app.get("/api/status")
    def get_status() -> Status:
        return _get_status(manager, music_player, tv_screen)

    @app.get("/api/campaign")
    def get_campaign() -> CampaignStatus:
        """Give the campaign as Secretariat has it, for the town phases."""
        game = campaign_tracker.game
        return CampaignStatus(
            address=ghs_client.address if ghs_client else None,
            connected=ghs_client.connected if ghs_client else False,
            error=ghs_client.error if ghs_client else None,
            edition=game.party.edition or game.edition if game else None,
            party=campaign_tracker.get_party(),
            last_scenario=campaign_tracker.last_scenario,
            reminders=reminder_book.get_open(),
        )

    @app.post("/api/campaign/reminders/{reminder_id}/done", status_code=204)
    def mark_reminder_done(reminder_id: int) -> None:
        try:
            reminder_book.mark_done(reminder_id)
        except UnknownReminderError as exc:
            raise HTTPException(status_code=404, detail=f"No reminder {reminder_id}") from exc

    @app.get("/api/phases")
    def get_game_phases() -> list[GamePhaseOption]:
        return [GamePhaseOption(phase=phase, title=GAME_PHASE_TITLES[phase]) for phase in GamePhase]

    @app.put("/api/phase")
    def set_game_phase(request: GamePhaseRequest) -> Status:
        manager.set_game_phase(request.phase)
        return _get_status(manager, music_player, tv_screen)

    @app.put("/api/tv")
    def set_tv_screen(request: TvScreenRequest) -> Status:
        nonlocal tv_screen
        tv_screen = request.screen
        return _get_status(manager, music_player, tv_screen)

    @app.post("/api/victory", status_code=204)
    def declare_victory() -> None:
        """Celebrate the scenario that was just won, e.g. with a light show."""
        manager.declare_victory()

    @app.get("/api/sounds")
    def get_sounds() -> list[Sound]:
        return sound_player.list_sounds()

    @app.put("/api/sounds/{file_name}", status_code=204)
    async def put_sound(file_name: str, request: Request) -> None:
        """Add a sound from the request's body: curl -T victory.mp3 http://<pi>:4568/api/sounds/victory.mp3."""
        content = await request.body()
        if len(content) > MAX_SOUND_FILE_BYTES:
            detail = f"A sound can be {MAX_SOUND_FILE_BYTES // 1_000_000} MB at most"
            raise HTTPException(status_code=413, detail=detail)
        try:
            sound_player.save_sound(file_name, content)
        except SoundError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.put("/api/sounds/{name}/loop", status_code=204)
    def set_sound_loop(name: str, request: LoopRequest) -> None:
        try:
            sound_player.set_loop_start(name, request.loop_from)
        except UnknownSoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.put("/api/sounds/{name}/options", status_code=204)
    def set_sound_options(name: str, request: SoundOptions) -> None:
        try:
            sound_player.set_options(name, request)
        except UnknownSoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/sounds/{name}", status_code=204)
    def delete_sound(name: str) -> None:
        try:
            sound_player.delete_sound(name)
        except UnknownSoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sounds/stop", status_code=204)
    def stop_sound() -> None:
        sound_player.stop()

    @app.post("/api/sounds/{name}/play", status_code=204)
    def play_sound(name: str) -> None:
        try:
            sound_player.play(name)
        except UnknownSoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except SoundError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.put("/api/light-show/{show}", status_code=204)
    def play_light_show(show: LightShow) -> None:
        """Play a light show to try it out, also when the light shows are switched off."""
        _get_controller(manager).play_show(show)

    @app.get("/api/music/playlists")
    def get_playlists(refresh: bool = False) -> list[SpotifyPlaylist]:
        try:
            return _get_music_player(music_player).spotify_client.fetch_my_playlists(refresh=refresh)
        except SpotifyNotAuthorizedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except SpotifyError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/api/music/player-token")
    def get_player_token(request: Request) -> PlayerToken:
        """
        Give the speaker page a Spotify token, so the Pi itself plays the music as the speaker Woonkamer.

        Only to the Pi itself, where the speaker page runs: the token can play and read the account, so it doesn't go to
        every device on the wifi.
        """
        if request.client is None or request.client.host not in LOCAL_HOSTS:
            raise HTTPException(status_code=403, detail="Only the speaker page on the Pi itself gets a Spotify token")
        try:
            return PlayerToken(access_token=_get_music_player(music_player).spotify_client.fetch_player_token())
        except SpotifyNotAuthorizedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except SpotifyError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.put("/api/music/playlists/{playlist_id}/tags")
    def set_playlist_tags(playlist_id: str, request: TagsRequest) -> SpotifyPlaylist:
        tags = list(dict.fromkeys(tag.strip() for tag in request.tags if tag.strip()))  # Without blanks or doubles
        try:
            return _get_music_player(music_player).spotify_client.set_playlist_tags(playlist_id, tags)
        except SpotifyNotAuthorizedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except SpotifyError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/api/lights")
    def get_available_lights() -> Lights:
        return get_lights()

    @app.put("/api/lights")
    def select_lights(request: LightSelectionRequest) -> Lights:
        controller = _get_controller(manager)
        available_keys = {light.key for light in controller.smartlight_client.list_available_lights()}
        if unknown_keys := set(request.light_keys) - available_keys:
            raise HTTPException(status_code=422, detail=f"Unknown lights: {sorted(unknown_keys)}")
        light_selection_store.save(get_brand(), request.light_keys)
        controller.select_lights(request.light_keys)
        return get_lights()

    @app.put("/api/lights/names")
    def save_names(request: NamesRequest) -> Lights:
        light_selection_store.save_names(get_brand(), request.names)
        return get_lights()

    @app.put("/api/lights/switch")
    def set_lights_switch(request: LightsSwitchRequest) -> Status:
        controller = _get_controller(manager)
        if request.switch == LightsSwitch.OFF:
            controller.switch_off()
        else:
            controller.switch_on()
        return _get_status(manager, music_player, tv_screen)

    @app.post("/api/lights/pulse", status_code=204)
    def pulse_lights(request: PulseRequest) -> None:
        _get_controller(manager).pulse_lights(request.light_keys)

    @app.get("/api/lights/color")
    def read_light_color(key: str) -> ElementColor:
        """Read the colour a light shows now, in the form of a colour setting, so it can be copied into one."""
        try:
            color = _get_controller(manager).read_light_color(key)
        except UnknownLightError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except LightReadError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        if color.is_off:
            raise HTTPException(status_code=409, detail="That light is off, so it has no colour to copy")
        return ElementColor(color=color.to_hex(), brightness=color.brightness)

    @app.get("/api/settings")
    def get_settings() -> SettingsResponse:
        return SettingsResponse(values=settings_store.load(), json_schema=Settings.model_json_schema())

    @app.put("/api/settings")
    def save_settings(settings: Settings) -> SettingsResponse:
        settings_store.save(settings)
        if manager.smartlight_controller:
            manager.smartlight_controller.apply_settings(settings)
        if music_player:
            music_player.apply_settings(settings.music)
        return get_settings()

    @app.put("/api/scene-preview")
    def start_scene_preview(scene: LightScene) -> Status:
        _get_controller(manager).start_preview(scene)
        return _get_status(manager, music_player, tv_screen)

    @app.delete("/api/scene-preview")
    def stop_scene_preview() -> Status:
        _get_controller(manager).stop_preview()
        return _get_status(manager, music_player, tv_screen)

    @app.put("/api/demo")
    def start_demo(request: DemoRequest) -> Status:
        _get_controller(manager).start_demo(_parse_elements(request.elements))
        return _get_status(manager, music_player, tv_screen)

    @app.delete("/api/demo")
    def stop_demo() -> Status:
        _get_controller(manager).stop_demo()
        return _get_status(manager, music_player, tv_screen)

    @app.post("/api/lights/rediscover")
    def rediscover_lights() -> Lights:
        _get_controller(manager).rediscover_lights()
        return get_lights()

    @app.get("/api/logs")
    def get_logs(
        level: LogLevel = LogLevel.DEBUG,
        since: datetime | None = None,  # ISO 8601 with a time zone, e.g. 2026-11-29T19:00Z
        limit: Annotated[int, Query(ge=1, le=10_000)] = 500,
        update_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if since is not None and since.tzinfo is None:
            raise HTTPException(status_code=422, detail="since needs a time zone, e.g. 2026-11-29T19:00Z")
        return read_log_records(
            min_level=logging.getLevelNamesMapping()[level], since=since, limit=limit, update_id=update_id
        )

    return app


def start_web_server(
    manager: GloomravenManager,
    brand: SupportedBrands | None,
    light_selection_store: LightSelectionStore,
    settings_store: SettingsStore,
    music_player: MusicPlayer | None,
    sound_player: SoundPlayer,
    ghs_client: GhsClient | None,
    campaign_tracker: CampaignTracker,
    reminder_book: ReminderBook,
) -> None:
    """Serve the web UI from a background thread, so the main thread keeps handling Ctrl+C and SIGTERM."""
    # No access log: every open page polls the status every few seconds
    uvicorn_config = uvicorn.Config(
        create_app(
            manager,
            brand,
            light_selection_store,
            settings_store,
            music_player,
            sound_player,
            ghs_client,
            campaign_tracker,
            reminder_book,
        ),
        host=CONFIG.web_host,
        port=CONFIG.web_port,
        access_log=False,
    )
    server = uvicorn.Server(uvicorn_config)
    Thread(target=server.run, daemon=True, name="web-server").start()
    logger.info("Web UI on port %s", CONFIG.web_port)
