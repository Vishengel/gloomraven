import logging
from datetime import UTC, datetime

from pydantic import BaseModel

from gloomraven.campaign.campaign_rules import (
    checkmarks_for_next_level,
    prosperity_checkmarks,
    prosperity_level,
    shop_price_modifier,
)
from gloomraven.campaign.reminders import Reminder
from gloomraven.data_model.ghs_game import GhsCharacter, GhsCharacterProgress, GhsGame, GhsScenario
from gloomraven.gloomhaven_app_clients.ghs_client.table_state import get_scenario_name

logger = logging.getLogger(__name__)


class CampaignCharacter(BaseModel):
    name: str  # The name the players gave it, else its class
    class_name: str  # Secretariat's class id, e.g. "brute"
    level: int
    experience: int
    gold: int
    battle_goal_checks: int
    retired: bool
    absent: bool


class CampaignParty(BaseModel):
    name: str
    prosperity_ticks: int  # Checkmarks, with those from sanctuary donations
    prosperity_level: int
    next_level_at: int | None  # Checkmarks the next prosperity level needs; None at the highest
    reputation: int
    shop_modifier: int  # Gold added to each item's price, e.g. -1
    donations_gold: int
    envelope_b: bool
    achievements: list[str]
    global_achievements: list[str]
    characters: list[CampaignCharacter]


class ScenarioGains(BaseModel):
    name: str
    gold_gained: int
    experience_gained: int  # With the bonus Secretariat adds at the end
    scenario_experience: int  # Of experience_gained, what the character earned while playing the scenario
    battle_goal_checks_gained: int
    loot: list[str]  # E.g. ["4 coins", "treasure 7"]


class LastScenario(BaseModel):
    scenario: str  # The scenario number
    name: str  # As X-Haven names it, e.g. "#1 Black Barrow"
    finished_at: datetime
    characters: list[ScenarioGains]


class CampaignStatus(BaseModel):
    address: str | None  # Of the Secretariat server; None when Gloomraven doesn't follow one
    connected: bool
    error: str | None
    edition: str | None
    party: CampaignParty | None  # None until Secretariat sent a game
    last_scenario: LastScenario | None  # Since Gloomraven started
    reminders: list[Reminder]  # What to check in town, until ticked off


def _character_key(character: GhsCharacter) -> tuple[str, str]:
    return character.edition, character.name


def _display_name(character: GhsCharacter) -> str:
    return character.title or character.name.replace("-", " ").title()


def _campaign_character(character: GhsCharacter) -> CampaignCharacter:
    progress = character.progress or GhsCharacterProgress()
    return CampaignCharacter(
        name=_display_name(character),
        class_name=character.name,
        level=character.level,
        experience=progress.experience,
        gold=progress.gold,
        battle_goal_checks=progress.battle_goals,
        retired=progress.retired,
        absent=character.absent,
    )


class CampaignTracker:
    """Keeps the newest campaign state from Secretariat, and what each character gained in the last scenario."""

    def __init__(self) -> None:
        # Replaced as a whole, never changed in place, as the web UI reads them from another thread
        self.game: GhsGame | None = None
        self.last_scenario: LastScenario | None = None
        self._scenario: GhsScenario | None = None
        # During a scenario: the progress at its start, and the characters as last seen in it (for their loot)
        self._progress_at_start: dict[tuple[str, str], GhsCharacterProgress] = {}
        self._characters_in_scenario: list[GhsCharacter] = []

    def on_game(self, game: GhsGame) -> None:
        if game.scenario is not None:
            if game.scenario != self._scenario:
                self._scenario = game.scenario
                self._progress_at_start = {
                    _character_key(character): character.progress or GhsCharacterProgress()
                    for character in game.characters
                }
            self._characters_in_scenario = game.characters
        elif self._scenario is not None:
            self.last_scenario = self._gains(self._scenario, game)
            logger.info("Scenario %s ended: %s", self._scenario.index, self.last_scenario.characters)
            self._scenario = None
            self._progress_at_start = {}
            self._characters_in_scenario = []
        self.game = game

    def _gains(self, scenario: GhsScenario, game: GhsGame) -> LastScenario:
        """Work out what each character took from the scenario: Secretariat adds it to their progress at the end."""
        progress_now = {_character_key(character): character.progress for character in game.characters}
        gains = []
        for character in self._characters_in_scenario:
            key = _character_key(character)
            start = self._progress_at_start.get(key) or GhsCharacterProgress()
            end = progress_now.get(key) or start
            loot = [f"{character.loot} coins"] if character.loot else []
            loot += [f"treasure {treasure}" for treasure in character.treasures]
            gains.append(
                ScenarioGains(
                    name=_display_name(character),
                    gold_gained=end.gold - start.gold,
                    experience_gained=end.experience - start.experience,
                    scenario_experience=character.experience,
                    battle_goal_checks_gained=end.battle_goals - start.battle_goals,
                    loot=loot,
                )
            )
        return LastScenario(
            scenario=scenario.index,
            name=get_scenario_name(scenario),
            finished_at=datetime.now(UTC),
            characters=gains,
        )

    def get_party(self) -> CampaignParty | None:
        game = self.game
        if game is None:
            return None
        party = game.party
        checkmarks = prosperity_checkmarks(party, party.edition or game.edition)
        return CampaignParty(
            name=party.name,
            prosperity_ticks=checkmarks,
            prosperity_level=prosperity_level(checkmarks),
            next_level_at=checkmarks_for_next_level(checkmarks),
            reputation=party.reputation,
            shop_modifier=shop_price_modifier(party.reputation),
            donations_gold=party.donations * 10,
            envelope_b=party.envelope_b,
            achievements=party.achievements_list,
            global_achievements=party.global_achievements_list,
            characters=[_campaign_character(character) for character in game.characters],
        )
