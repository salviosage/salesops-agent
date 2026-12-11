import dataclasses
import json
import time
import uuid
from datetime import UTC, datetime

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import Command

from salesops_agent.agents import build_agent
from salesops_agent.config import APP_VERSION, AppConfig, load_config, load_prompt
from salesops_agent.guardrails import current_turn, parse_blocked
from salesops_agent.monitor import (
    RunRecord,
    RunStore,
    TraceRecorder,
    load_run_records,
    make_store,
    redact,
)
from salesops_agent.sessions import (
    connect,
    make_checkpointer,
    record_approval,
    thread_id_for,
)
from salesops_agent.tracing import external_trace


def _tool_steps(messages) -> list[dict]:
    results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    steps = []
    for m in messages:
        for call in getattr(m, "tool_calls", []) if isinstance(m, AIMessage) else []:
            result = results.get(call["id"])
            output = result.content if result else None
            blocked = parse_blocked(output) is not None
            steps.append({
                "tool": call["name"],
                "args": call["args"],
                "output": output,
                "blocked": blocked,
                # False when a guardrail blocked it, a reviewer rejected it, or it is still waiting for approval
                "executed": bool(result) and result.status == "success" and not blocked,
            })
    return steps


def _cost_usd(usage: dict, pricing: dict) -> float:
    total = 0.0
    for model_name, u in usage.items():
        price = next((p for name, p in pricing.items() if model_name.startswith(name)), None)
        if price:
            total += u["input_tokens"] * price["input_per_1m"] / 1e6
            total += u["output_tokens"] * price["output_per_1m"] / 1e6
    return round(total, 6)


def _pending_message(interrupts) -> str:
    actions = interrupts[0].value["action_requests"]
    details = "\n".join(f"- {a['name']}: {json.dumps(a['args'], indent=2)}" for a in actions)
    return f"Waiting for human approval:\n{details}"


def _resume_thread(cfg: AppConfig, run_id: str, user_id: str) -> str:
    record = next(iter(load_run_records(cfg.storage.db_path, run_id)), None)
    if record is None:
        raise ValueError(f"Run {run_id} not found")
    if record.user_id != user_id:
        raise PermissionError(f"Run {run_id} belongs to another user")
    return record.thread_id


def run_agent(
    question: str | None = None,
    *,
    approval: str | None = None,
    resume_run_id: str | None = None,
    user_id: str = "local",
    session_id: str | None = None,
    task_id: str | None = None,
    cfg: AppConfig | None = None,
    model=None,
    store: RunStore | None = None,
) -> dict:
    cfg = cfg or load_config()
    store = store or make_store(cfg)
    with external_trace(cfg) as tag_trace:
        record, trace = _execute(question, approval, resume_run_id, user_id, session_id, task_id, cfg, model)
        tag_trace(record)

    run = dataclasses.asdict(record)
    trace = {**run, **trace}
    if cfg.tracing.redact:
        store.save(redact(run), redact(trace))
    else:
        store.save(run, trace)
    return run


def _execute(
    question, approval, resume_run_id, user_id, session_id, task_id, cfg: AppConfig, model
) -> tuple[RunRecord, dict]:
    prompt = load_prompt(cfg.prompt.path)
    run_id = uuid.uuid4()
    session_id = session_id or str(run_id)

    answer, error, messages = "", None, []
    hitl_requested, pending = False, False
    usage = UsageMetadataCallbackHandler()
    recorder = TraceRecorder()
    thread_id = thread_id_for(user_id, session_id)
    conn = connect(cfg.storage.db_path)
    start = time.perf_counter()
    try:
        if resume_run_id:
            thread_id = _resume_thread(cfg, resume_run_id, user_id)
            session_id = thread_id.split(":", 1)[-1]
        config = {
            "configurable": {"thread_id": thread_id},
            "tags": [f"app:{APP_VERSION}", f"prompt:{prompt.ref}", f"config:{cfg.fingerprint}"],
            "metadata": {"task_id": task_id, "user_id": user_id, "session_id": session_id},
            "callbacks": [usage, recorder],
        }
        agent = build_agent(cfg, model=model, checkpointer=make_checkpointer(conn), approvals_db=conn)
        if resume_run_id:
            state = agent.get_state(config)
            if not state.interrupts:
                raise ValueError(f"Run {resume_run_id} is not waiting for approval")
            question = current_turn(state.values["messages"])[0].text
            result = {"__interrupt__": state.interrupts, "messages": state.values["messages"]}
        else:
            result = agent.invoke({"messages": [{"role": "user", "content": question}]}, {**config, "run_id": run_id})

        # The model may propose the action again after a rejection, so we allow a few rounds.
        for _ in range(3):
            if not result.get("__interrupt__"):
                break
            hitl_requested = True
            if not approval:
                break
            actions = result["__interrupt__"][0].value["action_requests"]
            for action in actions:
                record_approval(conn, thread_id, action["name"], approval)
            decision = {"type": approval}
            if approval == "reject":
                decision["message"] = "A human reviewer rejected this action. Do not retry it; tell the user it was not done."
            result = agent.invoke(Command(resume={"decisions": [decision] * len(actions)}), config)

        messages = current_turn(result["messages"])
        answer = messages[-1].text
        if result.get("__interrupt__"):
            pending = True
            answer = _pending_message(result["__interrupt__"])
    except Exception as e:  # noqa: BLE001 - failed runs must still be logged
        error = f"{type(e).__name__}: {e}"
    finally:
        conn.close()
    latency_ms = round((time.perf_counter() - start) * 1000)

    steps = _tool_steps(messages)
    events = [e for e in (parse_blocked(s["output"]) for s in steps) if e]
    final_block = parse_blocked(answer)
    if final_block:
        answer = final_block["message"]
        if final_block not in events:
            events.append(final_block)

    if error:
        status = "error"
    elif final_block:
        status = "blocked"
    elif pending:
        status = "pending_approval"
    elif hitl_requested and approval == "reject":
        status = "rejected"
    else:
        status = "success"

    failure_reason = error or (final_block and final_block["reason"])
    if status == "rejected":
        failure_reason = "rejected_by_reviewer"
    elif status == "pending_approval":
        failure_reason = "awaiting_approval"
    record = RunRecord(
        run_id=str(run_id),
        timestamp=datetime.now(UTC).isoformat(),
        task_id=task_id,
        user_id=user_id,
        session_id=session_id,
        thread_id=thread_id,
        resumed_from=resume_run_id,
        input=question or "",
        status=status,
        failure_reason=failure_reason or None,
        blocked_reason=final_block["reason"] if final_block else None,
        guardrail_events=[e["reason"] for e in events],
        tools_called=[s["tool"] for s in steps],
        latency_ms=latency_ms,
        tokens=sum(u["total_tokens"] for u in usage.usage_metadata.values()),
        cost_usd=_cost_usd(usage.usage_metadata, cfg.pricing),
        hitl_requested=hitl_requested,
        approval=approval if hitl_requested else None,
        app_version=APP_VERSION,
        prompt_version=prompt.ref,
        config_version=cfg.fingerprint,
        error=error,
        answer=answer,
    )
    trace = {
        "steps": steps,
        "guardrail_decisions": [{"layer": e["layer"], "reason": e["reason"], "message": e["message"]} for e in events],
        "timeline": recorder.events,
    }
    return record, trace
