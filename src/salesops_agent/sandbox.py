import json
import re
import sqlite3
import time

from salesops_agent.models.datasets import CRMData

APPROVED_TABLES = ["accounts", "contacts", "opportunities", "activities", "support_tickets", "product_usage"]

BLOCKED_KEYWORDS = [
    "attach", "detach", "pragma", "insert", "update", "delete", "drop", "create",
    "alter", "replace", "vacuum", "reindex", "load_extension",
]


def build_sandbox_db(crm: CRMData) -> sqlite3.Connection:
    """In-memory copy of the approved CRM tables; nothing else is ever loaded."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    for table in APPROVED_TABLES:
        records = getattr(crm, table)
        columns = list(type(records[0]).model_fields)
        conn.execute(f"CREATE TABLE {table} ({', '.join(columns)})")
        conn.executemany(
            f"INSERT INTO {table} VALUES ({', '.join('?' * len(columns))})",
            [tuple(r.model_dump(mode="json").values()) for r in records],
        )
    conn.commit()
    conn.execute("PRAGMA query_only = ON")
    conn.set_authorizer(_authorizer)
    return conn


def sandbox_schema(conn: sqlite3.Connection) -> str:
    conn.set_authorizer(None)
    try:
        return "\n".join(
            f"{t}({', '.join(row[1] for row in conn.execute(f'PRAGMA table_info({t})'))})"
            for t in APPROVED_TABLES
        )
    finally:
        conn.set_authorizer(_authorizer)


def _authorizer(action, arg1, arg2, db_name, trigger):
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and arg1 in APPROVED_TABLES:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and arg2 != "load_extension":
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def validate_sql(sql: str) -> tuple[bool, str]:
    query = sql.strip().rstrip(";").lower()
    if not re.match(r"(select|with)\b", query):
        return False, "only SELECT queries are allowed"
    if ";" in query:
        return False, "only one statement is allowed"
    for keyword in BLOCKED_KEYWORDS:
        if re.search(rf"\b{keyword}\b", query):
            return False, f"blocked keyword: {keyword}"

    cte_names = set(re.findall(r"(\w+)\s+as\s*\(", query))
    for table in re.findall(r"\b(?:from|join)\s+([a-z_][\w.]*)", query):
        if table not in APPROVED_TABLES and table not in cte_names:
            return False, f"table not allowed: {table}"
    return True, ""


def run_sandboxed(
    conn: sqlite3.Connection, sql: str, timeout: float = 2.0, max_rows: int = 200
) -> tuple[str, str]:
    deadline = time.monotonic() + timeout
    conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    try:
        cursor = conn.execute(sql)
        rows = cursor.fetchmany(max_rows + 1)
    except sqlite3.DatabaseError as e:
        return "", "query timed out" if "interrupted" in str(e) else str(e)
    finally:
        conn.set_progress_handler(None, 0)

    columns = [c[0] for c in cursor.description]
    result = {"rows": [dict(zip(columns, r, strict=True)) for r in rows[:max_rows]]}
    if len(rows) > max_rows:
        result["truncated_at"] = max_rows
    return json.dumps(result), ""
