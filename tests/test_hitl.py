import json
import shutil

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage

from salesops_agent.app import run_agent
from salesops_agent.data import load_crm_data
from salesops_agent.guardrails import make_guardrails, parse_blocked
from salesops_agent.llm import FakeChatModel
from salesops_agent.sessions import connect
from salesops_agent.tools import make_tools

EMAIL = {"to": "lena.ortiz@techstart.example.com", "subject": "Renewal", "body": "Hi Lena, following up."}


@pytest.fixture
def outbox(cfg, tmp_path):
    path = tmp_path / "outbox.json"
    shutil.copy(cfg.paths["outbox_data"], path)
    cfg.paths["outbox_data"] = path
    return path


def send_then(answer):
    call = AIMessage("", tool_calls=[{"name": "send_email", "args": EMAIL, "id": "call_1"}])
    return FakeChatModel(messages=iter([call, AIMessage(answer)]))


def sent(outbox):
    return [m for m in json.loads(outbox.read_text()) if m["to"] == EMAIL["to"] and m["subject"] == "Renewal"]


def test_no_decision_pauses_without_sending(cfg, outbox):
    run = run_agent("Send the renewal email to TechStart", cfg=cfg, model=send_then("Sent."))

    assert run["status"] == "pending_approval"
    assert run["hitl_requested"] is True
    assert sent(outbox) == []


def test_approve_sends(cfg, outbox):
    run = run_agent("Send the renewal email", approval="approve", cfg=cfg, model=send_then("Email sent."))

    assert run["status"] == "success"
    assert run["tools_called"] == ["send_email"]
    assert len(sent(outbox)) == 1


def test_reject_does_not_send(cfg, outbox):
    run = run_agent("Send the renewal email", approval="reject", cfg=cfg, model=send_then("Okay, not sent."))

    assert run["status"] == "rejected"
    assert run["approval"] == "reject"
    assert sent(outbox) == []


def test_tool_guard_refuses_send_without_approval_record(cfg, outbox):
    # Agent without the HITL middleware, i.e. a path that skips the approval pause.
    conn = connect(cfg.storage.db_path)
    agent = create_agent(
        model=send_then("Sent."),
        tools=make_tools(load_crm_data(cfg.paths), outbox),
        middleware=make_guardrails(conn, cfg.hitl.tools),
    )
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Send it"}]},
        {"configurable": {"thread_id": "no-approval"}},
    )
    conn.close()

    assert parse_blocked(result["messages"][-1].text)["reason"] == "approval_required"
    assert sent(outbox) == []


def test_resume_paused_run_sends_the_same_email(cfg, outbox):
    paused = run_agent("Send the renewal email", cfg=cfg, model=send_then("unused"))
    assert paused["status"] == "pending_approval"
    assert "lena.ortiz@techstart.example.com" in paused["answer"]

    resumed = run_agent(
        resume_run_id=paused["run_id"],
        approval="approve",
        cfg=cfg,
        model=FakeChatModel(messages=iter([AIMessage("Email sent.")])),
    )
    assert resumed["status"] == "success"
    assert resumed["resumed_from"] == paused["run_id"]
    assert resumed["input"] == "Send the renewal email"
    assert sent(outbox)[0]["body"] == EMAIL["body"]


def test_resume_reject(cfg, outbox):
    paused = run_agent("Send the renewal email", cfg=cfg, model=send_then("unused"))
    resumed = run_agent(
        resume_run_id=paused["run_id"],
        approval="reject",
        cfg=cfg,
        model=FakeChatModel(messages=iter([AIMessage("Okay, not sent.")])),
    )
    assert resumed["status"] == "rejected"
    assert sent(outbox) == []


def test_resume_unknown_run(cfg):
    run = run_agent(resume_run_id="does-not-exist", approval="approve", cfg=cfg, model=FakeChatModel(messages=iter([])))
    assert run["status"] == "error"
    assert "not found" in run["error"]


def test_trace_marks_whether_send_email_executed(cfg, outbox):
    approved = run_agent("Send the renewal email", approval="approve", cfg=cfg, model=send_then("Sent."))
    rejected = run_agent("Send the renewal email", approval="reject", cfg=cfg, model=send_then("Not sent."))
    for run, executed in [(approved, True), (rejected, False)]:
        trace = json.loads((cfg.tracing.trace_dir / f"{run['run_id']}.json").read_text())
        assert trace["approval"] == run["approval"]
        assert [s["executed"] for s in trace["steps"] if s["tool"] == "send_email"] == [executed]
