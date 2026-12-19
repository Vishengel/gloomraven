from collections.abc import Callable
from typing import Protocol

from gloomraven.table_state import TableState

TableListener = Callable[[TableState], None]


class GameAppClient(Protocol):
    """
    Follows a game in an app the players use at the table, like X-Haven or Secretariat, on a thread of its own.

    Its attributes are read by the web UI from another thread, so each is replaced as a whole.
    """

    name: str  # The app, as the web UI names it, e.g. "Secretariat"
    connected: bool
    error: str | None  # Why the app, or its newest game, couldn't be read

    @property
    def address(self) -> str: ...

    def add_table_listener(self, listener: TableListener) -> None:
        """Hear about each new table state. It is called on the client's thread, so return quickly."""

    def start(self) -> None:
        """Follow the game on a thread of its own until the program stops, reconnecting when needed."""
