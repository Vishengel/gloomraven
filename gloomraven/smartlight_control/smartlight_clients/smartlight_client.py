import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from gloomraven.smartlight_control.light_color import LightColor

logger = logging.getLogger(__name__)


class LightReadError(Exception):
    """A light's state could not be read, e.g. because it is unplugged."""


class UnknownLightError(LightReadError):
    """No light with this key was found."""


@dataclass(frozen=True)
class AvailableLight:
    key: str  # What identifies the light in the light selection: the MAC address for WiZ, the name for Hue
    description: str
    selected: bool  # Whether the light is controlled
    room: str | None = None  # Id of the room the light is in, when the brand knows it
    group: str | None = None  # Id of the group within the room, unique across rooms. None when not in a group


class SmartlightClient(ABC):
    """
    Base class for a smartlight brand.

    Subclasses only read and write the state of their own lights; saving and restoring that state is shared, so
    every brand gets its lights back to how they were before the game.
    """

    def __init__(self):
        self._saved_states: dict[int, Any] = {}

    def save_states(self) -> None:
        self._saved_states = self._get_light_states(self.get_all_light_ids())
        logger.info("Saved the state of %s lights", len(self._saved_states))

    def restore_states(self, transition_speed: int | None = None) -> None:
        if not self._saved_states:
            return
        logger.info("Restoring the state of %s lights", len(self._saved_states))
        self._set_light_states(self._saved_states, transition_speed)

    def get_saved_colors(self) -> dict[int, LightColor]:
        """Return the colour each light had before the game, e.g. to tint it instead of replacing its colour."""
        return {light_id: self._get_color_from_state(state) for light_id, state in self._saved_states.items()}

    def read_light_color(self, light_key: str) -> LightColor:
        """
        Read the colour a light shows right now, selected or not, e.g. one set in the brand's own app.

        :param light_key: See `AvailableLight.key`.
        :raises UnknownLightError: When there is no light with this key.
        :raises LightReadError: When the light can't be read.
        """
        return self._get_color_from_state(self._read_light_state(light_key))

    def change_color_by_light_ids(
        self, light_ids: list[int], color: LightColor, transition_speed: int | None = None
    ) -> None:
        self.set_light_colors(dict.fromkeys(light_ids, color), transition_speed)

    @abstractmethod
    def _get_color_from_state(self, state: Any) -> LightColor:
        """Approximate the colour a brand-specific light state (see `_get_light_states`) shows."""
        ...

    @abstractmethod
    def _get_light_states(self, light_ids: list[int]) -> dict[int, Any]:
        """Return the brand-specific state of each light, in a form `_set_light_states` can apply again."""
        ...

    @abstractmethod
    def _read_light_state(self, light_key: str) -> Any:
        """Read the brand-specific state of any light found, like `_get_light_states`. Raises as `read_light_color`."""
        ...

    @abstractmethod
    def _set_light_states(self, light_states: dict[int, Any], transition_speed: int | None = None) -> None: ...

    @abstractmethod
    def get_all_light_ids(self) -> list[int]:
        """Return a list of all available light IDs for this client type."""
        ...

    @abstractmethod
    def list_available_lights(self) -> list[AvailableLight]:
        """Return every light found, also the ones that aren't selected."""
        ...

    @abstractmethod
    def select_lights(self, light_keys: list[str]) -> None:
        """Control only the lights with these keys (see `AvailableLight.key`), or all lights when empty."""
        ...

    @abstractmethod
    def pulse_lights(self, light_keys: list[str]) -> None:
        """Briefly pulse these lights, selected or not, so you can see which is which. Restores them afterwards."""
        ...

    @abstractmethod
    def rediscover_lights(self) -> None:
        """Search for lights again, e.g. for one that was off at startup. Keeps the selection."""
        ...

    @abstractmethod
    def set_light_colors(self, colors: dict[int, LightColor], transition_speed: int | None = None) -> None:
        """Give each light its own colour, all at once. A colour that is off switches the light off."""
        ...
