from typing import Literal

from pydantic import BaseModel, Field, model_validator

from schemas.decision import Axis
from schemas.identity import Category
from schemas.memory import Kind, MemoryInput

Scope = Literal["temporary", "possible_change", "unspecified"]


class Candidate(BaseModel):
    quote: str
    content: str
    kind: Kind
    topic: str = ""
    category: Category | None = None
    scope: Scope


class Approval(MemoryInput):
    archive_versions: dict[str, str] = Field(default_factory=dict, max_length=10)
    identity_category: Category | None = None
    identity_version: str | None = None
    pattern_axis: Axis | None = None
    pattern_previous_note: str | None = None

    @model_validator(mode="after")
    def protect_temporary_updates(self):
        if self.kind == "temporary" and (
            self.archive_versions or self.identity_category or self.pattern_axis
        ):
            raise ValueError("A temporary memory cannot replace standing preferences or patterns.")
        return self