import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from database import USER_ID
from schemas.identity import Category, IdentityAttribute, OnboardingPrompt

QUESTIONS = {
    Category.BACKGROUND: "What part of your background would help me understand you?",
    Category.INTERESTS: "What do you enjoy learning about or spending time on?",
    Category.VALUES: "Which values guide the way you live or work?",
    Category.SHORT_TERM_GOALS: "What are you working toward over the next few months?",
    Category.DECISION_PREFERENCES: "How do you usually make a difficult decision?",
    Category.EDUCATION: "Which studies or training shaped your skills?",
    Category.CAREER: "What work have you done, and what kind of work interests you?",
    Category.LIFE_EXPERIENCES: "What experience has changed how you see things?",
    Category.PERSONALITY_TRAITS: "How would you describe your personality?",
    Category.STRENGTHS: "What do people often rely on you to do well?",
    Category.WEAKNESSES: "What would you like to improve about yourself?",
    Category.BELIEFS: "Which beliefs shape how you interpret the world?",
    Category.LIKES: "What do you especially like in your day-to-day life?",
    Category.DISLIKES: "What tends to frustrate you or put you off?",
    Category.LONG_TERM_GOALS: "What would you like your life to look like in a few years?",
    Category.PERSONAL_PRIORITIES: "What gets first priority when demands compete?",
    Category.NON_NEGOTIABLE_PRINCIPLES: "What principle would you refuse to compromise?",
    Category.RISK_TOLERANCE: "When are you comfortable taking a risk, and when do you avoid it?",
}


def initialize_identity(path: Path) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS identity_attributes (
                user_id TEXT NOT NULL REFERENCES users(id),
                category TEXT NOT NULL,
                value TEXT NOT NULL,
                source TEXT NOT NULL,
                confidence REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
                confirmation_status TEXT NOT NULL
                    CHECK (confirmation_status IN ('confirmed', 'unconfirmed')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, category)
            )
        """)


def list_attributes(path: Path) -> list[IdentityAttribute]:
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""
            SELECT category, value, source, confidence, confirmation_status,
                   created_at, updated_at
            FROM identity_attributes
            WHERE user_id = ?
            ORDER BY category
        """, (USER_ID,)).fetchall()

    return [IdentityAttribute.model_validate(dict(row)) for row in rows]


def next_prompt(path: Path, skipped: list[Category]) -> OnboardingPrompt | None:
    unavailable = {attribute.category for attribute in list_attributes(path)} | set(skipped)

    for category, question in QUESTIONS.items():
        if category not in unavailable:
            return OnboardingPrompt(category=category, question=question)
    return None


def write_attribute(
    db: sqlite3.Connection,
    category: Category,
    value: str,
    source: Literal["user_onboarding", "user_manual", "user_learning"],
) -> IdentityAttribute | None:
    now = datetime.now(UTC).isoformat()
    conflict_clause = (
        "DO NOTHING"
        if source == "user_onboarding"
        else """DO UPDATE SET value = excluded.value, source = excluded.source,
                   confidence = excluded.confidence,
                   confirmation_status = excluded.confirmation_status,
                   updated_at = excluded.updated_at"""
    )

    db.row_factory = sqlite3.Row
    row = db.execute(f"""
        INSERT INTO identity_attributes (
            user_id, category, value, source, confidence, confirmation_status,
            created_at, updated_at
        )
        VALUES (?, ?, ?, ?, 1.0, 'confirmed', ?, ?)
        ON CONFLICT (user_id, category) {conflict_clause}
        RETURNING category, value, source, confidence, confirmation_status,
                  created_at, updated_at
    """, (USER_ID, category.value, value, source, now, now)).fetchone()

    return IdentityAttribute.model_validate(dict(row)) if row is not None else None


def save_answer(
    path: Path,
    category: Category,
    value: str,
    source: Literal["user_onboarding", "user_manual"],
) -> IdentityAttribute | None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        return write_attribute(db, category, value, source)