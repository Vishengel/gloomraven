import json
import logging
import time
from collections.abc import Callable
from threading import Thread

from pydantic import ValidationError
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidURI
from websockets.sync.client import ClientConnection, connect

from gloomraven.data_model.ghs_game import GhsGame
from gloomraven.gloomhaven_app_clients.game_app_client import TableListener
from gloomraven.gloomhaven_app_clients.ghs_client.monster_decks import MonsterDeckLoader
from gloomraven.gloomhaven_app_clients.ghs_client.table_state import table_state_from_ghs_game

logger = logging.getLogger(__name__)

# The messages in which the GHS server sends the whole game: on request, and to every client after each change
GAME_MESSAGE_TYPES = {"game", "game-update", "game-undo", "game-redo"}


class GhsClient:
    """
    Follows a game on a Gloomhaven Secretariat server, read only: it asks for the game and never sends one.

    A GameAppClient for the scenario on the table. Its game listeners get the whole game, e.g. for the campaign.

    The server's protocol is not documented; this follows MessageHandler.java of ghs-server.
    """

    MIN_RECONNECT_DELAY: float = 1.0  # Seconds
    MAX_RECONNECT_DELAY: float = 60.0  # Seconds
    CONNECT_TIMEOUT: float = 5.0  # Seconds
    MAX_MESSAGE_BYTES = 16_000_000  # A whole game with a long campaign is far larger than the default 1 MB

    def __init__(
        self,
        server_ip: str,
        server_port: int,
        game_code: str,
        monster_decks: MonsterDeckLoader | None = None,
    ):
        self.name = "Secretariat"
        self.server_ip = server_ip
        self.server_port = server_port
        self.game_code = game_code
        # The web app on the same server has the ability decks, for the monsters' initiative
        self.monster_decks = monster_decks or MonsterDeckLoader(server_ip, server_port)
        # Read by the web UI from another thread; replaced as a whole, never changed in place
        self.connected = False  # Only once the server sent the game: it closes the connection on a wrong code
        self.error: str | None = None  # Why the server, or its newest game, couldn't be read
        self._game_listeners: list[Callable[[GhsGame], None]] = []
        self._table_listeners: list[TableListener] = []

    @property
    def address(self) -> str:
        return f"ws://{self.server_ip}:{self.server_port}/"

    def add_game_listener(self, listener: Callable[[GhsGame], None]) -> None:
        self._game_listeners.append(listener)

    def add_table_listener(self, listener: TableListener) -> None:
        self._table_listeners.append(listener)

    def start(self) -> None:
        Thread(target=self.run, daemon=True, name="ghs-client").start()

    def run(self) -> None:
        """Follow the game until the program stops, reconnecting whenever the server can't be reached."""
        reconnect_delay = self.MIN_RECONNECT_DELAY
        while True:
            try:
                with connect(
                    self.address, open_timeout=self.CONNECT_TIMEOUT, max_size=self.MAX_MESSAGE_BYTES
                ) as connection:
                    self._follow_game(connection)
                    reconnect_delay = self.MIN_RECONNECT_DELAY
            except (OSError, InvalidHandshake, InvalidURI, ConnectionClosed) as exc:
                self.error = f"No connection to Secretariat at {self.address}: {exc!r}"
                logger.warning("%s. Retrying in %s seconds", self.error, reconnect_delay)
            self.connected = False
            time.sleep(reconnect_delay)
            reconnect_delay = min(reconnect_delay * 2, self.MAX_RECONNECT_DELAY)

    def _follow_game(self, connection: ClientConnection) -> None:
        connection.send(json.dumps({"type": "request-game", "code": self.game_code}))
        logger.info("Connected to Secretariat at %s, asked for game code %s", self.address, self.game_code)
        for message in connection:
            self.process_message(message if isinstance(message, str) else message.decode())

    def process_message(self, message: str) -> GhsGame | None:
        """Read the game from a server message and pass it on, if the message holds one."""
        try:
            content = json.loads(message)
        except json.JSONDecodeError:
            logger.warning("Secretariat sent a message that isn't JSON: %.100s", message)
            return None
        message_type = content.get("type")
        if message_type == "error":
            self.error = f"Secretariat: {content.get('message')}"
            logger.warning(self.error)
            return None
        if message_type not in GAME_MESSAGE_TYPES:
            return None  # E.g. "permissions", "ping" or "requestUpdate", which only the GHS app answers
        try:
            game = GhsGame.model_validate(content.get("payload"))
        except ValidationError as exc:
            first_error = exc.errors()[0]
            location = ".".join(str(part) for part in first_error["loc"])
            self.error = f"Secretariat's game doesn't fit, the first value is {location}: {first_error['msg']}"
            logger.warning(self.error)
            return None
        self.connected = True
        self.error = None
        logger.info(
            "Received Secretariat game revision %s: party %r, prosperity %s, reputation %s",
            game.revision,
            game.party.name,
            game.party.prosperity,
            game.party.reputation,
        )
        for listener in self._game_listeners:
            listener(game)
        table_state = table_state_from_ghs_game(game, self.monster_decks.get_initiative)
        for table_listener in self._table_listeners:
            table_listener(table_state)
        return game
