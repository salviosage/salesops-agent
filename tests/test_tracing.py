import json

import pytest
from langchain_core.messages import AIMessage

from salesops_agent.app import run_agent
from salesops_agent.llm import FakeChatModel
from salesops_agent.replay import format_report, reconstruct_context


def lookup_then(answer):
    call = AIMessage("", tool_calls=[{"name": "lookup_account_context", "args": {"account_name_or_id": "A003"}, "id": "1"}])
    return FakeChatModel(messages=iter([call, AIMessage(answer)]))


def test_replay_rebuilds_run(cfg):
    run = run_agent("How is TechStart Inc?", cfg=cfg, model=lookup_then("TechStart is fine."))
    ctx = reconstruct_context(run["run_id"], cfg)

    assert ctx.restored
    assert ctx.input_text == "How is TechStart Inc?"
    assert ctx.tools_called == ["lookup_account_context"]
    assert ctx.final_output == "TechStart is fine."
    report = format_report(ctx)
    assert "lookup_account_context" in report
    assert "lena.ortiz@" not in report


def test_replay_unknown_run(cfg):
    assert reconstruct_context("nope", cfg).restored is False


def test_mlflow_trace_is_saved_with_tags_and_redacted(cfg, tmp_path):
    mlflow = pytest.importorskip("mlflow")
    cfg.tracing.external = ["mlflow"]
    cfg.tracing.mlflow_db = tmp_path / "mlflow.db"

    run = run_agent("How is TechStart Inc?", cfg=cfg, model=lookup_then("TechStart is fine."))

    trace = mlflow.search_traces(max_results=1, return_type="list", include_spans=True)[0]
    assert trace.info.tags["status"] == "success"
    assert trace.info.trace_metadata["run_id"] == run["run_id"]
    span_names = [s.name for s in trace.data.spans]
    assert span_names[0] == "salesops_run"
    assert "lookup_account_context" in span_names
    assert "lena.ortiz@" not in json.dumps([s.to_dict() for s in trace.data.spans], default=str)
