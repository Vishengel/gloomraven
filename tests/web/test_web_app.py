from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gloomraven.campaign.campaign_tracker import CampaignTracker
from gloomraven.campaign.reminders import ReminderBook
from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.data_model.ghs_game import GhsGame
from gloomraven.gloomhaven_app_clients.x_haven_client.table_state import table_state_from_game_state
from gloomraven.gloomhaven_app_clients.x_haven_client.x_haven_client import XHavenClient
from gloomraven.gloomraven_manager import GloomravenManager
from gloomraven.music.music_player import MusicPlayer
from gloomraven.settings import SettingsStore
from gloomraven.smartlight_control.light_selection_store import LightSelectionStore
from gloomraven.smartlight_control.smartlight_clients.smartlight_types import SupportedBrands
from gloomraven.sounds.sound_player import SoundPlayer
from gloomraven.table_state import TableState
from gloomraven.web.web_app import create_app
from tests.conftest import FakeSmartlightClient


def _create_test_client(
    tmp_path: Path,
    smartlight_client: FakeSmartlightClient | None,
    manager: GloomravenManager | None = None,
    campaign_tracker: CampaignTracker | None = None,
    music_player: MusicPlayer | None = None,
    client_host: str = "testclient",
) -> TestClient:
    manager = manager or GloomravenManager([XHavenClient("127.0.0.1", 4567)], smartlight_client)
    app = create_app(
        manager=manager,
        brand=SupportedBrands.WIZ if smartlight_client else None,
        light_selection_store=LightSelectionStore(tmp_path / "light_selection.json"),
        settings_store=SettingsStore(tmp_path / "settings.json"),
        music_player=music_player,
        sound_player=SoundPlayer(tmp_path / "sounds"),
        ghs_client=None,
        campaign_tracker=campaign_tracker or CampaignTracker(),
        reminder_book=ReminderBook(tmp_path / "campaign_reminders.json"),
    )
    return TestClient(app, client=(client_host, 50000))


@pytest.fixture
def client_without_lights(tmp_path: Path) -> TestClient:
    return _create_test_client(tmp_path, smartlight_client=None)


@pytest.fixture
def client(tmp_path: Path, smartlight_client: FakeSmartlightClient) -> TestClient:
    return _create_test_client(tmp_path, smartlight_client)


def test_status_without_lights(client_without_lights: TestClient):
    actual = client_without_lights.get("/api/status").json()

    assert actual["n_controlled_lights"] == 0
    assert actual["connected"] is False
    assert actual["game_apps"] == [{"name": "X-Haven", "address": "127.0.0.1:4567", "connected": False, "error": None}]


@pytest.mark.parametrize("path", ["/", "/tv"])
def test_pages_are_served(client_without_lights: TestClient, path: str):
    actual = client_without_lights.get(path)

    assert actual.status_code == 200
    assert actual.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/lights", None),
        ("PUT", "/api/lights", {"light_keys": ["a8bb50aa0000"]}),
        ("PUT", "/api/lights/names", {"names": {"a8bb50aa0000": "Lamp"}}),
    ],
)
def test_lights_api_without_lights_is_a_conflict(client_without_lights: TestClient, method: str, path: str, body):
    actual = client_without_lights.request(method, path, json=body)

    assert actual.status_code == 409


def test_select_lights(client: TestClient):
    actual = client.put("/api/lights", json={"light_keys": ["a8bb50aa0001"]}).json()

    assert [light["key"] for light in actual["lights"] if light["selected"]] == ["a8bb50aa0001"]
    assert client.get("/api/status").json()["n_controlled_lights"] == 1


def test_select_unknown_lights_is_refused(client: TestClient):
    assert client.put("/api/lights", json={"light_keys": ["nope"]}).status_code == 422


def test_settings_round_trip(client: TestClient):
    settings = client.get("/api/settings").json()["values"]
    settings["tint_strength"] = 55

    client.put("/api/settings", json=settings)

    assert client.get("/api/settings").json()["values"]["tint_strength"] == 55


def test_set_game_phase(client: TestClient):
    actual = client.put("/api/phase", json={"phase": "town"}).json()

    assert actual["game_phase"] == "town"
    assert actual["game_phase_since"] is not None
    assert actual["lights_follow_elements"] is False


def test_picking_the_same_phase_again_keeps_when_it_began(client: TestClient):
    first = client.put("/api/phase", json={"phase": "town"}).json()

    actual = client.put("/api/phase", json={"phase": "town"}).json()

    assert actual["game_phase_since"] == first["game_phase_since"]


