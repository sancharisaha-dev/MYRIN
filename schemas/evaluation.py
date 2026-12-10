from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from schemas.mirror import MirrorResult, Mode
from schemas.personality import Context

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Agreement = Literal["match", "partial", "miss"]
Relevance = Literal["relevant", "partly_relevant", "irrelevant", "not_applicable"]


class Scenario(BaseModel):
    id: str
    group: str
    mode: Mode
    question: str
    audience: Context | None = None


class TrialInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    answer: Text


class PredictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    send_to_provider: bool = False


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agreement: Agreement
    memory_relevance: Relevance
    unsupported_claim: bool
    needs_correction: bool
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


class Trial(BaseModel):
    id: str
    scenario: Scenario
    answer: str
    created_at: datetime
    prediction: MirrorResult | None = None
    model: str | None = None
    latency_ms: int | None = None
    review: Review | None = None