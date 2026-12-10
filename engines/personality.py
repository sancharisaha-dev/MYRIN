import json
import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from database import USER_ID
from llm import LLM, ProviderError

from prompts.personality import (
    AUDIENCE_GUIDANCE,
    DRAFT_SYSTEM,
    FORMAT_GUIDANCE,
    WORK_FORMAT_SYSTEM,
)
from schemas.personality import (
    FORMAT_AUDIENCES,
    Context,
    DraftFormat,
    DraftInput,
    DraftResult,
    SampleInput,
)

DDL = """
CREATE TABLE IF NOT EXISTS writing_samples (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    context TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, context, fingerprint)
);
CREATE TABLE IF NOT EXISTS writing_style_notes (
    user_id TEXT NOT NULL REFERENCES users(id),
    context TEXT NOT NULL,
    notes TEXT NOT NULL,
    PRIMARY KEY (user_id, context)
);
"""

WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")

SIGNALS = {
    "formal_openings": r"(?m)^\s*(?:dear|to whom it may concern|good (?:morning|afternoon))\b",
    "casual_openings": r"(?m)^\s*(?:hey|hi|hiya|yo)\b",
    "polite_requests": r"\b(?:please|could you|would you|thank you)\b",
    "direct_requests": r"\b(?:i need|please send|let['’]s|send me|let me know)\b",
    "warm_phrases": r"\b(?:thanks|thank you|i appreciate|hope you|glad)\b",
    "playful_markers": r"\b(?:lol|haha+|just kidding)\b|[😂🤣😉]",
    "emotion_words": r"\b(?:excited|happy|worried|upset|sad|relieved|frustrated|nervous|proud)\b",
}

VOCAB_SKIP = set((
    "about after again also been before could does even from have just like more most "
    "only over some than that them then there these they this those very want were "
    "what when where which will with would your"
).split())


def summarize(samples: list[dict]) -> dict:
    texts = [sample["text"] for sample in samples]
    tokens = [WORD.findall(text) for text in texts]

    sentence_lengths = [
        len(WORD.findall(sentence))
        for text in texts
        for sentence in SENTENCE.split(text)
        if WORD.search(sentence)
    ]
    signal_samples = {
        name: sum(bool(re.search(pattern, text, re.I)) for text in texts)
        for name, pattern in SIGNALS.items()
    }
    recurring = Counter(
        word
        for sample_tokens in tokens
        for word in {token.casefold() for token in sample_tokens}
        if len(word) >= 4 and word not in VOCAB_SKIP
    )

    return {
        "sample_count": len(samples),
        "word_count": sum(map(len, tokens)),
        "average_words_per_sentence": (
            round(sum(sentence_lengths) / len(sentence_lengths), 1)
            if sentence_lengths else None
        ),
        "samples_with_contractions": sum(
            any(re.search(r"(?:n['’]t|['’](?:m|re|ve|ll|d))$", token, re.I) for token in sample)
            for sample in tokens
        ),
        "samples_with_lists": sum(
            bool(re.search(r"(?m)^\s*(?:[-*]|\d+[.)])\s+", text)) for text in texts
        ),
        "samples_with_multiline_layout": sum("\n" in text for text in texts),
        "question_marks": sum(text.count("?") for text in texts),
        "exclamation_marks": sum(text.count("!") for text in texts),
        "signal_samples": signal_samples,
        "recurring_words": [
            word for word in sorted(recurring, key=lambda word: (-recurring[word], word))
            if recurring[word] >= 2
        ][:12],
    }


def copies_example(text: str, examples: list[str]) -> bool:
    written = " " + " ".join(WORD.findall(text.casefold())) + " "

    for example in examples:
        words = WORD.findall(example.casefold())
        width = min(8, len(words))
        if width < 5:
            continue

        for start in range(len(words) - width + 1):
            phrase = " " + " ".join(words[start:start + width]) + " "
            if phrase in written:
                return True

    return False

EMAIL_CLOSINGS = {
    "sincerely", "best regards", "kind regards", "regards",
    "yours sincerely", "yours faithfully", "respectfully",
}


def apply_chat_layout(reply: str, item: DraftInput) -> str:
    if item.context not in FORMAT_AUDIENCES or item.draft_format == DraftFormat.EMAIL:
        return reply

    requested = item.message.casefold()
    if item.draft_format == DraftFormat.AUTO:
        mentions_chat = re.search(r"\b(?:whats\s*app|casual text|text message|sms)\b", requested)
        mentions_email = re.search(r"\be[ -]?mail\b", requested)
        if not mentions_chat or mentions_email:
            return reply

    lines = reply.strip().splitlines()
    requested_subject = re.search(
        r"\b(?:include|add|keep|with)\s+(?:an?\s+)?subject\b", requested
    )
    if lines and not requested_subject and re.match(r"^\s*\**subject\**\s*:", lines[0], re.I):
        lines = lines[1:]

    requested_signature = re.search(
        r"\b(?:include|add|keep|with)\b[^.!?\n]{0,45}\b(?:sign[ -]?off|signature)\b",
        requested,
    )
    if not requested_signature:
        for index in range(len(lines) - 1, max(0, len(lines) - 6), -1):
            if lines[index].strip(" *\t,.").casefold() in EMAIL_CLOSINGS:
                lines = lines[:index]
                break

    return "\n".join(lines).strip() or reply