def test_status_shows_an_unreadable_game_state(tmp_path: Path):
    x_haven_client = XHavenClient("127.0.0.1", 4567)
    x_haven_client.error = "X-Haven sent a game state Gloomraven can't read: 1 values don't fit"

    actual = _create_test_client(tmp_path, None, GloomravenManager([x_haven_client], None)).get("/api/status").json()

    assert actual["game_apps"][0]["error"] == x_haven_client.error


def test_tv_screen_is_picked_on_the_phone(client_without_lights: TestClient):
    before = client_without_lights.get("/api/status").json()

    actual = client_without_lights.put("/api/tv", json={"screen": "dark"}).json()

    assert before["tv_screen"] == "off"
    assert actual["tv_screen"] == "dark"
    assert client_without_lights.get("/api/status").json()["tv_screen"] == "dark"


def test_the_lights_are_switched_off_and_on_from_the_phone(client: TestClient):
    before = client.get("/api/status").json()

    off = client.put("/api/lights/switch", json={"switch": "off"}).json()
    game = client.put("/api/lights/switch", json={"switch": "game"}).json()

    assert before["lights_switch"] == "game"
    assert off["lights_switch"] == "off"
    assert game["lights_switch"] == "game"


def test_there_is_no_lights_switch_without_lights(client_without_lights: TestClient):
    assert client_without_lights.get("/api/status").json()["lights_switch"] is None
    assert client_without_lights.put("/api/lights/switch", json={"switch": "off"}).status_code == 409


def test_status_shows_the_active_elements(tmp_path: Path):
    manager = GloomravenManager([], None)
    manager.update(
        TableState(
            scenario="#3 Inox Encampment",
            campaign="Gloomhaven",
            round=2,
            choosing_initiative=True,
            elements={Element.FIRE: ElementLevel.HALF, Element.ICE: ElementLevel.INERT},
        )
    )

    actual = _create_test_client(tmp_path, None, manager).get("/api/status").json()

    assert (actual["scenario"], actual["round"], actual["choosing_initiative"]) == ("#3 Inox Encampment", 2, True)
    assert actual["active_elements"] == {"FIRE": "HALF"}


def test_status_shows_the_turn_order(tmp_path: Path):
    x_haven_client = XHavenClient("127.0.0.1", 4567)
    manager = GloomravenManager([x_haven_client], None)
    fixture = Path(__file__).parents[1] / "fixtures" / "x_haven" / "combat_server.txt"
    game_state = x_haven_client.process_server_message(fixture.read_text(encoding="utf-8"))
    assert game_state is not None
    manager.update(table_state_from_game_state(game_state))

    actual = _create_test_client(tmp_path, None, manager).get("/api/status").json()

    assert actual["choosing_initiative"] is False
    assert [(entry["name"], entry["turn_state"]) for entry in actual["turn_order"]] == [
        ("Brute", "DONE"),
        ("Bandit Guard", "CURRENT"),
        ("Mindthief", "NOT_DONE"),
        ("Living Bones", "NOT_DONE"),
    ]
    brute, bandits, mindthief, _ = actual["turn_order"]
    assert (brute["initiative"], brute["health"], brute["max_health"], brute["xp"]) == (12, 9, 10, 7)
    assert bandits["health"] is None
    assert [(standee["number"], standee["health"], standee["is_elite"]) for standee in bandits["standees"]] == [
        (1, 7, True),
        (3, 5, False),
    ]
    assert bandits["standees"][0]["conditions"] == ["wound"]
    assert (mindthief["conditions"], mindthief["summons"]) == (["strengthen"], 1)


def test_status_shows_whether_the_lights_run(client: TestClient):
    assert client.get("/api/status").json()["lights_running"] is False  # Never started in this test


@pytest.mark.parametrize("path", ["/", "/tv"])
def test_pages_are_checked_for_an_update_on_each_load(client_without_lights: TestClient, path: str):
    actual = client_without_lights.get(path)

    assert actual.headers["cache-control"] == "no-cache"


def test_the_fonts_are_served(client: TestClient):
    actual = client.get("/static/fonts/eb-garamond.woff2")

    assert actual.status_code == 200


def test_victory_tells_the_listeners(tmp_path: Path, smartlight_client: FakeSmartlightClient):
    manager = GloomravenManager([XHavenClient("127.0.0.1", 4567)], smartlight_client)
    won: list[bool] = []
    manager.add_scenario_won_listener(_ScenarioWonRecorder(won))
    client = _create_test_client(tmp_path, smartlight_client, manager)

    actual = client.post("/api/victory")

    assert actual.status_code == 204
    assert won == [True]
    assert manager.smartlight_controller is not None and manager.smartlight_controller._show is not None


