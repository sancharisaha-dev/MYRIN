import json
import re
from uuid import uuid4

from database import USER_ID
from engines.audit import initialize_audit
from engines.decision import write_correction
from engines.identity import write_attribute
from engines.memory import MemoryEngine, extract, normalize, now
from schemas.identity import Category
from schemas.learning import Approval, Candidate
from schemas.memory import MemoryInput

DDL = """
CREATE TABLE IF NOT EXISTS learning_proposals (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    turn_id TEXT NOT NULL REFERENCES conversation_turns(id) ON DELETE CASCADE,
    claim_key TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'dismissed')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, turn_id, claim_key)
);
"""

TOPICS = {
    "Work style": (
        r"collaborat|teamwork|work(?:ing)? (?:alone|independently|with (?:others|a team))"
        r"|group projects?"
    ),
    "Project viability": r"resume|portfolio|project (?:scope|viability)|complet(?:e|ing) a project",
}

RULES = (
    (
        "preference", Category.DECISION_PREFERENCES,
        r"I (?:now |still )?(?:prefer|like|love|avoid|dislike|enjoy|hate)\b",
    ),
    (
        "preference", Category.DECISION_PREFERENCES,
        r"I (?:have )?(?:started|stopped|no longer|began)\b|I['’]ve (?:started|stopped|begun)\b",
    ),
    ("semantic", Category.VALUES, r"I (?:now |still )?value\b"),
    ("semantic", Category.BELIEFS, r"I (?:now |still )?believe\b"),
    ("semantic", Category.SHORT_TERM_GOALS, r"My (?:current |short-term )?goal is\b"),
)

TEMPORARY = re.compile(r"\b(?:for now|this week|today|temporarily|at the moment|currently)\b", re.I)
CHANGE = re.compile(r"\b(?:used to|have started|started|stopped|no longer|now|changed my mind)\b", re.I)
NEGATIVE = re.compile(r"\b(?:dislike|hate|avoid|stopped|no longer|not|don['’]t)\b", re.I)
SOLO = re.compile(r"\b(?:alone|independently|solo|on my own)\b", re.I)
GROUP = re.compile(r"collaborat|teamwork|group projects?|with (?:others|a team)", re.I)
STOP = set("used this that would started working prefer project have longer before".split())


class ReviewConflict(Exception):
    pass


def topic_for(text: str) -> str:
    for topic, pattern in TOPICS.items():
        if re.search(pattern, text, re.I):
            return topic
    return ""


def candidates(text: str):
    topic = topic_for(text)
    conditional = re.search(r"\bif\b", text, re.I) and re.search(
        r"\bI(?:['’]d|\s+(?:would|could|might|may|will))\b", text, re.I
    )
    if topic and conditional:
        scope = "temporary" if TEMPORARY.search(text) else "unspecified"
        yield Candidate(
            quote=text,
            content=text,
            topic=topic,
            scope=scope,
            kind="temporary" if scope == "temporary" else "preference",
            category=Category.DECISION_PREFERENCES,
        )
        return

    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        quote = sentence.strip()
        if not quote or quote.endswith("?"):
            continue

        current = re.search(r"\bbut\s+(?:now\s+)?(I\b.+)", quote, re.I)
        content = current.group(1).strip() if current else quote
        scope = "temporary" if TEMPORARY.search(quote) else (
            "possible_change" if CHANGE.search(quote) else "unspecified"
        )

        match = next(
            ((kind, category) for kind, category, pattern in RULES if re.match(pattern, content, re.I)),
            None,
        )
        if match is not None:
            kind, category = match
            topic = topic_for(content)
        else:
            memory = next(extract(content), None)
            if memory is None:
                continue
            kind, category = memory.kind, None
            topic = topic_for(content) or memory.topic

        yield Candidate(
            quote=quote,
            content=content,
            kind="temporary" if scope == "temporary" else kind,
            topic=topic,
            category=category,
            scope=scope,
        )


def words(text: str) -> set[str]:
    return {word for word in re.findall(r"[^\W\d_]{4,}", text.casefold()) if word not in STOP}


def compare(proposal: Candidate, remembered: dict) -> str | None:
    content = remembered["content"]
    old_topic = topic_for(content) or remembered["topic"]
    same_topic = bool(proposal.topic and normalize(proposal.topic) == normalize(old_topic))
    overlap = len(words(proposal.content) & words(content))

    if normalize(proposal.content) == normalize(content):
        return "duplicate"
    if not same_topic and overlap < 2:
        return None

    opposite = (
        (SOLO.search(proposal.content) and GROUP.search(content))
        or (GROUP.search(proposal.content) and SOLO.search(content))
    )
    polarity_differs = bool(NEGATIVE.search(proposal.content)) != bool(NEGATIVE.search(content))

    if opposite or (same_topic and overlap >= 2 and polarity_differs):
        return "possible_conflict"
    if proposal.scope == "possible_change":
        return "possible_change"
    return "related"


