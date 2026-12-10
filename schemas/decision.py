from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
Side = Literal["left", "right", "balanced"]


class Axis(StrEnum):
    RISK = "risk"
    HORIZON = "horizon"
    STABILITY = "stability"
    PRIORITY = "priority"
    REASONING = "reasoning"
    UNCERTAINTY = "uncertainty"


AXES = {
    Axis.RISK: ("Risk tolerance", "Reduced risk", "Accepted risk"),
    Axis.HORIZON: ("Time horizon", "Short-term result", "Long-term benefit"),
    Axis.STABILITY: ("Stability and growth", "Stability", "Growth"),
    Axis.PRIORITY: ("Financial and personal priorities", "Financial benefit", "Personal priority"),
    Axis.REASONING: ("Decision reasoning", "Evidence and analysis", "Intuition"),
    Axis.UNCERTAINTY: ("Approach to uncertainty", "Gathered more information", "Acted with uncertainty"),
}


def text_key(value: str) -> str:
    return " ".join(value.casefold().split())


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    situation: Text
    options: list[Short] = Field(min_length=2, max_length=10)
    selected_option: Short
    reasons: Text
    priorities: list[Short] = Field(default_factory=list, max_length=10)
    tradeoffs: list[Short] = Field(default_factory=list, max_length=10)
    risk_considerations: Note = ""
    emotional_factors: Note = ""
    outcome: Note = ""
    lessons_learned: Note = ""
    signals: dict[Axis, Side] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_choice(self):
        options = {text_key(option): option for option in self.options}
        if len(options) != len(self.options):
            raise ValueError("Available options must be distinct.")

        selected = options.get(text_key(self.selected_option))
        if selected is None:
            raise ValueError("Selected option must appear in available options.")

        self.selected_option = selected
        return self


class DecisionRecord(DecisionInput):
    id: str
    created_at: datetime
    updated_at: datetime


class PatternCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Text


class PatternEvidence(BaseModel):
    decision_id: str
    situation: str
    selected_option: str
    reasons: str
    side: Side


class DecisionPattern(BaseModel):
    axis: Axis
    counts: dict[Side, int]
    status: Literal["insufficient", "mixed", "emerging"]
    tendency: Literal["left", "right"] | None = None
    evidence: list[PatternEvidence]
    correction: str | None = None


class RepeatedTheme(BaseModel):
    text: str
    decision_ids: list[str]


class PatternReport(BaseModel):
    decision_count: int
    patterns: list[DecisionPattern]
    recurring_priorities: list[RepeatedTheme]
    recurring_tradeoffs: list[RepeatedTheme]