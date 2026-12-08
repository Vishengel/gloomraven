from typing import Annotated, Literal

from pydantic import Field

from gloomraven.data_model.base_schema import BaseSchema

# Mirrors X-Haven's GameEvent (lib/Resource/game_event.dart): what happened in the update that came with a state


class NoEvent(BaseSchema):
    type: Literal["none"]


class LootCardDrawnEvent(BaseSchema):
    type: Literal["lootCardDrawn"]


class ModifierCardDrawnEvent(BaseSchema):
    type: Literal["modifierCardDrawn"]
    deck: str


class HealthChangedEvent(BaseSchema):
    type: Literal["healthChanged"]
    figure_id: str
    owner_id: str
    change: int


class TurnDoneEvent(BaseSchema):
    type: Literal["turnDone"]
    id: str


GameEvent = Annotated[
    NoEvent | LootCardDrawnEvent | ModifierCardDrawnEvent | HealthChangedEvent | TurnDoneEvent,
    Field(discriminator="type"),
]
