import sqlite3
from contextlib import closing
from pathlib import Path

USER_ID = "local-user"


def initialize(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("INSERT OR IGNORE INTO users (id) VALUES (?)", (USER_ID,))


def get_user(path: Path) -> tuple[str, str]:
    with closing(sqlite3.connect(path)) as db:
        row = db.execute(
            "SELECT id, created_at FROM users WHERE id = ?", (USER_ID,)
        ).fetchone()

    if row is None:
        raise RuntimeError("SQLite setup did not create the local user.")
    return row