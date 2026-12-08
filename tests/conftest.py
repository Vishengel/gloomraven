from typing import Any

import pytest

from gloomraven.smartlight_control.light_color import LightColor
from gloomraven.smartlight_control.smartlight_clients.smartlight_client import AvailableLight, SmartlightClient


class FakeSmartlightClient(SmartlightClient):
    """Lights that only exist in memory, keyed by a made-up MAC address."""

    def __init__(self, n_lights: int = 3):
        super().__init__()
        self.keys = [f"a8bb50aa000{i}" for i in range(n_lights)]
        self.selected_keys: list[str] = []
        self.colors: dict[int, LightColor] = {}
        self.n_restores = 0

    def _get_color_from_state(self, state: Any) -> LightColor:
        return state

    def _get_light_states(self, light_ids: list[int]) -> dict[int, Any]:
        return {light_id: LightColor(255, 200, 150, brightness=60) for light_id in light_ids}

    def _read_light_state(self, light_key: str) -> Any:
        return LightColor(255, 0, 0, brightness=50)

    def _set_light_states(self, light_states: dict[int, Any], transition_speed: int | None = None) -> None:
        self.n_restores += 1
        self.colors = {}

    def get_all_light_ids(self) -> list[int]:
        return [i for i, key in enumerate(self.keys) if not self.selected_keys or key in self.selected_keys]

    def list_available_lights(self) -> list[AvailableLight]:
        selected = {self.keys[i] for i in self.get_all_light_ids()}
        return [AvailableLight(key=key, description="fake", selected=key in selected) for key in self.keys]

    def select_lights(self, light_keys: list[str]) -> None:
        self.selected_keys = light_keys

    def pulse_lights(self, light_keys: list[str]) -> None:
        pass

    def rediscover_lights(self) -> None:
        pass

    def set_light_colors(self, colors: dict[int, LightColor], transition_speed: int | None = None) -> None:
        self.colors |= colors


@pytest.fixture
def smartlight_client() -> FakeSmartlightClient:
    return FakeSmartlightClient()