def test_victory_without_lights_still_works(client_without_lights: TestClient):
    assert client_without_lights.post("/api/victory").status_code == 204


def test_status_shows_when_the_scenario_was_won(client_without_lights: TestClient):
    assert client_without_lights.get("/api/status").json()["victory_at"] is None

    client_without_lights.post("/api/victory")

    assert client_without_lights.get("/api/status").json()["victory_at"] is not None


def test_try_out_a_light_show(client: TestClient):
    assert client.put("/api/light-show/combat_start").status_code == 204
    assert client.put("/api/light-show/fireworks").status_code == 422


class _ScenarioWonRecorder:
    def __init__(self, won: list[bool]):
        self.won = won

    def on_scenario_won(self) -> None:
        self.won.append(True)


def test_an_uploaded_sound_is_listed(client_without_lights: TestClient):
    upload = client_without_lights.put("/api/sounds/victory.mp3", content=b"fanfare")

    assert upload.status_code == 204
    assert client_without_lights.get("/api/sounds").json() == [
        {"name": "victory", "loop_from": 6.02, "loop_to": 9.70, "play_on": ["victory"]}
    ]


def test_a_sound_with_a_bad_name_is_refused(client_without_lights: TestClient):
    actual = client_without_lights.put("/api/sounds/victory.exe", content=b"")

    assert actual.status_code == 422


def test_playing_an_unknown_sound_is_not_found(client_without_lights: TestClient):
    actual = client_without_lights.post("/api/sounds/fart/play")

    assert actual.status_code == 404


def test_a_loop_start_is_listed_with_the_sound(client_without_lights: TestClient):
    client_without_lights.put("/api/sounds/victory.mp3", content=b"fanfare")

    actual = client_without_lights.put("/api/sounds/victory/loop", json={"loop_from": 6.25})

    assert actual.status_code == 204
    assert client_without_lights.get("/api/sounds").json() == [
        {"name": "victory", "loop_from": 6.25, "loop_to": None, "play_on": ["victory"]}
    ]


def test_a_sound_can_be_set_to_play_on_air(client_without_lights: TestClient):
    client_without_lights.put("/api/sounds/fart.mp3", content=b"prrt")

    actual = client_without_lights.put(
        "/api/sounds/fart/options", json={"loop_from": None, "loop_to": None, "play_on": ["air_infused"]}
    )

    assert actual.status_code == 204
    assert client_without_lights.get("/api/sounds").json() == [
        {"name": "fart", "loop_from": None, "loop_to": None, "play_on": ["air_infused"]}
    ]


def test_a_deleted_sound_is_no_longer_listed(client_without_lights: TestClient):
    client_without_lights.put("/api/sounds/fart.mp3", content=b"prrt")

    actual = client_without_lights.delete("/api/sounds/fart")

    assert actual.status_code == 204
    assert client_without_lights.get("/api/sounds").json() == []


def test_campaign_without_secretariat(client_without_lights: TestClient):
    actual = client_without_lights.get("/api/campaign").json()

    assert actual["connected"] is False
    assert actual["party"] is None


def test_campaign_from_secretariat(tmp_path: Path):
    tracker = CampaignTracker()
    fixture = Path(__file__).parents[1] / "fixtures" / "ghs" / "game.json"
    tracker.on_game(GhsGame.model_validate_json(fixture.read_text()))
    client = _create_test_client(tmp_path, smartlight_client=None, campaign_tracker=tracker)

    actual = client.get("/api/campaign").json()

    assert actual["edition"] == "gh"
    assert actual["party"]["prosperity_level"] == 2
    assert actual["party"]["characters"][0]["name"] == "Grimbold"


def test_unknown_reminder_is_not_found(client_without_lights: TestClient):
    actual = client_without_lights.post("/api/campaign/reminders/99/done")

    assert actual.status_code == 404


class _FakePlayerTokenClient:
    def fetch_player_token(self) -> str:
        return "player-token"


class _FakeMusicPlayer:
    spotify_client = _FakePlayerTokenClient()


def test_the_tv_page_on_the_pi_gets_a_spotify_token(tmp_path: Path):
    music_player: MusicPlayer = _FakeMusicPlayer()  # type: ignore[assignment]
    pi = _create_test_client(tmp_path, None, music_player=music_player, client_host="127.0.0.1")

    assert pi.get("/api/music/player-token").json() == {"access_token": "player-token"}


def test_other_devices_get_no_spotify_token(tmp_path: Path):
    music_player: MusicPlayer = _FakeMusicPlayer()  # type: ignore[assignment]
    phone = _create_test_client(tmp_path, None, music_player=music_player, client_host="192.168.178.20")

    assert phone.get("/api/music/player-token").status_code == 403
