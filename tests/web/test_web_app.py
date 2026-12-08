from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gloomraven.gloomhaven_app_clients.x_haven_client.x_haven_client import XHavenClient
from gloomraven.gloomraven_manager import GloomravenManager
from gloomraven.settings import SettingsStore
from gloomraven.smartlight_control.light_selection_store import LightSelectionStore
from gloomraven.smartlight_control.smartlight_clients.smartlight_types import SupportedBrands
from gloomraven.web.web_app import create_app
from tests.conftest import FakeSmartlightClient


def _create_test_client(tmp_path: Path, smartlight_client: FakeSmartlightClient | None) -> TestClient:
    manager = GloomravenManager(XHavenClient("127.0.0.1", 4567), smartlight_client)
    app = create_app(
        manager=manager,
        brand=SupportedBrands.WIZ if smartlight_client else None,
        light_selection_store=LightSelectionStore(tmp_path / "light_selection.json"),
        settings_store=SettingsStore(tmp_path / "settings.json"),
        music_player=None,
    )
    return TestClient(app)


@pytest.fixture
def client_without_lights(tmp_path: Path) -> TestClient:
    return _create_test_client(tmp_path, smartlight_client=None)


@pytest.fixture
def client(tmp_path: Path, smartlight_client: FakeSmartlightClient) -> TestClient:
    return _create_test_client(tmp_path, smartlight_client)


def test_status_without_lights(client_without_lights: TestClient):
    actual = client_without_lights.get("/api/status").json()

    assert actual["n_controlled_lights"] == 0
    assert actual["connected_to_x_haven"] is False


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
    assert actual["lights_follow_elements"] is False
