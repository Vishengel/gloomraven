import logging
import time
from contextlib import nullcontext
from datetime import UTC, datetime

from gloomraven.game_phase import ElementListener, GamePhase, GamePhaseListener, ScenarioWonListener
from gloomraven.gloomhaven_app_clients.game_app_client import GameAppClient
from gloomraven.smartlight_control.smartlight_clients.smartlight_client import (
    SmartlightClient,
)
from gloomraven.smartlight_control.smartlight_controller import SmartlightController
from gloomraven.table_state import TableState

logger = logging.getLogger(__name__)


class GloomravenManager:
    """
    Follows the table in the game apps, X-Haven or Secretariat, and passes it on to the lights and the listeners.

    With both apps, the one that sent the newest table state leads: the table plays in the app it last touched.
    """

    IDLE_INTERVAL: float = 1.0  # Seconds between two checks for Ctrl+C while the apps' threads do the work

    def __init__(self, game_apps: list[GameAppClient], smartlight_client: SmartlightClient | None):
        self.game_apps = game_apps
        self.smartlight_controller = SmartlightController(smartlight_client) if smartlight_client else None
        # Read by the web UI from another thread; each is replaced as a whole, never changed in place
        self.table_state: TableState | None = None  # The newest, from whichever app sent it
        self.game_phase: GamePhase | None = None  # Set from the web UI; the apps don't know the phase
        self.game_phase_since: datetime | None = None  # When the game moved to this phase
        self.victory_at: datetime | None = None  # When the table last said a scenario was won
        self._game_phase_listeners: list[GamePhaseListener] = []
        self._scenario_won_listeners: list[ScenarioWonListener] = []
        self._element_listeners: list[ElementListener] = []
        if self.smartlight_controller:
            self.add_game_phase_listener(self.smartlight_controller)
            self.add_scenario_won_listener(self.smartlight_controller)
        for game_app in game_apps:
            game_app.add_table_listener(self.update)

    @property
    def connected(self) -> bool:
        return any(game_app.connected for game_app in self.game_apps)

    def get_scenario(self) -> tuple[str | None, str | None]:
        """Give the scenario on the table and its campaign, as X-Haven names them."""
        table_state = self.table_state
        return (table_state.scenario, table_state.campaign) if table_state else (None, None)

    def run(self) -> None:
        """Follow the game apps until interrupted. The lights are restored however this exits."""
        with self.smartlight_controller or nullcontext():
            for game_app in self.game_apps:
                game_app.start()
            while True:
                time.sleep(self.IDLE_INTERVAL)

    def add_game_phase_listener(self, listener: GamePhaseListener) -> None:
        self._game_phase_listeners.append(listener)

    def add_element_listener(self, listener: ElementListener) -> None:
        self._element_listeners.append(listener)

    def add_scenario_won_listener(self, listener: ScenarioWonListener) -> None:
        self._scenario_won_listeners.append(listener)

    def declare_victory(self) -> None:
        self.victory_at = datetime.now(UTC)
        logger.info("Scenario %s is won", self.table_state.scenario if self.table_state else None)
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

    def update(self, table_state: TableState) -> None:
        """Follow a new table state. Runs on the thread of the app that sent it."""
        self.table_state = table_state
        if self.smartlight_controller:
            self.smartlight_controller.update(
                table_state.scenario,
                table_state.campaign,
                table_state.elements,
                table_state.consumed_elements,
            )
        for listener in self._element_listeners:
            listener.on_elements(table_state.elements)
