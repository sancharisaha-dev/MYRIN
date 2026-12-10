import sqlite3

DDL = """
CREATE TABLE IF NOT EXISTS learning_audit (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    entity TEXT NOT NULL,
    record_key TEXT NOT NULL,
    action TEXT NOT NULL,
    happened_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    before_value TEXT,
    after_value TEXT
);
"""

IDENTITY_FIELDS = (
    "category", "value", "source", "confidence",
    "confirmation_status", "created_at", "updated_at",
)


def identity_snapshot(alias: str) -> str:
    fields = ", ".join(f"'{key}', {alias}.{key}" for key in IDENTITY_FIELDS)
    return f"json_object({fields})"


def initialize_audit(conn: sqlite3.Connection):
    conn.executescript(DDL)

    for event, action in (("INSERT", "created"), ("UPDATE", "updated")):
        before = identity_snapshot("OLD") if event == "UPDATE" else "NULL"
        after = identity_snapshot("NEW")
        conn.executescript(f"""
            CREATE TRIGGER IF NOT EXISTS audit_identity_{event.lower()}
            AFTER {event} ON identity_attributes BEGIN
                INSERT INTO learning_audit (
                    user_id, entity, record_key, action, before_value, after_value
                )
                VALUES (NEW.user_id, 'identity', NEW.category, '{action}', {before}, {after});
            END;
        """)

        memory_action = "NEW.status" if event == "INSERT" else (
            "CASE WHEN OLD.status <> NEW.status THEN NEW.status ELSE 'updated' END"
        )
        conn.executescript(f"""
            CREATE TRIGGER IF NOT EXISTS audit_memory_{event.lower()}
            AFTER {event} ON memories BEGIN
                INSERT INTO learning_audit (user_id, entity, record_key, action)
                VALUES (NEW.user_id, 'memory', NEW.id, {memory_action});
            END;
        """)

    conn.executescript("""
        CREATE TRIGGER IF NOT EXISTS audit_memory_delete AFTER DELETE ON memories BEGIN
            DELETE FROM learning_audit
            WHERE user_id = OLD.user_id AND entity = 'memory' AND record_key = OLD.id;
            INSERT INTO learning_audit (user_id, entity, record_key, action)
            VALUES (OLD.user_id, 'memory', OLD.id, 'deleted');
        END;
    """)