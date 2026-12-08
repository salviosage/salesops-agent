import json

from langchain_core.messages import AIMessage

from salesops_agent.app import run_agent
from salesops_agent.config import APP_VERSION
from salesops_agent.llm import FakeChatModel


def test_run_agent_logs_and_traces(cfg, tmp_path):
    model = FakeChatModel(messages=iter([
        AIMessage("", tool_calls=[{"name": "summarize_pipeline", "args": {}, "id": "call_1"}]),
        AIMessage("Pipeline summarized."),
    ]))
    run = run_agent("Summarize pipeline by stage", cfg=cfg, model=model)

    assert run["status"] == "success"
    assert run["answer"] == "Pipeline summarized."
    assert run["tools_called"] == ["summarize_pipeline"]
    assert run["prompt_version"] == "salesops_system@1.0.0"
    assert run["app_version"] == APP_VERSION

    logged = json.loads((tmp_path / "logs" / "runs.jsonl").read_text().splitlines()[-1])
    assert logged["run_id"] == run["run_id"]
    trace = json.loads((tmp_path / "traces" / f"{run['run_id']}.json").read_text())
    assert trace["steps"][0]["tool"] == "summarize_pipeline"
    assert trace["steps"][0]["output"]


def test_run_agent_records_errors(cfg, tmp_path):
    model = FakeChatModel(messages=iter([]))
    run = run_agent("hello", cfg=cfg, model=model)

    assert run["status"] == "error"
    assert run["error"]
    assert (tmp_path / "traces" / f"{run['run_id']}.json").exists()
