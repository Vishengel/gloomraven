import logging
import socket
import time
from contextlib import nullcontext
from datetime import UTC, datetime

from gloomraven.data_model.game_state import GameState
from gloomraven.game_phase import GamePhase, GamePhaseListener, GameStateListener, ScenarioWonListener
from gloomraven.gloomhaven_app_clients.x_haven_client.x_haven_client import UnreadableGameStateError, XHavenClient
from gloomraven.log_config import start_update
from gloomraven.smartlight_control.smartlight_clients.smartlight_client import (
    SmartlightClient,
)
from gloomraven.smartlight_control.smartlight_controller import SmartlightController

logger = logging.getLogger(__name__)


class GloomravenManager:
    # Back off while the X-Haven server is down, which can be for months between campaigns
    MIN_RECONNECT_DELAY: float = 1.0  # Seconds
    MAX_RECONNECT_DELAY: float = 60.0  # Seconds

    def __init__(
        self,
        gloomhaven_client: XHavenClient,
        smartlight_client: SmartlightClient | None,
    ):
        self.gloomhaven_client = gloomhaven_client
        self.smartlight_controller = SmartlightController(smartlight_client) if smartlight_client else None
        # Read by the web UI from another thread; each is replaced as a whole, never changed in place
        self.connected_to_x_haven = False
        self.last_game_state: GameState | None = None
        # Why the newest game state from X-Haven was rejected, until one is read again. The lights don't follow it
        self.game_state_error: str | None = None
        self.game_phase: GamePhase | None = None  # Set from the web UI; X-Haven doesn't know the phase
        self.game_phase_since: datetime | None = None  # When the game moved to this phase
        self.victory_at: datetime | None = None  # When the table last said a scenario was won
        self._game_phase_listeners: list[GamePhaseListener] = []
        self._scenario_won_listeners: list[ScenarioWonListener] = []
        self._game_state_listeners: list[GameStateListener] = []
        if self.smartlight_controller:
            self.add_game_phase_listener(self.smartlight_controller)
            self.add_scenario_won_listener(self.smartlight_controller)

    def run(self) -> None:
        """
        Process game states until interrupted, reconnecting whenever the X-Haven server can't be reached.

        The lights are restored however this exits.
        """
        with self.smartlight_controller or nullcontext():
            reconnect_delay = self.MIN_RECONNECT_DELAY
            while True:
                try:
                    connection = self.gloomhaven_client.connect()
                except OSError as exc:
                    logger.warning(
                        "Could not connect to the X-Haven server at %s:%s: %r. Retrying in %s seconds",
                        self.gloomhaven_client.server_ip,
                        self.gloomhaven_client.server_port,
                        exc,
                        reconnect_delay,
                    )
                    time.sleep(reconnect_delay)
                    reconnect_delay = min(reconnect_delay * 2, self.MAX_RECONNECT_DELAY)
                    continue

                reconnect_delay = self.MIN_RECONNECT_DELAY
                self.connected_to_x_haven = True
                try:
                    self._process_game_states(connection)
                except OSError as exc:
                    logger.warning("Lost the connection to the X-Haven server: %r", exc)
                finally:
                    self.connected_to_x_haven = False

    def _process_game_states(self, connection: socket.socket) -> None:
        with connection:
            while True:
                start_update()
                try:
                    game_state = self.gloomhaven_client.receive_data(connection)
                except UnreadableGameStateError as exc:
                    # The cause lists every value that doesn't fit, the UI only says that something is wrong
                    logger.error("Could not read the game state from X-Haven: %s", exc.__cause__ or exc)
                    self.game_state_error = str(exc)
                    continue
                if game_state:
                    self.game_state_error = None
                    self.update(game_state)

    def add_game_phase_listener(self, listener: GamePhaseListener) -> None:
        self._game_phase_listeners.append(listener)

    def add_game_state_listener(self, listener: GameStateListener) -> None:
        self._game_state_listeners.append(listener)

    def add_scenario_won_listener(self, listener: ScenarioWonListener) -> None:
        self._scenario_won_listeners.append(listener)

    def declare_victory(self) -> None:
        self.victory_at = datetime.now(UTC)
        logger.info("Scenario %s is won", self.last_game_state.scenario if self.last_game_state else None)
        for listener in self._scenario_won_listeners:
            listener.on_scenario_won()

    def set_game_phase(self, game_phase: GamePhase) -> None:
        """Tell the listeners, also when the phase stays the same: picking it again e.g. restarts the music."""
        if game_phase != self.game_phase:
            self.game_phase_since = datetime.now(UTC)
        self.game_phase = game_phase
        logger.info("Game phase is now %s", game_phase)
        for listener in self._game_phase_listeners:
            listener.on_game_phase_set(game_phase)

    def update(self, game_state: GameState):
        self.last_game_state = game_state
        if self.smartlight_controller:
            self.smartlight_controller.update(game_state)
        for listener in self._game_state_listeners:
            listener.on_game_state(game_state)