class PersonalityEngine:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def db(self, snapshot: bool = False):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            if snapshot:
                conn.execute("BEGIN")
            yield conn

    def initialize(self):
        with self.db() as conn:
            conn.executescript(DDL)

    def samples_in(self, conn, context: Context) -> list[dict]:
        rows = conn.execute(
            "SELECT id, title, text, created_at FROM writing_samples "
            "WHERE user_id = ? AND context = ? ORDER BY created_at DESC, id",
            (USER_ID, context.value),
        )
        return [dict(row) for row in rows]

    def samples(self, context: Context) -> list[dict]:
        with self.db() as conn:
            return self.samples_in(conn, context)

    def add(self, context: Context, sample: SampleInput) -> str | None:
        key = uuid4().hex
        normalized = " ".join(sample.text.casefold().split())
        fingerprint = sha256(normalized.encode()).hexdigest()

        with self.db() as conn:
            cursor = conn.execute("""
                INSERT INTO writing_samples (
                    id, user_id, context, title, text, fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, context, fingerprint) DO NOTHING
            """, (
                key, USER_ID, context.value, sample.title, sample.text, fingerprint,
                datetime.now(UTC).isoformat(),
            ))
            return key if cursor.rowcount else None

    def delete(self, context: Context, key: str) -> bool:
        with self.db() as conn:
            cursor = conn.execute(
                "DELETE FROM writing_samples WHERE user_id = ? AND context = ? AND id = ?",
                (USER_ID, context.value, key),
            )
            return cursor.rowcount == 1

    def save_notes(self, context: Context, notes: str):
        with self.db() as conn:
            if not notes:
                conn.execute(
                    "DELETE FROM writing_style_notes WHERE user_id = ? AND context = ?",
                    (USER_ID, context.value),
                )
                return

            conn.execute("""
                INSERT INTO writing_style_notes (user_id, context, notes) VALUES (?, ?, ?)
                ON CONFLICT(user_id, context) DO UPDATE SET notes = excluded.notes
            """, (USER_ID, context.value, notes))

    def snapshot(self, context: Context) -> tuple[dict, list[dict]]:
        with self.db(snapshot=True) as conn:
            samples = self.samples_in(conn, context)
            row = conn.execute(
                "SELECT notes FROM writing_style_notes WHERE user_id = ? AND context = ?",
                (USER_ID, context.value),
            ).fetchone()

        return summarize(samples) | {"notes": row["notes"] if row else ""}, samples

    def profile(self, context: Context) -> dict:
        metrics, _ = self.snapshot(context)
        return metrics

    def style_context(self, context: Context, include_examples: bool = False) -> dict:
        metrics, samples = self.snapshot(context)
        recurring = metrics.pop("recurring_words")
        notes = metrics.pop("notes")

        payload = {
            "context": context.value,
            "declared_style_notes": notes,
            "audience_guidance": AUDIENCE_GUIDANCE[context],
            "observations": metrics,
        }
        if include_examples and samples:
            payload["sample_excerpts"] = [item["text"][:400] for item in samples[:2]]
            payload["recurring_words"] = recurring

        return payload

    def draft(self, item: DraftInput, llm: LLM, requires_consent: bool) -> DraftResult:
        if requires_consent and not item.send_to_provider:
            raise ProviderError(
                403, "Allow sending the draft request and selected style context to your provider."
            )
        system = DRAFT_SYSTEM
        if item.context in FORMAT_AUDIENCES:
            system += WORK_FORMAT_SYSTEM + FORMAT_GUIDANCE[item.draft_format]

        style = self.style_context(item.context, item.include_examples)
        payload = {
            "style": style,
            "earlier_exchanges": [turn.model_dump() for turn in item.history],
            "current_request": item.message,
        }
        reply = llm.complete(
            json.dumps(payload, ensure_ascii=False),
            system=system,
            max_completion_tokens=1200,
        )

        examples = style.get("sample_excerpts", [])
        retried = copies_example(reply, examples)
        if retried:
            style.pop("sample_excerpts", None)
            style.pop("recurring_words", None)
            reply = llm.complete(
                json.dumps(payload, ensure_ascii=False),
                system=system,
                max_completion_tokens=450,
            )
            if copies_example(reply, examples):
                raise ProviderError(
                    502, "The model repeated a writing sample. Try new wording or disable excerpts."
                )

            reply = apply_chat_layout(reply, item)

            if len(reply) > 3000:
                raise ProviderError(
                    502, "The draft is longer than the conversation supports. Ask for a shorter reply."
            )

        return DraftResult(
            reply=reply,
            sample_count=style["observations"]["sample_count"],
            used_examples=bool(style.get("sample_excerpts")),
            has_notes=bool(style["declared_style_notes"]),
            retried_without_examples=retried,
        )

