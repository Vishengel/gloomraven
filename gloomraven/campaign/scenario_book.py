"""
Which scenarios on the party's map can be played, from the scenario data of Secretariat's web app.

Gloomraven only names scenarios that are on the map already, by number, so nothing new is spoiled.
"""

import json
import logging
from collections import Counter
from urllib.error import URLError
from urllib.request import urlopen

from pydantic import BaseModel, Field, ValidationError

from gloomraven.data_model.ghs_game import GhsParty

logger = logging.getLogger(__name__)


class ScenarioData(BaseModel):
    index: str
    edition: str
    group: str | None = None
    initial: bool = False  # On the map from the start
    unlocks: list[str] = Field(default_factory=list)  # Put on the map when this scenario is completed
    blocks: list[str] = Field(default_factory=list)  # Can't be played once this scenario is completed
    # Any one of these must hold; each holds when the party has every achievement in it, and none of those with a "!".
    # A global achievement can need a count, e.g. "end-of-corruption:3"
    requirements: list[dict[str, list[str]]] = Field(default_factory=list)


class EditionData(BaseModel):
    edition: str
    scenarios: list[ScenarioData]


def _has(achievements: Counter[str], requirement: str) -> bool:
    if requirement.startswith("!"):
        return not _has(achievements, requirement[1:])
    name, _, count = requirement.partition(":")
    return achievements[name] >= (int(count) if count else 1)


class ScenarioBook:
    def __init__(self, edition_data: EditionData):
        self.edition = edition_data.edition
        self.scenarios = [scenario for scenario in edition_data.scenarios if scenario.group is None]

    def on_map(self, party: GhsParty) -> set[str]:
        """Scenarios on the map and not completed, by number. Like Secretariat, from the completed scenarios."""
        completed = {scenario.index for scenario in party.scenarios if scenario.edition == self.edition}
        manual = {scenario.index for scenario in party.manual_scenarios if scenario.edition == self.edition}
        by_index = {scenario.index: scenario for scenario in self.scenarios}
        unlocked = {index for done in completed if done in by_index for index in by_index[done].unlocks}
        unlocked |= {scenario.index for scenario in self.scenarios if scenario.initial}
        return (unlocked | manual) - completed

    def playable(self, party: GhsParty) -> set[str]:
        """Scenarios on the map whose requirements the party meets, and that no completed scenario blocks."""
        completed = {scenario.index for scenario in party.scenarios if scenario.edition == self.edition}
        by_index = {scenario.index: scenario for scenario in self.scenarios}
        blocked = {index for done in completed if done in by_index for index in by_index[done].blocks}
        party_achievements = Counter(party.achievements_list)
        global_achievements = Counter(party.global_achievements_list)
        playable = set()
        for index in self.on_map(party) - blocked:
            scenario = by_index.get(index)
            if scenario is None:
                continue
            if not scenario.requirements or any(
                all(_has(party_achievements, requirement) for requirement in option.get("party", []))
                and all(_has(global_achievements, requirement) for requirement in option.get("global", []))
                for option in scenario.requirements
            ):
                playable.add(index)
        return playable


class ScenarioBookLoader:
    """Fetches the scenario data from the Secretariat server once, and again later if that failed."""

    TIMEOUT: float = 10.0  # Seconds

    def __init__(self, server_ip: str, server_port: int):
        self.base_url = f"http://{server_ip}:{server_port}/assets/data/"
        self._books: dict[str, ScenarioBook] = {}

    def get(self, edition: str) -> ScenarioBook | None:
        if edition not in self._books:
            url = f"{self.base_url}{edition}.json"
            try:
                with urlopen(url, timeout=self.TIMEOUT) as response:
                    edition_data = EditionData.model_validate(json.load(response))
            except (URLError, OSError, json.JSONDecodeError, ValidationError) as exc:
                logger.warning("No scenario data from Secretariat at %s: %r", url, exc)
                return None
            self._books[edition] = ScenarioBook(edition_data)
            logger.info("Read %s scenarios from %s", len(edition_data.scenarios), url)
        return self._books[edition]
