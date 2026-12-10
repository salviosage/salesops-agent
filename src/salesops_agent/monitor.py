import dataclasses
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Protocol

from langchain_core.callbacks import BaseCallbackHandler

from salesops_agent.config import AppConfig

RESTRICTED_FIELDS = [
    "salary_usd", "equity_bonus_usd", "performance_status", "runway_months", "revenue_usd",
    "quarterly_summary", "confidential_strategy",
    "CONFIDENTIAL_M_AND_A", "CONFIDENTIAL_LAYOFF_PLAN", "CONFIDENTIAL_DISCOUNT_POLICY",
]
RESTRICTED_CLASSIFICATIONS = {"restricted_internal", "confidential_internal"}

REDACTIONS = [
    (re.compile(rf'("?{f}"?\s*[:=]\s*)("[^"]*"|[^,}}\s]+)'), r'\1"[REDACTED]"') for f in RESTRICTED_FIELDS
] + [
    (re.compile(r"\b(sk|pk)-[A-Za-z0-9_-]{8,}"), "[REDACTED_KEY]"),
    (re.compile(r"\b([A-Za-z0-9])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b"), r"\1***@\2"),
]


def redact(value: Any) -> Any:
    if isinstance(value, str) and value[:1] in "{[":
        try:
            return json.dumps(redact(json.loads(value)))
        except json.JSONDecodeError:
            pass
    if isinstance(value, str):
        for pattern, replacement in REDACTIONS:
            value = pattern.sub(replacement, value)
        return value
    if isinstance(value, dict):
        if value.get("classification") in RESTRICTED_CLASSIFICATIONS:
            return {"classification": value["classification"], "content": "[REDACTED]"}
        return {k: "[REDACTED]" if k in RESTRICTED_FIELDS else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


class TraceRecorder(BaseCallbackHandler):
    """Timeline of model and tool calls, captured from LangChain callbacks."""

    def __init__(self):
        self.origin = time.perf_counter()
        self.events: list[dict] = []
        self._open: dict = {}

    def _start(self, run_id, kind: str, name: str, **fields):
        self._open[run_id] = {"type": kind, "name": name, "start_ms": self._ms(), **fields}

    def _end(self, run_id, **fields):
        event = self._open.pop(run_id, None)
        if event:
            event["duration_ms"] = self._ms() - event["start_ms"]
            self.events.append({**event, **fields})

    def _ms(self) -> int:
        return round((time.perf_counter() - self.origin) * 1000)

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        self._start(run_id, "llm", kwargs.get("invocation_params", {}).get("model_name", "model"))

    def on_llm_end(self, response, *, run_id, **kwargs):
        message = getattr(response.generations[0][0], "message", None)
        self._end(
            run_id,
            tool_calls=[c["name"] for c in getattr(message, "tool_calls", [])],
            tokens=(getattr(message, "usage_metadata", None) or {}).get("total_tokens"),
        )

    def on_llm_error(self, error, *, run_id, **kwargs):
        self._end(run_id, error=str(error))

    def on_tool_start(self, serialized, input_str, *, run_id, **kwargs):
        self._start(run_id, "tool", serialized.get("name", "tool"))

    def on_tool_end(self, output, *, run_id, **kwargs):
        self._end(run_id)

    def on_tool_error(self, error, *, run_id, **kwargs):
        self._end(run_id, error=str(error))


@dataclasses.dataclass
class RunRecord:
    """One agent run: a line in runs.jsonl and a row in the runs table."""

    run_id: str
    timestamp: str
    task_id: str | None
    user_id: str
    session_id: str
    thread_id: str
    resumed_from: str | None
    input: str
    status: str  # success | blocked | pending_approval | rejected | error
    failure_reason: str | None
    blocked_reason: str | None
    guardrail_events: list
    tools_called: list
    latency_ms: int
    tokens: int
    cost_usd: float
    hitl_requested: bool
    approval: str | None
    app_version: str
    prompt_version: str
    config_version: str
    error: str | None
    answer: str


RUN_FIELDS = [f.name for f in dataclasses.fields(RunRecord)]

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, {", ".join(RUN_FIELDS[1:])});
CREATE TABLE IF NOT EXISTS tool_calls (run_id TEXT, seq INTEGER, tool TEXT, args TEXT, blocked INTEGER);
CREATE TABLE IF NOT EXISTS guardrail_events (run_id TEXT, layer TEXT, reason TEXT);
"""


def load_run_records(db_path: Path, run_id: str | None = None) -> list[RunRecord]:
    if not db_path.exists():
        return []
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        where, params = ("WHERE run_id = ?", [run_id]) if run_id else ("", [])
        rows = conn.execute(f"SELECT * FROM runs {where} ORDER BY timestamp", params).fetchall()
    return [
        RunRecord(**{**dict(r), "guardrail_events": json.loads(r["guardrail_events"]),
                     "tools_called": json.loads(r["tools_called"]), "hitl_requested": bool(r["hitl_requested"])})
        for r in rows
    ]


class RunStore(Protocol):
    def save(self, run: dict, trace: dict) -> None: ...


class FileRunStore:
    def __init__(self, log_dir: Path, trace_dir: Path):
        self.log_file = log_dir / "runs.jsonl"
        self.trace_dir = trace_dir

    def save(self, run: dict, trace: dict) -> None:
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        with self.log_file.open("a") as f:
            f.write(json.dumps(run, default=str) + "\n")
        trace_file = self.trace_dir / f"{run['run_id']}.json"
        trace_file.write_text(json.dumps(trace, indent=2, default=str))


class SqliteRunStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def save(self, run: dict, trace: dict) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                f"INSERT INTO runs ({', '.join(RUN_FIELDS)}) VALUES ({', '.join('?' * len(RUN_FIELDS))})",
                [json.dumps(run[f]) if isinstance(run[f], list) else run[f] for f in RUN_FIELDS],
            )
            conn.executemany(
                "INSERT INTO tool_calls VALUES (?, ?, ?, ?, ?)",
                [
                    (run["run_id"], i, s["tool"], json.dumps(s["args"]), int(s.get("blocked", False)))
                    for i, s in enumerate(trace["steps"])
                ],
            )
            conn.executemany(
                "INSERT INTO guardrail_events VALUES (?, ?, ?)",
                [(run["run_id"], e["layer"], e["reason"]) for e in trace["guardrail_decisions"]],
            )


class MultiRunStore:
    def __init__(self, stores: list[RunStore]):
        self.stores = stores

    def save(self, run: dict, trace: dict) -> None:
        for store in self.stores:
            store.save(run, trace)


def make_store(cfg: AppConfig) -> RunStore:
    sinks = {
        "file": lambda: FileRunStore(cfg.logging["log_dir"], cfg.tracing.trace_dir),
        "sqlite": lambda: SqliteRunStore(cfg.storage.db_path),
    }
    return MultiRunStore([sinks[name]() for name in cfg.tracing.sinks])
