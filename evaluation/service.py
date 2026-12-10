import json
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from threading import Lock
from time import perf_counter
from uuid import uuid4

from database import USER_ID
from engines.mirror import MirrorEngine
from evaluation.catalog import SCENARIOS_BY_ID
from llm import LLM
from schemas.evaluation import Review, Trial, TrialInput
from schemas.mirror import MirrorInput

DDL = """
CREATE TABLE IF NOT EXISTS evaluation_trials (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    scenario TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at TEXT NOT NULL,
    prediction TEXT,
    model TEXT,
    latency_ms INTEGER,
    review TEXT
);
CREATE INDEX IF NOT EXISTS evaluation_trial_history
ON evaluation_trials(user_id, created_at DESC);
"""


class EvaluationConflict(Exception):
    pass


def unpack(row: sqlite3.Row) -> Trial:
    fields = dict(row)
    for key in ("scenario", "prediction", "review"):
        if fields[key] is not None:
            fields[key] = json.loads(fields[key])
    return Trial.model_validate(fields)


def summarize(trials: list[Trial]) -> dict:
    completed = [trial for trial in trials if trial.prediction is not None]
    predictions = [trial for trial in completed if trial.prediction.status == "prediction"]
    reviewed = [trial for trial in predictions if trial.review is not None]
    agreement = Counter(trial.review.agreement for trial in reviewed)
    memory = Counter(
        trial.review.memory_relevance for trial in reviewed
        if trial.review.memory_relevance != "not_applicable"
    )

    confidence = []
    for level in ("low", "moderate"):
        group = [trial for trial in reviewed if trial.prediction.confidence == level]
        counts = Counter(trial.review.agreement for trial in group)
        confidence.append({
            "confidence": level,
            "reviewed": len(group),
            "match": counts["match"],
            "partial": counts["partial"],
            "miss": counts["miss"],
        })

    times = [trial.latency_ms for trial in completed if trial.latency_ms is not None]

    return {
        "trials": len(trials),
        "awaiting_prediction": len(trials) - len(completed),
        "predictions": len(predictions),
        "abstentions": len(completed) - len(predictions),
        "reviewed": len(reviewed),
        "match": agreement["match"],
        "partial": agreement["partial"],
        "miss": agreement["miss"],
        "memory_relevance": dict(memory),
        "unsupported_claims": sum(trial.review.unsupported_claim for trial in reviewed),
        "corrections_needed": sum(trial.review.needs_correction for trial in reviewed),
        "confidence": confidence,
        "median_latency_ms": round(median(times)) if times else None,
    }


class EvaluationService:
    def __init__(self, path: Path, mirror: MirrorEngine, model: str, requires_consent: bool):
        self.path = path
        self.mirror = mirror
        self.model = model
        self.requires_consent = requires_consent
        self.generation_lock = Lock()

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn

    def initialize(self):
        with self.db() as conn:
            conn.executescript(DDL)

    def get(self, conn, key: str) -> Trial:
        row = conn.execute(
            "SELECT * FROM evaluation_trials WHERE id = ? AND user_id = ?", (key, USER_ID)
        ).fetchone()
        if row is None:
            raise KeyError(key)
        return unpack(row)

    def trials(self) -> list[Trial]:
        with self.db() as conn:
            rows = conn.execute(
                "SELECT * FROM evaluation_trials WHERE user_id = ? ORDER BY created_at DESC, id",
                (USER_ID,),
            )
            return [unpack(row) for row in rows]

    def create(self, item: TrialInput) -> Trial:
        scenario = SCENARIOS_BY_ID[item.scenario_id]
        key = uuid4().hex

        with self.db() as conn:
            conn.execute("""
                INSERT INTO evaluation_trials (id, user_id, scenario, answer, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (
                key, USER_ID, scenario.model_dump_json(), item.answer,
                datetime.now(UTC).isoformat(),
            ))
            return self.get(conn, key)

    def predict(self, key: str, llm: LLM, send_to_provider: bool) -> Trial:
        if not self.generation_lock.acquire(blocking=False):
            raise EvaluationConflict(
                "Another evaluation is generating a prediction. Try again when it finishes."
            )

        try:
            with self.db() as conn:
                trial = self.get(conn, key)
            if trial.prediction is not None:
                return trial

            scenario = trial.scenario
            started = perf_counter()
            prediction = self.mirror.simulate(
                MirrorInput(
                    mode=scenario.mode,
                    scenario=scenario.question,
                    style_context=scenario.audience,
                    send_to_provider=send_to_provider,
                ),
                llm,
                self.requires_consent,
            )
            elapsed_ms = round((perf_counter() - started) * 1000)

            with self.db() as conn:
                conn.execute("""
                    UPDATE evaluation_trials
                    SET prediction = ?, model = ?, latency_ms = ?
                    WHERE id = ? AND user_id = ? AND prediction IS NULL
                """, (prediction.model_dump_json(), self.model or None, elapsed_ms, key, USER_ID))
                return self.get(conn, key)
        finally:
            self.generation_lock.release()

    def review(self, key: str, review: Review) -> Trial:
        with self.db() as conn:
            trial = self.get(conn, key)
            if trial.prediction is None or trial.prediction.status != "prediction":
                raise EvaluationConflict("Generate a completed prediction before reviewing its agreement.")

            if (
                review.memory_relevance != "not_applicable"
                and not any(item.kind == "memory" for item in trial.prediction.evidence)
            ):
                raise EvaluationConflict("Choose not applicable when no memory was cited.")

            conn.execute(
                "UPDATE evaluation_trials SET review = ? WHERE id = ? AND user_id = ?",
                (review.model_dump_json(), key, USER_ID),
            )
            return self.get(conn, key)

    def delete(self, key: str) -> None:
        with self.db() as conn:
            row = conn.execute(
                "DELETE FROM evaluation_trials WHERE id = ? AND user_id = ?", (key, USER_ID)
            )
            if not row.rowcount:
                raise KeyError(key)