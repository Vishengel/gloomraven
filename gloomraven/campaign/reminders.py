"""
Reminders of what to check in town, from what changed in the campaign in Secretariat.

They only point to rules in the rulebook, never to what a sealed box or envelope holds.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from pydantic import BaseModel, Field, ValidationError

from gloomraven.campaign.campaign_rules import (
    level_for_experience,
    prosperity_checkmarks,
    prosperity_level,
    shop_price_modifier,
)
from gloomraven.campaign.scenario_book import ScenarioBook
from gloomraven.config import PROJECT_ROOT_PATH, BaseConfig
from gloomraven.data_model.ghs_game import GhsCharacterProgress, GhsGame
from gloomraven.util import write_text_atomically

logger = logging.getLogger(__name__)

ENVELOPE_B_DONATIONS = 10  # 100 gold, in donations of 10 gold
BATTLE_GOAL_CHECKS_PER_PERK = 3
MAX_DONE_REMINDERS = 50  # Kept for a while, then forgotten


class Config(BaseConfig):
    campaign_reminders_path: Path = PROJECT_ROOT_PATH / "resources" / "campaign_reminders.json"


CONFIG = Config()


class Reminder(BaseModel):
    id: int
    text: str
    created_at: datetime
    done: bool = False
    # Reminders with the same key are one line while open: a newer change updates it instead of adding a line
    key: str = ""
    perks: int = 0  # For a perk reminder: the perks earned since it opened
    achievements: list[str] = Field(default_factory=list)  # For the achievement reminder
    opened_scenarios: list[str] = Field(default_factory=list)  # On the map, and playable since the reminder opened
    closed_scenarios: list[str] = Field(default_factory=list)


class Draft(BaseModel):
    """A change worth a reminder; merged into an open reminder with the same key."""

    key: str
    text: str = ""  # Replaces the open reminder's text, for kinds where only the newest state matters
    perks: int = 0
    achievements: list[str] = Field(default_factory=list)
    opened_scenarios: list[str] = Field(default_factory=list)
    closed_scenarios: list[str] = Field(default_factory=list)


class CharacterMarks(BaseModel):
    name: str
    level: int
    level_for_experience: int
    perks_from_battle_goals: int
    retired: bool


class CampaignMarks(BaseModel):
    """What the reminders look at in the campaign, to tell what changed since the last game."""

    prosperity_level: int
    donations: int
    shop_modifier: int
    reputation: int
    achievements: list[str]
    global_achievements: list[str]
    characters: dict[str, CharacterMarks]  # By edition and class, e.g. "gh/brute"
    # By number; None without Secretariat's scenario data
    scenarios_on_map: list[str] | None = None
    playable_scenarios: list[str] | None = None

    @classmethod
    def from_game(cls, game: GhsGame, scenario_book: ScenarioBook | None = None) -> "CampaignMarks":
        party = game.party
        characters = {}
        for character in game.characters:
            progress = character.progress or GhsCharacterProgress()
            characters[f"{character.edition}/{character.name}"] = CharacterMarks(
                name=character.title or character.name.replace("-", " ").title(),
                level=character.level,
                level_for_experience=level_for_experience(progress.experience),
                perks_from_battle_goals=progress.battle_goals // BATTLE_GOAL_CHECKS_PER_PERK,
                retired=progress.retired,
            )
        return cls(
            prosperity_level=prosperity_level(prosperity_checkmarks(party, party.edition or game.edition)),
            donations=party.donations,
            shop_modifier=shop_price_modifier(party.reputation),
            reputation=party.reputation,
            achievements=party.achievements_list,
            global_achievements=party.global_achievements_list,
            characters=characters,
            scenarios_on_map=sorted(scenario_book.on_map(party), key=_scenario_order) if scenario_book else None,
            playable_scenarios=sorted(scenario_book.playable(party), key=_scenario_order) if scenario_book else None,
        )


def _scenario_order(index: str) -> tuple[int, str]:
    return (int(index), "") if index.isdigit() else (10_000, index)


def _achievement_name(achievement: str) -> str:
    """Secretariat keeps achievements by id, e.g. "the-power-of-enhancement"."""
    words = achievement.replace("-", " ").strip()
    return words[:1].upper() + words[1:]


def _scenario_list(indexes: list[str]) -> str:
    numbers = sorted(indexes, key=_scenario_order)
    if len(numbers) == 1:
        return f"scenario {numbers[0]}"
    return f"scenarios {', '.join(numbers[:-1])} and {numbers[-1]}"


def achievement_text(reminder: Reminder | Draft, scenarios_known: bool) -> str:
    names = reminder.achievements
    text = f"New achievement{'s' if len(names) > 1 else ''}: {', '.join(names)}."
    if not scenarios_known:
        # Without the scenario data: where to look, not what changes
        return (
            f"{text} In the scenario book, check the requirements of the scenarios on your map: one may open or close."
        )
    changes = []
    if reminder.opened_scenarios:
        changes.append(f"{_scenario_list(reminder.opened_scenarios)} on your map can now be played")
    if reminder.closed_scenarios:
        changes.append(f"{_scenario_list(reminder.closed_scenarios)} on your map can't be played any more")
    if not changes:
        return f"{text} No scenario on your map opens or closes."
    return f"{text} {'; '.join(changes)}.".replace(". scenario", ". Scenario")


def perk_text(name: str, perks: int) -> str:
    return f"{name} has {perks * BATTLE_GOAL_CHECKS_PER_PERK} more battle goal checkmarks: pick {perks} perk" + (
        "s." if perks > 1 else "."
    )


def reminder_drafts(old: CampaignMarks, new: CampaignMarks) -> list[Draft]:
    drafts = []
    if new.prosperity_level > old.prosperity_level:
        drafts.append(
            Draft(
                key="prosperity",
                text=f"Prosperity {new.prosperity_level}: read the Town Records and see what is new in the shop. "
                f"New characters can start at level {new.prosperity_level}.",
            )
        )
    if old.donations < ENVELOPE_B_DONATIONS <= new.donations:
        drafts.append(
            Draft(
                key="envelope-b", text="100 gold donated to the sanctuary: open envelope B, and tick it in Secretariat."
            )
        )
    if new.shop_modifier != old.shop_modifier:
        change = f"{new.shop_modifier:+d} gold per item" if new.shop_modifier else "back to their printed price"
        drafts.append(Draft(key="shop", text=f"Reputation {new.reputation}: shop prices are now {change}."))
    new_achievements = [
        f"{_achievement_name(achievement)} (party)"
        for achievement in new.achievements
        if achievement not in old.achievements
    ] + [
        f"{_achievement_name(achievement)} (global)"
        for achievement in new.global_achievements
        if achievement not in old.global_achievements
    ]
    if new_achievements:
        opened, closed = [], []
        if old.playable_scenarios is not None and new.playable_scenarios is not None and old.scenarios_on_map:
            # Only scenarios that were on the map already: a new one gets its sticker anyway
            was_on_map = set(old.scenarios_on_map)
            opened = sorted((set(new.playable_scenarios) - set(old.playable_scenarios)) & was_on_map)
            closed = sorted((set(old.playable_scenarios) - set(new.playable_scenarios)) & was_on_map)
        drafts.append(
            Draft(key="achievements", achievements=new_achievements, opened_scenarios=opened, closed_scenarios=closed)
        )
    for key, character in new.characters.items():
        before = old.characters.get(key)
        if before is None:
            continue  # A new character: nothing it did yet
        if character.retired and not before.retired:
            drafts.append(
                Draft(
                    key=f"retired:{key}",
                    text=f"{character.name} retires: open what the personal quest unlocks, add a prosperity checkmark "
                    "and pick a new personal quest for the next character.",
                )
            )
            continue
        if character.level_for_experience > before.level_for_experience and character.level_for_experience > (
            character.level
        ):
            drafts.append(
                Draft(
                    key=f"level:{key}",
                    text=f"{character.name} has the experience for level {character.level_for_experience}.",
                )
            )
        perks = character.perks_from_battle_goals - before.perks_from_battle_goals
        if perks > 0:
            drafts.append(Draft(key=f"perk:{key}", text=character.name, perks=perks))
    return drafts


def _merge(reminder: Reminder, draft: Draft, scenarios_known: bool) -> None:
    """Fold a newer change into an open reminder of the same kind."""
    if draft.key == "achievements":
        reminder.achievements += [name for name in draft.achievements if name not in reminder.achievements]
        opened = (set(reminder.opened_scenarios) | set(draft.opened_scenarios)) - set(draft.closed_scenarios)
        closed = (set(reminder.closed_scenarios) | set(draft.closed_scenarios)) - set(draft.opened_scenarios)
        reminder.opened_scenarios = sorted(opened, key=_scenario_order)
        reminder.closed_scenarios = sorted(closed, key=_scenario_order)
        reminder.text = achievement_text(reminder, scenarios_known)
    elif draft.key.startswith("perk:"):
        reminder.perks += draft.perks
        reminder.text = perk_text(draft.text, reminder.perks)
    else:
        reminder.text = draft.text


def _new_reminder(reminder_id: int, draft: Draft, now: datetime, scenarios_known: bool) -> Reminder:
    reminder = Reminder(id=reminder_id, key=draft.key, text="", created_at=now)
    _merge(reminder, draft, scenarios_known)  # Into an empty reminder, so it gets its text
    return reminder


class ReminderState(BaseModel):
    marks: CampaignMarks | None = None  # From the last game; None before the first
    reminders: list[Reminder] = Field(default_factory=list)
    next_id: int = 1


class UnknownReminderError(KeyError):
    """No reminder has this id."""


class ReminderBook:
    """Turns each change in the campaign into reminders, and keeps them on disk until they are ticked off."""

    def __init__(
        self,
        path: Path = CONFIG.campaign_reminders_path,
        get_scenario_book: Callable[[str], ScenarioBook | None] | None = None,
    ):
        self.path = path
        self._get_scenario_book = get_scenario_book  # By edition
        self._lock = Lock()  # Games arrive on the Secretariat thread, ticks from the web UI
        self._state = self._load()

    def _load(self) -> ReminderState:
        if not self.path.exists():
            return ReminderState()
        try:
            return ReminderState.model_validate_json(self.path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            logger.error("Starting the reminders afresh, the ones in %s are invalid: %s", self.path, exc)
            return ReminderState()

    def _save(self) -> None:
        write_text_atomically(self.path, self._state.model_dump_json(indent=2))

    def on_game(self, game: GhsGame) -> None:
        edition = game.party.edition or game.edition
        scenario_book = self._get_scenario_book(edition) if self._get_scenario_book and edition else None
        new_marks = CampaignMarks.from_game(game, scenario_book)
        with self._lock:
            old_marks = self._state.marks
            if new_marks == old_marks:
                return
            # The first game only sets what later games are compared with
            drafts = reminder_drafts(old_marks, new_marks) if old_marks else []
            now = datetime.now(UTC)
            for draft in drafts:
                scenarios_known = new_marks.playable_scenarios is not None
                open_reminder = next(
                    (reminder for reminder in self._state.reminders if reminder.key == draft.key and not reminder.done),
                    None,
                )
                if open_reminder:
                    _merge(open_reminder, draft, scenarios_known)
                    logger.info("Campaign reminder updated: %s", open_reminder.text)
                    continue
                reminder = _new_reminder(self._state.next_id, draft, now, scenarios_known)
                self._state.reminders.append(reminder)
                self._state.next_id += 1
                logger.info("Campaign reminder: %s", reminder.text)
            self._state.marks = new_marks
            self._forget_old_done()
            self._save()

    def _forget_old_done(self) -> None:
        done = [reminder for reminder in self._state.reminders if reminder.done]
        forget = {reminder.id for reminder in done[:-MAX_DONE_REMINDERS]}
        self._state.reminders = [reminder for reminder in self._state.reminders if reminder.id not in forget]

    def get_open(self) -> list[Reminder]:
        with self._lock:
            return [reminder.model_copy() for reminder in self._state.reminders if not reminder.done]

    def mark_done(self, reminder_id: int) -> None:
        with self._lock:
            for reminder in self._state.reminders:
                if reminder.id == reminder_id:
                    reminder.done = True
                    self._save()
                    return
        raise UnknownReminderError(reminder_id)
