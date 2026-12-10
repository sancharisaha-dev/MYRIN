from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Context(StrEnum):
    FRIENDS = "friends"
    FAMILY = "family"
    PROFESSIONAL = "professional"
    ACADEMIC = "academic"
    FORMAL = "formal"
    CASUAL = "casual"


class DraftFormat(StrEnum):
    AUTO = "auto"
    CASUAL_TEXT = "casual_text"
    EMAIL = "email"
    WHATSAPP = "whatsapp"


FORMAT_AUDIENCES = frozenset({Context.ACADEMIC, Context.PROFESSIONAL, Context.FORMAL})

FORMAT_LABELS = {
    DraftFormat.AUTO: "Auto (follow the request)",
    DraftFormat.CASUAL_TEXT: "Casual text",
    DraftFormat.EMAIL: "Email",
    DraftFormat.WHATSAPP: "WhatsApp",
}


class SampleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]


class StyleNotes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


class Exchange(BaseModel):
    request: Text
    reply: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]


class DraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    context: Context
    message: Text
    draft_format: DraftFormat = DraftFormat.AUTO
    history: list[Exchange] = Field(default_factory=list, max_length=4)
    include_examples: bool = False
    send_to_provider: bool = False


class DraftResult(BaseModel):
    reply: str
    sample_count: int
    used_examples: bool
    has_notes: bool
    retried_without_examples: bool = False