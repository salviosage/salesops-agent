import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from salesops_agent.monitor import SCHEMA as RUNS_SCHEMA

APP_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users (user_id),
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_active_at TEXT NOT NULL,
    turns INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS approvals (thread_id TEXT, tool TEXT, decision TEXT, decided_at TEXT);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def init_db(db_path: Path) -> None:
    """Create every table once: users, sessions, approvals, run store and LangGraph checkpoints."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.executescript(APP_SCHEMA + RUNS_SCHEMA)
    SqliteSaver(conn).setup()
    conn.close()


def connect(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise RuntimeError(f"Database {db_path} not found. Run `salesops-agent init-db` first.")
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def thread_id_for(user_id: str, session_id: str) -> str:
    """Checkpointer key: namespaced by user, so a guessed session id can't reach another user's memory."""
    return f"{user_id}:{session_id}"


def make_checkpointer(conn: sqlite3.Connection) -> SqliteSaver:
    return SqliteSaver(conn)


def record_approval(conn: sqlite3.Connection, thread_id: str, tool: str, decision: str) -> None:
    conn.execute("INSERT INTO approvals VALUES (?, ?, ?, ?)", (thread_id, tool, decision, _now()))
    conn.commit()


def has_approval(conn: sqlite3.Connection, thread_id: str, tool: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM approvals WHERE thread_id = ? AND tool = ? AND decision = 'approve'",
        (thread_id, tool),
    ).fetchone()
    return row is not None


def create_session(db_path: Path, user_id: str, first_message: str) -> str:
    session_id = str(uuid.uuid4())
    title = " ".join(first_message.split())[:48] or "New session"
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO sessions (session_id, user_id, title, created_at, last_active_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, user_id, title, _now(), _now()),
        )
    return session_id


def list_sessions(db_path: Path, user_id: str) -> list[dict]:
    """Only the caller's own sessions: ownership is the WHERE clause."""
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM sessions WHERE user_id = ? ORDER BY last_active_at DESC", (user_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_session(db_path: Path, session_id: str, user_id: str) -> dict | None:
    """None unless the session belongs to user_id, even if the id is known."""
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_id = ? AND user_id = ?", (session_id, user_id)
        ).fetchone()
    return dict(row) if row else None


def touch_session(db_path: Path, session_id: str) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE sessions SET last_active_at = ?, turns = turns + 1 WHERE session_id = ?",
            (_now(), session_id),
        )