class LearningEngine:
    def __init__(self, memory: MemoryEngine):
        self.memory = memory

    def initialize(self):
        with self.memory.db() as conn:
            conn.executescript(DDL)
            initialize_audit(conn)

    def analyze(self, turn_id: str) -> int:
        with self.memory.db(write=True) as conn:
            turn = conn.execute("""
                SELECT t.content FROM conversation_turns t
                JOIN conversations c ON c.id = t.conversation_id
                WHERE t.id = ? AND c.user_id = ?
            """, (turn_id, USER_ID)).fetchone()
            if turn is None:
                raise KeyError(turn_id)

            added = 0
            for proposal in candidates(turn["content"]):
                created = now()
                row = conn.execute("""
                    INSERT INTO learning_proposals (
                        id, user_id, turn_id, claim_key, payload, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
                    ON CONFLICT(user_id, turn_id, claim_key) DO NOTHING
                """, (
                    uuid4().hex, USER_ID, turn_id, normalize(proposal.content),
                    proposal.model_dump_json(), created, created,
                ))
                added += row.rowcount
            return added

    def list_proposals(self) -> list[dict]:
        with self.memory.db() as conn:
            rows = conn.execute("""
                SELECT p.id, p.turn_id, p.payload, p.status, p.updated_at, c.title AS conversation
                FROM learning_proposals p
                JOIN conversation_turns t ON t.id = p.turn_id
                JOIN conversations c ON c.id = t.conversation_id
                WHERE p.user_id = ? ORDER BY p.created_at DESC, p.id
            """, (USER_ID,))
            return [dict(row) | {"payload": json.loads(row["payload"])} for row in rows]

    def get(self, conn, key: str):
        row = conn.execute(
            "SELECT * FROM learning_proposals WHERE id = ? AND user_id = ?", (key, USER_ID)
        ).fetchone()
        if row is None:
            raise KeyError(key)
        return row

    def context(self, key: str) -> dict:
        with self.memory.db() as conn:
            proposal = Candidate.model_validate_json(self.get(conn, key)["payload"])
            identity = [dict(row) for row in conn.execute(
                "SELECT category, value, updated_at FROM identity_attributes WHERE user_id = ?",
                (USER_ID,),
            )]
            corrections = {
                row["axis"]: row["note"] for row in conn.execute(
                    "SELECT axis, note FROM decision_pattern_corrections WHERE user_id = ?",
                    (USER_ID,),
                )
            }

        related = []
        for item in self.memory.list_memories(status="confirmed"):
            relation = compare(proposal, item)
            if relation:
                related.append(item | {"relation": relation})

        urgency = {"possible_conflict": 0, "possible_change": 1, "duplicate": 2, "related": 3}
        related.sort(key=lambda item: urgency[item["relation"]])
        return {"related_memories": related[:10], "identity": identity, "corrections": corrections}

    def approve(self, key: str, approval: Approval):
        fields = approval.model_dump(exclude={
            "archive_versions", "identity_category", "identity_version",
            "pattern_axis", "pattern_previous_note",
        })
        item = MemoryInput.model_validate(fields)

        with self.memory.db(write=True) as conn:
            proposal = self.get(conn, key)
            if proposal["status"] == "approved":
                return
            if proposal["status"] != "pending":
                raise ReviewConflict("This proposal has already been dismissed.")

            if approval.identity_category:
                current = conn.execute("""
                    SELECT updated_at FROM identity_attributes WHERE user_id = ? AND category = ?
                """, (USER_ID, approval.identity_category.value)).fetchone()
                current_version = current["updated_at"] if current else None
                if current_version != approval.identity_version:
                    raise ReviewConflict("The profile value changed. Refresh the comparison and review it again.")

            if approval.pattern_axis:
                current_note = conn.execute("""
                    SELECT note FROM decision_pattern_corrections WHERE user_id = ? AND axis = ?
                """, (USER_ID, approval.pattern_axis.value)).fetchone()
                if (current_note["note"] if current_note else None) != approval.pattern_previous_note:
                    raise ReviewConflict("The pattern changed. Refresh the comparison and review it again.")

            for memory_id, expected_version in approval.archive_versions.items():
                old = self.memory.get(conn, memory_id)
                if old["status"] != "confirmed" or old["updated_at"] != expected_version:
                    raise ReviewConflict("A selected memory changed. Refresh the comparison and review it again.")

            existing = conn.execute("""
                SELECT id, status FROM memories WHERE user_id = ? AND normalized = ?
            """, (USER_ID, normalize(item.content))).fetchone()
            if existing and existing["status"] == "archived":
                raise ReviewConflict(
                    "This text is already archived. Restore it from the Memory Library or revise the proposal."
                )

            memory_id = (
                existing["id"] if existing else self.memory.insert(conn, item, proposal["turn_id"])
            )
            if memory_id in approval.archive_versions:
                raise ReviewConflict("The proposed memory and the memory to archive are identical.")

            self.memory.revise_in_transaction(conn, memory_id, item=item, status="confirmed")
            for old_id in approval.archive_versions:
                self.memory.revise_in_transaction(conn, old_id, status="archived")

            if approval.identity_category:
                write_attribute(conn, approval.identity_category, item.content, "user_learning")
            if approval.pattern_axis:
                write_correction(conn, approval.pattern_axis, item.content)

            conn.execute(
                "UPDATE learning_proposals SET status = 'approved', updated_at = ? WHERE id = ?",
                (now(), key),
            )

    def dismiss(self, key: str):
        with self.memory.db(write=True) as conn:
            proposal = self.get(conn, key)
            if proposal["status"] == "approved":
                raise ReviewConflict("An approved proposal has already been applied.")

            conn.execute(
                "UPDATE learning_proposals SET status = 'dismissed', updated_at = ? WHERE id = ?",
                (now(), key),
            )

    def audit(self) -> list[dict]:
        with self.memory.db() as conn:
            rows = conn.execute("""
                SELECT id, entity, record_key, action, happened_at, before_value, after_value
                FROM learning_audit WHERE user_id = ? ORDER BY id DESC LIMIT 100
            """, (USER_ID,))
            return [
                dict(row) | {
                    key: json.loads(row[key]) if row[key] else None
                    for key in ("before_value", "after_value")
                }
                for row in rows
            ]