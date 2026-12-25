"""SQLite storage for accounts, sessions and the audit log.

The database file is created on first use at backend/data/athar_users.db (or at
ATHAR_DB_PATH). It holds password hashes, so it is never committed to git.
"""

import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "athar_users.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    is_active INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 1,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until INTEGER,
    created_at INTEGER NOT NULL,
    last_login_at INTEGER
);

-- Only a SHA-256 of each session token is stored, so a leaked database
-- cannot be used to take over live sessions.
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at INTEGER NOT NULL,
    actor TEXT,
    action TEXT NOT NULL,
    target TEXT,
    ip TEXT,
    outcome TEXT NOT NULL
);
"""


def db_path() -> Path:
    return Path(os.environ.get("ATHAR_DB_PATH") or DEFAULT_DB)


@contextmanager
def connect():
    """Open the database, commit if the block succeeds, roll back if it raises."""
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def audit(conn, action: str, outcome: str, actor: str | None = None,
          target: str | None = None, ip: str | None = None) -> None:
    """Record one security event. Passwords and tokens are never written here."""
    conn.execute(
        "INSERT INTO audit_log (at, actor, action, target, ip, outcome) VALUES (?, ?, ?, ?, ?, ?)",
        (int(time.time()), actor, action, target, ip, outcome),
    )
