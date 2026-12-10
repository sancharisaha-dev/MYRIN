import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from database import USER_ID
from schemas.memory import MemoryInput
from services.retrieval import MemoryIndex

from collections import defaultdict

PATTERNS = (
    ("preference", r"I (?:prefer|like|dislike|avoid|love|hate|(?:do not|don't) like)\b"),
    ("decision", r"I (?:decided|chose|picked)\b"),
    ("event", r"I (?:graduated|moved|got promoted|got married)\b"),
    ("experience", r"I (?:learned|worked|built|studied)\b"),
    ("temporary", r"(?:I am|I['’]m) (?:currently|temporarily)\b"),
    ("semantic", r"I am\b|I['’]m\b"),
    ("episodic", r"(?:When|Whenever) I\b"),
)

DDL = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_turns (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    turn_id TEXT REFERENCES conversation_turns(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    normalized TEXT NOT NULL,
    kind TEXT NOT NULL,
    topic TEXT NOT NULL,
    importance INTEGER NOT NULL,
    valid_from TEXT,
    valid_until TEXT,
    source TEXT NOT NULL,
    confidence REAL NOT NULL,
    status TEXT NOT NULL,
    is_explicit INTEGER NOT NULL DEFAULT 1 CHECK (is_explicit IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, normalized)
);
CREATE TABLE IF NOT EXISTS memory_revisions (
    revision_id INTEGER PRIMARY KEY,
    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    snapshot TEXT NOT NULL
);
"""

MEMORY_SELECT = """
SELECT m.id, m.turn_id, t.conversation_id, m.content, m.kind, m.topic,
       m.importance, m.valid_from, m.valid_until, m.source, m.confidence,
       m.status, m.created_at, m.updated_at, m.is_explicit
FROM memories m LEFT JOIN conversation_turns t ON t.id = m.turn_id
WHERE m.user_id = ?
"""


def now() -> str:
    return datetime.now(UTC).isoformat()


def normalize(value: str) -> str:
    return " ".join(value.casefold().split()).rstrip(".!?")


def extract(content: str):
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", content):
        sentence = sentence.strip()
        if not sentence or sentence.endswith("?"):
            continue

        for kind, pattern in PATTERNS:
            match = re.match(pattern, sentence, re.IGNORECASE)
            if match is None:
                continue

            detail = normalize(sentence[match.end():].strip())
            if detail:
                yield MemoryInput(
                    content=sentence,
                    kind=kind,
                    topic=detail[:100] if kind == "preference" else "",
                )
            break


class MemoryEngine:
    def __init__(self, path: Path, index: MemoryIndex):
        self.path = path
        self.index = index

    @contextmanager
    def db(self, write: bool = False):
        conn = sqlite3.connect(self.path, timeout=30)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            with conn:
                if write:
                    conn.execute("BEGIN IMMEDIATE")
                yield conn
        finally:
            conn.close()

    def initialize(self) -> None:
        with self.db() as conn:
            conn.executescript(DDL)

    def conversations(self) -> list[dict]:
        with self.db() as conn:
            rows = conn.execute(
                "SELECT id, title, created_at FROM conversations WHERE user_id = ? "
                "ORDER BY created_at DESC", (USER_ID,)
            )
            return [dict(row) for row in rows]

    def create_conversation(self, title: str) -> dict:
        item = {"id": uuid4().hex, "title": title, "created_at": now()}
        with self.db(write=True) as conn:
            conn.execute(
                "INSERT INTO conversations (id, user_id, title, created_at) VALUES (?, ?, ?, ?)",
                (item["id"], USER_ID, title, item["created_at"]),
            )
        return item

    def require_conversation(self, conn, key):
        row = conn.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND user_id = ?", (key, USER_ID)
        ).fetchone()
        if row is None:
            raise KeyError(key)

    def turns(self, key: str) -> list[dict]:
        with self.db() as conn:
            self.require_conversation(conn, key)
            rows = conn.execute(
                "SELECT id, content, created_at FROM conversation_turns "
                "WHERE conversation_id = ? ORDER BY created_at, id", (key,)
            )
            return [dict(row) for row in rows]

    def add_turn(self, key: str, content: str) -> dict:
        turn_id = uuid4().hex
        with self.db(write=True) as conn:
            self.require_conversation(conn, key)
            conn.execute(
                "INSERT INTO conversation_turns VALUES (?, ?, ?, ?)",
                (turn_id, key, content, now()),
            )
            count = sum(
                self.insert(conn, item, turn_id) is not None for item in extract(content)
            )
        return {"id": turn_id, "candidates_created": count}

    def delete_conversation(self, key: str) -> None:
        with self.db(write=True) as conn:
            self.require_conversation(conn, key)
            ids = [
                row["id"] for row in conn.execute(
                    MEMORY_SELECT + " AND t.conversation_id = ?", (USER_ID, key)
                )
            ]
            self.index.invalidate(ids)
            conn.execute("DELETE FROM conversations WHERE id = ?", (key,))

    def insert(self, conn, item: MemoryInput, turn_id: str | None = None) -> str | None:
        key, created = uuid4().hex, now()
        data = item.model_dump(mode="json")
        result = conn.execute("""
            INSERT INTO memories (
                id, user_id, turn_id, content, normalized, kind, topic, importance,
                valid_from, valid_until, source, confidence, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, normalized) DO NOTHING
        """, (
            key, USER_ID, turn_id, item.content, normalize(item.content), item.kind,
            item.topic, item.importance, data["valid_from"], data["valid_until"],
            "conversation" if turn_id else "manual", 0.6 if turn_id else 1.0,
            "pending" if turn_id else "confirmed", created, created,
        ))
        return key if result.rowcount else None

    def add_memory(self, item: MemoryInput) -> str | None:
        with self.db(write=True) as conn:
            return self.insert(conn, item)

    def get(self, conn, key: str) -> dict:
        row = conn.execute(MEMORY_SELECT + " AND m.id = ?", (USER_ID, key)).fetchone()
        if row is None:
            raise KeyError(key)

        item = dict(row)
        item["is_explicit"] = bool(item["is_explicit"])
        return item

    def list_memories(
        self, status=None, kind=None, keyword="", query="", *, include_conflicts=True
    ) -> list[dict]:
        keyword = keyword.casefold()

        with self.db(write=bool(query)) as conn:
            records = [dict(row) for row in conn.execute(
                MEMORY_SELECT + " ORDER BY m.created_at DESC, m.id", (USER_ID,)
            )]
            rows = [
                row for row in records
                if (not status or status == row["status"])
                and (not kind or kind == row["kind"])
                and keyword in (row["content"] + " " + row["topic"]).casefold()
            ]

            if query:
                today = datetime.now(UTC).date().isoformat()
                eligible = {
                    row["id"]: row for row in rows
                    if row["status"] == "confirmed"
                    and (not row["valid_from"] or row["valid_from"] <= today)
                    and (not row["valid_until"] or row["valid_until"] >= today)
                }
                ids = self.index.rank(
                    query, {key: row["content"] for key, row in eligible.items()}
                )
                rows = [eligible[key] for key in ids]

        topic_index = defaultdict(list)
        if include_conflicts:
            for record in records:
                topic = normalize(record["topic"])
                if topic and record["status"] != "archived":
                    topic_index[record["kind"], topic].append(record["id"])

        for row in rows:
            row["is_explicit"] = bool(row["is_explicit"])
            if include_conflicts:
                peers = topic_index.get((row["kind"], normalize(row["topic"])), ())
                row["possible_conflict_ids"] = [key for key in peers if key != row["id"]]

        return rows

    def revise(self, key: str, item: MemoryInput | None = None, status: str | None = None):
        with self.db(write=True) as conn:
            self.revise_in_transaction(conn, key, item, status)

    def revise_in_transaction(
        self, conn, key: str, item: MemoryInput | None = None, status: str | None = None,
    ):
        previous = self.get(conn, key)
        names = ("content", "kind", "topic", "importance", "valid_from", "valid_until")
        before = {name: previous[name] for name in names}
        fields = item.model_dump(mode="json") if item is not None else before
        new_status = status or previous["status"]

        if fields == before and new_status == previous["status"]:
            return

        conn.execute(
            "INSERT INTO memory_revisions (memory_id, snapshot) VALUES (?, ?)",
            (key, json.dumps(previous, ensure_ascii=False)),
        )
        conn.execute("""
            UPDATE memories SET content=:content, normalized=:normalized, kind=:kind,
                topic=:topic, importance=:importance, valid_from=:valid_from,
                valid_until=:valid_until, status=:status, confidence=:confidence,
                updated_at=:updated_at WHERE id=:id
        """, dict(
            fields,
            normalized=normalize(fields["content"]),
            status=new_status,
            confidence=1.0 if new_status == "confirmed" else previous["confidence"],
            updated_at=now(),
            id=key,
        ))
        self.index.invalidate([key])
    def history(self, key: str) -> list[dict]:
        with self.db() as conn:
            self.get(conn, key)
            rows = conn.execute(
                "SELECT snapshot FROM memory_revisions WHERE memory_id = ? ORDER BY revision_id DESC",
                (key,),
            )
            return [json.loads(row["snapshot"]) for row in rows]

    def delete(self, key: str) -> None:
        with self.db(write=True) as conn:
            self.get(conn, key)
            self.index.invalidate([key])
            conn.execute("DELETE FROM memories WHERE id = ?", (key,))