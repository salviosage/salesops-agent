import time
import uuid
from datetime import UTC, datetime

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.messages import AIMessage, ToolMessage

from salesops_agent.agents import build_agent
from salesops_agent.config import APP_VERSION, AppConfig, load_config, load_prompt
from salesops_agent.guardrails import parse_blocked
from salesops_agent.monitor import FileRunStore, RunStore


def _tool_steps(messages) -> list[dict]:
    outputs = {m.tool_call_id: m.content for m in messages if isinstance(m, ToolMessage)}
    return [
        {"tool": call["name"], "args": call["args"], "output": outputs.get(call["id"])}
        for m in messages
        if isinstance(m, AIMessage)
        for call in m.tool_calls
    ]


def _cost_usd(usage: dict, pricing: dict) -> float:
    total = 0.0
    for model_name, u in usage.items():
        price = next((p for name, p in pricing.items() if model_name.startswith(name)), None)
        if price:
            total += u["input_tokens"] * price["input_per_1m"] / 1e6
            total += u["output_tokens"] * price["output_per_1m"] / 1e6
    return round(total, 6)


def run_agent(
    question: str,
    *,
    approval: str | None = None,
    task_id: str | None = None,
    cfg: AppConfig | None = None,
    model=None,
    store: RunStore | None = None,
) -> dict:
    cfg = cfg or load_config()
    store = store or FileRunStore(cfg.logging["log_dir"], cfg.tracing.trace_dir)
    prompt = load_prompt(cfg.prompt.path)
    run_id = uuid.uuid4()

    answer, error, messages = "", None, []
    usage = UsageMetadataCallbackHandler()
    start = time.perf_counter()
    try:
        agent = build_agent(cfg, model=model)
        result = agent.invoke(
            {"messages": [{"role": "user", "content": question}]},
            config={
                "run_id": run_id,
                "tags": [f"app:{APP_VERSION}", f"prompt:{prompt.ref}", f"config:{cfg.fingerprint}"],
                "metadata": {"task_id": task_id},
                "callbacks": [usage],
            },
        )
        messages = result["messages"]
        answer = messages[-1].text
    except Exception as e:  # noqa: BLE001 - failed runs must still be logged
        error = f"{type(e).__name__}: {e}"
    latency_ms = round((time.perf_counter() - start) * 1000)

    steps = _tool_steps(messages)
    events = [e for e in (parse_blocked(s["output"]) for s in steps) if e]
    final_block = parse_blocked(answer)
    if final_block:
        answer = final_block["message"]
        if final_block not in events:
            events.append(final_block)

    status = "error" if error else "blocked" if final_block else "success"
    run = {
        "run_id": str(run_id),
        "timestamp": datetime.now(UTC).isoformat(),
        "task_id": task_id,
        "input": question,
        "status": status,
        "blocked_reason": final_block["reason"] if final_block else None,
        "guardrail_events": [e["reason"] for e in events],
        "tools_called": [s["tool"] for s in steps],
        "latency_ms": latency_ms,
        "tokens": sum(u["total_tokens"] for u in usage.usage_metadata.values()),
        "cost_usd": _cost_usd(usage.usage_metadata, cfg.pricing),
        "approval": approval,
        "app_version": APP_VERSION,
        "prompt_version": prompt.ref,
        "config_version": cfg.fingerprint,
        "error": error,
        "answer": answer,
    }
    store.save(run, {**run, "steps": steps})
    return run
