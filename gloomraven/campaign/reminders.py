"""
Reminders of what to check in town, from what changed in the campaign in Secretariat.

They only point to rules in the rulebook, never to what a sealed box or envelope holds.
"""

import logging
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

    @classmethod
    def from_game(cls, game: GhsGame) -> "CampaignMarks":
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
        )


def reminder_texts(old: CampaignMarks, new: CampaignMarks) -> list[str]:
    texts = []
    if new.prosperity_level > old.prosperity_level:
        texts.append(
            f"Prosperity {new.prosperity_level}: read the Town Records and see what is new in the shop. "
            f"New characters can start at level {new.prosperity_level}."
        )
    if old.donations < ENVELOPE_B_DONATIONS <= new.donations:
        texts.append("100 gold donated to the sanctuary: open envelope B, and tick it in Secretariat.")
    if new.shop_modifier != old.shop_modifier:
        change = f"{new.shop_modifier:+d} gold per item" if new.shop_modifier else "back to their printed price"
        texts.append(f"Reputation {new.reputation}: shop prices are now {change}.")
    texts += [
        f"New party achievement: {achievement}. Check what it unlocks."
        for achievement in new.achievements
        if achievement not in old.achievements
    ]
    texts += [
        f"New global achievement: {achievement}. Check what it unlocks."
        for achievement in new.global_achievements
        if achievement not in old.global_achievements
    ]
    for key, character in new.characters.items():
        before = old.characters.get(key)
        if before is None:
            continue  # A new character: nothing it did yet
        if character.retired and not before.retired:
            texts.append(
                f"{character.name} retires: open what the personal quest unlocks, add a prosperity checkmark "
                "and pick a new personal quest for the next character."
            )
            continue
        if character.level_for_experience > before.level_for_experience and character.level_for_experience > (
            character.level
        ):
            texts.append(f"{character.name} has the experience for level {character.level_for_experience}.")
        if character.perks_from_battle_goals > before.perks_from_battle_goals:
            texts.append(f"{character.name} has 3 more battle goal checkmarks: pick a perk.")
    return texts


class ReminderState(BaseModel):
    marks: CampaignMarks | None = None  # From the last game; None before the first
    reminders: list[Reminder] = Field(default_factory=list)
    next_id: int = 1


class UnknownReminderError(KeyError):
    """No reminder has this id."""


class ReminderBook:
    """Turns each change in the campaign into reminders, and keeps them on disk until they are ticked off."""

    def __init__(self, path: Path = CONFIG.campaign_reminders_path):
        self.path = path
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
        new_marks = CampaignMarks.from_game(game)
        with self._lock:
            old_marks = self._state.marks
            if new_marks == old_marks:
                return
            # The first game only sets what later games are compared with
            texts = reminder_texts(old_marks, new_marks) if old_marks else []
            now = datetime.now(UTC)
            for text in texts:
                self._state.reminders.append(Reminder(id=self._state.next_id, text=text, created_at=now))
                self._state.next_id += 1
            self._state.marks = new_marks
            self._forget_old_done()
            self._save()
        for text in texts:
            logger.info("Campaign reminder: %s", text)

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
