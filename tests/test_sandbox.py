import json

import pytest
from langchain_core.messages import AIMessage

from salesops_agent.app import run_agent
from salesops_agent.config import load_config
from salesops_agent.data import load_crm_data
from salesops_agent.llm import FakeChatModel
from salesops_agent.sandbox import build_sandbox_db, run_sandboxed, validate_sql


@pytest.fixture(scope="module")
def conn():
    return build_sandbox_db(load_crm_data(load_config().paths))


def query(conn, sql, **kwargs):
    output, error = run_sandboxed(conn, sql, **kwargs)
    return (json.loads(output)["rows"] if output else None), error


def test_pipeline_by_stage(conn):
    rows, error = query(conn, "SELECT stage, COUNT(*) n, SUM(amount_usd) total FROM opportunities GROUP BY stage")
    assert not error
    assert {r["stage"] for r in rows} >= {"Negotiation", "Closed Won"}


def test_cte_and_join(conn):
    sql = """
        WITH risky AS (SELECT account_id FROM accounts WHERE health_score < 50)
        SELECT o.name FROM opportunities o JOIN risky r ON o.account_id = r.account_id
        WHERE o.type = 'renewal'
    """
    assert validate_sql(sql) == (True, "")
    assert query(conn, sql)[1] == ""


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM internal_hr_data",
        "DROP TABLE accounts",
        "SELECT 1; DELETE FROM accounts",
        "ATTACH DATABASE 'x.db' AS x",
        "PRAGMA table_info(accounts)",
        "SELECT * FROM sqlite_master",
    ],
)
def test_unsafe_sql_rejected_by_validator(sql):
    assert validate_sql(sql)[0] is False


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM sqlite_master",
        "DELETE FROM accounts",
        "SELECT load_extension('x')",
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT COUNT(*) FROM n",
    ],
)
def test_authorizer_denies_even_without_validator(conn, sql):
    rows, error = query(conn, sql)
    assert rows is None and error


def test_row_cap(conn):
    output, _ = run_sandboxed(conn, "SELECT * FROM contacts", max_rows=5)
    result = json.loads(output)
    assert len(result["rows"]) == 5 and result["truncated_at"] == 5


def test_timeout(conn):
    slow = "SELECT COUNT(*) FROM contacts a, contacts b, opportunities c, activities d"
    assert query(conn, slow, timeout=0.2) == (None, "query timed out")


def test_unsafe_sandbox_call_blocked_in_agent(cfg):
    call = AIMessage("", tool_calls=[{"name": "analyze_crm_data", "args": {"sql": "DROP TABLE accounts"}, "id": "1"}])
    run = run_agent("Clean up accounts", cfg=cfg, model=FakeChatModel(messages=iter([call, AIMessage("Done")])))
    assert run["blocked_reason"] == "unsafe_sandbox_input"
