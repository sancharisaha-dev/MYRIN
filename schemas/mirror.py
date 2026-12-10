from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from schemas.personality import Context

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
Situation = Literal["work_or_study", "relationships", "money", "health", "personal", "other"]


class Mode(StrEnum):
    DO = "do"
    THINK = "think"
    SAY = "say"
    CHOOSE = "choose"
    REACT = "react"


MODE_LABELS = {
    Mode.DO: "What would I do?",
    Mode.THINK: "What would I think?",
    Mode.SAY: "What would I say?",
    Mode.CHOOSE: "What would I choose?",
    Mode.REACT: "How would I react?",
}


class MirrorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Mode
    scenario: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2500)
    ]
    send_to_provider: bool = False
    style_context: Context | None = None
    include_style_examples: bool = False


class Evidence(BaseModel):
    id: str
    kind: Literal["identity", "memory", "decision", "pattern"]
    title: str
    excerpt: str
    priorities: list[str] = Field(default_factory=list)


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    situation_type: Situation
    perspective: Line | None
    likely_response: Line | None
    basis: Line | None
    citation_ids: list[str] = Field(max_length=6)
    missing_information: list[Line] = Field(max_length=4)
    follow_up: Line | None
    material_uncertainty: bool

    @field_validator("perspective", "likely_response", "basis", "follow_up", mode="before")
    @classmethod
    def normalize_missing_answer(cls, value):
        if isinstance(value, str) and value.strip().casefold() in {"", "null", "none", "n/a"}:
            return None
        return value


class MirrorResult(BaseModel):
    mode: Mode
    situation_type: Situation | None = None
    status: Literal["prediction", "insufficient_evidence"]
    perspective: str | None = None
    likely_response: str | None = None
    basis: str | None = None
    confidence: Literal["insufficient", "low", "moderate"]
    evidence: list[Evidence] = Field(default_factory=list)
    values_and_priorities: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    follow_up: str | None = None
    retrieval_note: str | None = None