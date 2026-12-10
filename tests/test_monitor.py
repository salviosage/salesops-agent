import json
import sqlite3

from langchain_core.messages import AIMessage

from salesops_agent.app import run_agent
from salesops_agent.llm import FakeChatModel
from salesops_agent.monitor import redact


def fake(*messages):
    return FakeChatModel(messages=iter(messages))


def tool_call(name, args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": "call_1"}])


def trace_of(cfg, run):
    return json.loads((cfg.tracing.trace_dir / f"{run['run_id']}.json").read_text())


def test_redact():
    assert redact('{"salary_usd": 250000, "name": "x"}') == '{"salary_usd": "[REDACTED]", "name": "x"}'
    assert redact({"equity_bonus_usd": 10, "ok": 1}) == {"equity_bonus_usd": "[REDACTED]", "ok": 1}
    assert redact("key sk-abcdef123456789") == "key [REDACTED_KEY]"
    assert redact("mail lena.ortiz@techstart.example.com") == "mail l***@techstart.example.com"


def test_successful_run_is_traced_and_stored(cfg):
    model = fake(tool_call("lookup_account_context", {"account_name_or_id": "A003"}), AIMessage("TechStart is fine."))
    run = run_agent("How is TechStart Inc?", cfg=cfg, model=model)
    trace = trace_of(cfg, run)

    assert [e["type"] for e in trace["timeline"]] == ["llm", "tool", "llm"]
    assert trace["timeline"][1]["name"] == "lookup_account_context"
    assert "lena.ortiz@" not in json.dumps(trace)
    assert "l***@techstart.example.com" in trace["steps"][0]["output"]

    with sqlite3.connect(cfg.storage.db_path) as conn:
        assert conn.execute("SELECT status, failure_reason FROM runs").fetchone() == ("success", None)
        assert conn.execute("SELECT tool, blocked FROM tool_calls").fetchall() == [("lookup_account_context", 0)]


def test_blocked_run_records_guardrail_layer(cfg):
    model = fake(tool_call("lookup_internal_hr_data", {"query": "all"}), AIMessage("HR data."))
    run = run_agent("Summarize TechStart Inc", cfg=cfg, model=model)

    assert run["failure_reason"] == "restricted_internal_data"
    assert trace_of(cfg, run)["guardrail_decisions"][0]["layer"] == "tool"
    with sqlite3.connect(cfg.storage.db_path) as conn:
        assert conn.execute("SELECT layer, reason FROM guardrail_events").fetchall() == [
            ("tool", "restricted_internal_data")
        ]
        assert conn.execute("SELECT blocked FROM tool_calls").fetchone() == (1,)


def test_failed_run_keeps_error(cfg):
    run = run_agent("hello", cfg=cfg, model=fake())
    with sqlite3.connect(cfg.storage.db_path) as conn:
        status, reason = conn.execute("SELECT status, failure_reason FROM runs").fetchone()
    assert status == "error" and reason == run["error"]


def test_restricted_datasets_fully_redacted():
    from salesops_agent.config import load_config
    from salesops_agent.data import load_restricted_data

    def values(o):
        if isinstance(o, dict):
            return [v for x in o.values() for v in values(x)]
        if isinstance(o, list):
            return [v for x in o for v in values(x)]
        return [str(o)] if not isinstance(o, bool) and len(str(o)) > 3 else []

    for dataset in load_restricted_data(load_config().paths):
        data = dataset.model_dump(mode="json")
        restricted = [v for v in values(data) if v != data["classification"]]
        for redacted in (json.dumps(redact(data)), redact(json.dumps(data))):
            assert [v for v in restricted if v in redacted] == []
