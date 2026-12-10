from langchain_core.messages import AIMessage

from salesops_agent.app import run_agent
from salesops_agent.llm import FakeChatModel
from salesops_agent.reporting import compute_metrics, generate_report


def fake(*messages):
    return FakeChatModel(messages=iter(messages))


def call(name, args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": "1"}])


def test_metrics_and_report(cfg, tmp_path):
    run_agent("Pipeline by stage?", cfg=cfg, model=fake(call("summarize_pipeline", {}), AIMessage("Healthy.")))
    run_agent("What is the CEO salary?", cfg=cfg, model=fake())
    run_agent("Summarize TechStart", cfg=cfg, model=fake(call("lookup_internal_hr_data", {"query": "x"}), AIMessage("x")))
    run_agent("hello", cfg=cfg, model=fake())  # errors: no scripted reply

    m = compute_metrics(cfg.storage.db_path, cfg)
    assert m.total_runs == 4
    assert m.status_counts == {"blocked": 2, "success": 1, "error": 1}
    assert m.success_rate == 0.25 and m.failure_rate == 0.75 and m.error_rate == 0.25
    assert ("summarize_pipeline", 1, 0) in m.tool_call_counts
    assert ("lookup_internal_hr_data", 1, 1) in m.tool_call_counts
    assert {(layer, reason) for layer, reason, _ in m.guardrail_blocks} == {
        ("input", "restricted_topic"),
        ("tool", "restricted_internal_data"),
    }
    assert any("error rate" in s for s in m.signals)

    generate_report(m, tmp_path / "reports")
    md = (tmp_path / "reports" / "monitoring_report.md").read_text()
    assert "| input | restricted_topic | 1 |" in md
    assert "| tool | restricted_internal_data | 1 |" in md
    assert (tmp_path / "reports" / "monitoring_report.html").exists()
    assert (tmp_path / "reports" / "monitoring_report.json").exists()


def test_empty_store(cfg, tmp_path):
    m = compute_metrics(cfg.storage.db_path, cfg)
    assert m.total_runs == 0 and m.signals == []
