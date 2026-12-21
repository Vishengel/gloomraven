"""
The initiative on the monster ability card drawn this round, from the data of Secretariat's web app.

Secretariat's game holds a monster's ability deck only as indexes into the deck's data, which its web app serves.
"""

import json
import logging
import time
from urllib.error import URLError
from urllib.request import urlopen

from pydantic import BaseModel, Field, ValidationError

from gloomraven.data_model.ghs_game import GhsMonster

logger = logging.getLogger(__name__)


class AbilityCardData(BaseModel):
    initiative: int = 0


class DeckData(BaseModel):
    name: str
    abilities: list[AbilityCardData] = Field(default_factory=list)


class MonsterData(BaseModel):
    name: str
    deck: str | None = None  # The ability deck, when it isn't named after the monster, e.g. for all bandits


class MonsterEditionData(BaseModel):
    edition: str
    monsters: list[MonsterData] = Field(default_factory=list)
    # Character decks are in here too; they don't share a name with a monster's
    decks: list[DeckData] = Field(default_factory=list)


class MonsterDecks:
    def __init__(self, edition_data: MonsterEditionData):
        self._decks = {deck.name: deck for deck in edition_data.decks}
        self._deck_names = {monster.name: monster.deck or monster.name for monster in edition_data.monsters}

    def get_initiative(self, monster: GhsMonster) -> int | None:
        """Give the initiative of the monster's card this round, or None before it is drawn."""
        if not 0 <= monster.ability < len(monster.abilities):
            return None
        deck = self._decks.get(self._deck_names.get(monster.name, monster.name))
        card_index = monster.abilities[monster.ability]
        if deck is None or not 0 <= card_index < len(deck.abilities):
            return None
        return deck.abilities[card_index].initiative


class MonsterDeckLoader:
    """Fetches an edition's monster decks from the Secretariat server once, and again a while later if that failed."""

    TIMEOUT: float = 10.0  # Seconds
    RETRY_INTERVAL: float = 60.0  # Seconds; asked on every game update, so a failure isn't retried each time

    def __init__(self, server_ip: str, server_port: int):
        self.base_url = f"http://{server_ip}:{server_port}/assets/data/"
        self._decks: dict[str, MonsterDecks] = {}
        self._failed_at: dict[str, float] = {}

    def get_initiative(self, monster: GhsMonster) -> int | None:
        if monster.ability < 0:
            return None  # Spares a fetch while no card is drawn
        decks = self._get(monster.edition)
        return decks.get_initiative(monster) if decks else None

    def _get(self, edition: str) -> MonsterDecks | None:
        if edition in self._decks:
            return self._decks[edition]
        if time.monotonic() - self._failed_at.get(edition, -self.RETRY_INTERVAL) < self.RETRY_INTERVAL:
            return None
        url = f"{self.base_url}{edition}.json"
        try:
            with urlopen(url, timeout=self.TIMEOUT) as response:
                edition_data = MonsterEditionData.model_validate(json.load(response))
        except (URLError, OSError, json.JSONDecodeError, ValidationError) as exc:
            logger.warning("No monster decks from Secretariat at %s: %r", url, exc)
            self._failed_at[edition] = time.monotonic()
            return None
        self._decks[edition] = MonsterDecks(edition_data)
        logger.info("Read %s monster decks from %s", len(edition_data.decks), url)
        return self._decks[edition]
