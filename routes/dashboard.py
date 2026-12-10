import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter

from database import USER_ID

TOTALS = """
SELECT
    (SELECT COUNT(*) FROM identity_attributes
        WHERE user_id = :user AND confirmation_status = 'confirmed') AS identity,
    (SELECT COUNT(*) FROM memories
        WHERE user_id = :user AND status = 'confirmed'
        AND (valid_from IS NULL OR valid_from <= :today)
        AND (valid_until IS NULL OR valid_until >= :today)) AS memories,
    (SELECT COUNT(*) FROM memories WHERE user_id = :user AND status = 'pending') AS memory_review,
    (SELECT COUNT(*) FROM decisions WHERE user_id = :user) AS decisions,
    (SELECT COUNT(*) FROM learning_proposals
        WHERE user_id = :user AND status = 'pending') AS learning,
    (SELECT COUNT(*) FROM writing_samples WHERE user_id = :user) AS samples
"""

RECENT = """
SELECT entity, record_key, action, happened_at
FROM (
    SELECT entity, record_key, action, happened_at
    FROM learning_audit WHERE user_id = :user
    UNION ALL
    SELECT 'learning', '', status, updated_at
    FROM learning_proposals WHERE user_id = :user AND status IN ('approved', 'dismissed')
)
ORDER BY happened_at DESC
LIMIT 6
"""


def dashboard_router(path: Path) -> APIRouter:
    router = APIRouter(tags=["dashboard"])

    @router.get("/dashboard")
    def dashboard():
        today = datetime.now(UTC).date()
        days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
        parameters = {
            "user": USER_ID,
            "today": today.isoformat(),
            "start": days[0].isoformat(),
        }

        with closing(sqlite3.connect(path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")

            totals = dict(conn.execute(TOTALS, parameters).fetchone())
            identity = [dict(row) for row in conn.execute("""
                SELECT category, value FROM identity_attributes
                WHERE user_id = :user AND confirmation_status = 'confirmed'
                ORDER BY CASE category
                    WHEN 'values' THEN 0
                    WHEN 'decision_preferences' THEN 1
                    WHEN 'short_term_goals' THEN 2
                    WHEN 'background' THEN 3
                    ELSE 4 END,
                    updated_at DESC
                LIMIT 4
            """, parameters)]
            events = [dict(row) for row in conn.execute(RECENT, parameters)]
            activity = Counter({
                row["day"]: row["total"] for row in conn.execute("""
                    SELECT substr(happened_at, 1, 10) AS day, COUNT(*) AS total
                    FROM learning_audit
                    WHERE user_id = :user AND happened_at >= :start
                    GROUP BY day
                """, parameters)
            })

        return {
            "totals": totals,
            "identity": identity,
            "recent": events,
            "activity": [
                {"day": day.isoformat(), "count": activity[day.isoformat()]}
                for day in days
            ],
        }

    return router