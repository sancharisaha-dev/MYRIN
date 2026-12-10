from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field


class Category(StrEnum):
    BACKGROUND = "background"
    EDUCATION = "education"
    CAREER = "career"
    LIFE_EXPERIENCES = "life_experiences"
    PERSONALITY_TRAITS = "personality_traits"
    STRENGTHS = "strengths"
    WEAKNESSES = "weaknesses"
    VALUES = "values"
    BELIEFS = "beliefs"
    INTERESTS = "interests"
    LIKES = "likes"
    DISLIKES = "dislikes"
    SHORT_TERM_GOALS = "short_term_goals"
    LONG_TERM_GOALS = "long_term_goals"
    PERSONAL_PRIORITIES = "personal_priorities"
    NON_NEGOTIABLE_PRINCIPLES = "non_negotiable_principles"
    RISK_TOLERANCE = "risk_tolerance"
    DECISION_PREFERENCES = "decision_preferences"


class IdentityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]


class IdentityAttribute(IdentityInput):
    category: Category
    source: Literal["user_onboarding", "user_manual", "user_learning", "ai_inference"]
    confidence: float = Field(ge=0, le=1)
    confirmation_status: Literal["confirmed", "unconfirmed"]
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def is_explicit(self) -> bool:
        return self.source != "ai_inference"


class OnboardingPrompt(BaseModel):
    category: Category
    question: str