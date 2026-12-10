import dataclasses

from langchain_core.messages import AIMessage, ToolMessage

from salesops_agent.config import AppConfig
from salesops_agent.monitor import load_run_records, redact
from salesops_agent.sessions import connect, make_checkpointer


@dataclasses.dataclass
class ReplayContext:
    run_id: str
    input_text: str = ""
    status: str = ""
    failure_reason: str = ""
    prompt_version: str = ""
    config_version: str = ""
    tools_called: list = dataclasses.field(default_factory=list)
    intermediate_values: list = dataclasses.field(default_factory=list)
    final_output: str = ""
    restored: bool = False


def reconstruct_context(run_id: str, cfg: AppConfig) -> ReplayContext:
    """Rebuild a past run from its checkpoint (thread_id == run_id) and its row in the runs table."""
    ctx = ReplayContext(run_id=run_id)
    record = next((r for r in reversed(load_run_records(cfg.storage.db_path)) if r.run_id == run_id), None)
    # A resumed run continues the original thread, so its checkpoint lives under resumed_from.
    thread_id = (record and record.resumed_from) or run_id

    conn = connect(cfg.storage.db_path)
    try:
        latest = make_checkpointer(conn).get_tuple({"configurable": {"thread_id": thread_id}})
    finally:
        conn.close()

    ctx.restored = latest is not None
    messages = latest.checkpoint["channel_values"].get("messages", []) if latest else []
    for msg in messages:
        if isinstance(msg, ToolMessage):
            ctx.tools_called.append(msg.name)
            ctx.intermediate_values.append(msg.text)
        elif isinstance(msg, AIMessage) and msg.text:
            ctx.final_output = msg.text

    if record:
        ctx.input_text = record.input
        ctx.status = record.status
        ctx.failure_reason = record.failure_reason or ""
        ctx.prompt_version = record.prompt_version
        ctx.config_version = record.config_version
        ctx.tools_called = ctx.tools_called or list(record.tools_called)
        ctx.final_output = record.answer or ctx.final_output
    return ctx


def format_report(ctx: ReplayContext, max_value_chars: int = 300) -> str:
    trajectory = " → ".join(ctx.tools_called) if ctx.tools_called else "(none)"
    lines = [
        f"Replay of run {ctx.run_id}",
        f"  state restored : {ctx.restored}",
        f"  input          : {ctx.input_text}",
        f"  status         : {ctx.status} {f'({ctx.failure_reason})' if ctx.failure_reason else ''}",
        f"  prompt version : {ctx.prompt_version or '(unknown)'}",
        f"  config version : {ctx.config_version or '(unknown)'}",
        f"  tool trajectory: {trajectory}",
    ]
    if ctx.intermediate_values:
        lines.append("  intermediate values:")
        for name, value in zip(ctx.tools_called, ctx.intermediate_values, strict=False):
            value = redact(value)
            lines.append(f"    - {name}: {value[:max_value_chars]}{'…' if len(value) > max_value_chars else ''}")
    lines.append(f"  final output   : {redact(ctx.final_output)}")
    return "\n".join(lines)
