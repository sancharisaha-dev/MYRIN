import json
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from database import USER_ID
from schemas.decision import (
    AXES,
    Axis,
    DecisionInput,
    DecisionPattern,
    DecisionRecord,
    PatternEvidence,
    PatternReport,
    RepeatedTheme,
    text_key,
)

DDL = """
CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    fingerprint TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, fingerprint)
);
CREATE TABLE IF NOT EXISTS decision_pattern_corrections (
    user_id TEXT NOT NULL REFERENCES users(id),
    axis TEXT NOT NULL,
    note TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, axis)
);
"""


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


def fingerprint(item: DecisionInput) -> str:
    parts = [text_key(item.situation), sorted(map(text_key, item.options))]
    return sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def repeated_themes(records: list[DecisionRecord], field: str) -> list[RepeatedTheme]:
    labels: dict[str, str] = {}
    ids: dict[str, set[str]] = {}

    for record in records:
        for value in getattr(record, field):
            key = text_key(value)
            labels.setdefault(key, value)
            ids.setdefault(key, set()).add(record.id)

    return [
        RepeatedTheme(text=labels[key], decision_ids=sorted(ids[key]))
        for key in sorted(ids, key=lambda item: (-len(ids[item]), item))
        if len(ids[key]) >= 2
    ]


def summarize(records: list[DecisionRecord], corrections: dict[str, str]) -> PatternReport:
    patterns = []

    for axis in AXES:
        evidence = [
            PatternEvidence(
                decision_id=record.id,
                situation=record.situation,
                selected_option=record.selected_option,
                reasons=record.reasons,
                side=record.signals[axis],
            )
            for record in records
            if axis in record.signals
        ]
        count = Counter(item.side for item in evidence)
        counts = {side: count[side] for side in ("left", "right", "balanced")}
        lead = "left" if count["left"] > count["right"] else "right"

        status, tendency = "insufficient", None
        if len(evidence) >= 3:
            status = "mixed"
            if count[lead] * 3 >= len(evidence) * 2:
                status, tendency = "emerging", lead

        patterns.append(
            DecisionPattern(
                axis=axis,
                counts=counts,
                status=status,
                tendency=tendency,
                evidence=evidence,
                correction=corrections.get(axis),
            )
        )

    return PatternReport(
        decision_count=len(records),
        patterns=patterns,
        recurring_priorities=repeated_themes(records, "priorities"),
        recurring_tradeoffs=repeated_themes(records, "tradeoffs"),
    )

def write_correction(db: sqlite3.Connection, axis: Axis, note: str) -> None:
    db.execute("""
        INSERT INTO decision_pattern_corrections (user_id, axis, note, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id, axis) DO UPDATE SET
            note = excluded.note, updated_at = excluded.updated_at
    """, (USER_ID, axis.value, note, timestamp()))


class DecisionEngine:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def db(self, snapshot: bool = False):
        connection = sqlite3.connect(self.path)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                if snapshot:
                    connection.execute("BEGIN")
                yield connection
        finally:
            connection.close()

    def initialize(self):
        with self.db() as db:
            db.executescript(DDL)

    def records(self, db) -> list[DecisionRecord]:
        rows = db.execute(
            "SELECT id, payload, created_at, updated_at FROM decisions "
            "WHERE user_id = ? ORDER BY created_at DESC, id",
            (USER_ID,),
        )
        return [
            DecisionRecord.model_validate({
                **json.loads(row["payload"]),
                "id": row["id"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            })
            for row in rows
        ]

    def list(self) -> list[DecisionRecord]:
        with self.db() as db:
            return self.records(db)

    def create(self, item: DecisionInput) -> str:
        key, created = uuid4().hex, timestamp()
        with self.db() as db:
            db.execute(
                "INSERT INTO decisions (id, user_id, fingerprint, payload, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (key, USER_ID, fingerprint(item), item.model_dump_json(), created, created),
            )
        return key

    def update(self, key: str, item: DecisionInput) -> bool:
        with self.db() as db:
            result = db.execute(
                "UPDATE decisions SET fingerprint = ?, payload = ?, updated_at = ? "
                "WHERE id = ? AND user_id = ?",
                (fingerprint(item), item.model_dump_json(), timestamp(), key, USER_ID),
            )
            return result.rowcount == 1

    def delete(self, key: str) -> bool:
        with self.db() as db:
            result = db.execute(
                "DELETE FROM decisions WHERE id = ? AND user_id = ?", (key, USER_ID)
            )
            return result.rowcount == 1

    def report(self) -> PatternReport:
        with self.db(snapshot=True) as db:
            records = self.records(db)
            corrections = dict(db.execute(
                "SELECT axis, note FROM decision_pattern_corrections WHERE user_id = ?",
                (USER_ID,),
            ).fetchall())
        return summarize(records, corrections)

    def correct(self, axis: Axis, note: str) -> None:
        with self.db() as db:
            write_correction(db, axis, note)

    def clear_correction(self, axis: Axis) -> None:
        with self.db() as db:
            db.execute(
                "DELETE FROM decision_pattern_corrections WHERE user_id = ? AND axis = ?",
                (USER_ID, axis.value),
            )