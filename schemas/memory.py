from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Kind = Literal[
    "conversation", "episodic", "semantic", "preference",
    "decision", "experience", "event", "temporary",
]
Status = Literal["pending", "confirmed", "archived"]
KINDS = (
    "conversation", "episodic", "semantic", "preference",
    "decision", "experience", "event", "temporary",
)


class ConversationInput(BaseModel):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


class TurnInput(BaseModel):
    content: Text


class MemoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Text
    kind: Kind = "semantic"
    topic: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    importance: int = Field(default=3, ge=1, le=5)
    valid_from: date | None = None
    valid_until: date | None = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.valid_from and self.valid_until and self.valid_from > self.valid_until:
            raise ValueError("Valid from must come before or on valid until.")
        return self