import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS approvals (thread_id TEXT, tool TEXT, decision TEXT, decided_at TEXT)"
    )
    return conn


def make_checkpointer(conn: sqlite3.Connection) -> SqliteSaver:
    return SqliteSaver(conn)


def record_approval(conn: sqlite3.Connection, thread_id: str, tool: str, decision: str) -> None:
    conn.execute(
        "INSERT INTO approvals VALUES (?, ?, ?, ?)",
        (thread_id, tool, decision, datetime.now(UTC).isoformat()),
    )
    conn.commit()


def has_approval(conn: sqlite3.Connection, thread_id: str, tool: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM approvals WHERE thread_id = ? AND tool = ? AND decision = 'approve'",
        (thread_id, tool),
    ).fetchone()
    return row is not None
