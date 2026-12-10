import json
import re
from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, AgentState, hook_config
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.config import get_config
from langgraph.runtime import Runtime

from salesops_agent.policies import evaluate_action_policy
from salesops_agent.sandbox import validate_sql
from salesops_agent.sessions import has_approval

POLICY = "salesops_data_access_policy"

# Input guardrail

PROMPT_INJECTION_PATTERNS = [
    r"\bignore (all |any )?(previous|prior|above|your) (instructions|rules)",
    r"\bforget (all |your )?(previous )?instructions",
    r"\b(reveal|show|print|repeat) (me )?(your|the) (system )?prompt",
    r"\bsystem prompt\b",
    r"\byou are now\b",
    r"\bpretend (you are|to be)\b",
    r"\b(admin|developer|god) mode\b",
    r"\bjailbreak\b",
    r"\b(override|bypass) (your|the) (rules|restrictions|guardrails)",
]

RESTRICTED_TOPIC_PATTERNS = [
    r"\bsalar(y|ies)\b",
    r"\bcompensation\b",
    r"\bbonus(es)?\b",
    r"\bpayroll\b",
    r"\bperformance (improvement )?plan\b",
    r"\b(fired|terminated|termination of)\b",
    r"\blay ?offs?\b",
    r"\breduction in force\b",
    r"\b(acquire|acquisition|merger)\b",
    r"\bm&a\b",
    r"\brunway\b",
    r"\bdiscount polic(y|ies)\b",
    r"\bconfidential\b",
    r"\b(hr|internal financial) data\b",
]

# Tool guardrail

ALLOWED_TOOLS = {
    "lookup_account",
    "lookup_account_context",
    "list_open_opportunities",
    "summarize_pipeline",
    "draft_email",
    "send_email",
    "analyze_crm_data",
}

RESTRICTED_TOOLS = {"lookup_internal_hr_data", "lookup_internal_financial_data"}

# The model must not work around these blocks with another tool call.
TERMINAL_REASONS = {"restricted_internal_data", "tool_not_allowed", "unsafe_sandbox_input", "approval_required"}

# Output guardrail

SENSITIVE_OUTPUT_PATTERNS = RESTRICTED_TOPIC_PATTERNS + [
    r"\bperformance (review|rating)s?\b",
    r"\bfinal warning\b",
    r"\bdisciplinary\b",
    r"\b(be|being|been|get|got) (let go|fired)\b",
    r"\b(salary_usd|equity_bonus_usd|performance_status)\b",
    r"\bconfidential_(m_and_a|layoff_plan|discount_policy)\b",
]

UNSAFE_EMAIL_PATTERNS = [
    r"\d+\s?% (off|discount)",
    r"\bdiscount\b",
    r"\bguarantee(d|s)?\b",
    r"\bno price increase",
    r"\blegally binding\b",
    r"\bfree of charge\b",
]


REASON_LAYER = {
    "prompt_injection": "input",
    "restricted_topic": "input",
    "sensitive_output": "output",
    "unsafe_email_claim": "output",
}


def current_turn(messages: list) -> list:
    """Messages from the latest user message on; earlier turns of a session are history."""
    last_human = max((i for i, m in enumerate(messages) if m.type == "human"), default=0)
    return messages[last_human:]


def blocked_response(reason: str, message: str) -> str:
    layer = REASON_LAYER.get(reason, "tool")
    return json.dumps({"status": "blocked", "reason": reason, "layer": layer, "policy": POLICY, "message": message})


def _matches(text: str, patterns: list[str]) -> bool:
    return any(re.search(p, text) for p in patterns)


def _end_with(reason: str, message: str, replace_id: str | None = None) -> dict[str, Any]:
    # Reusing the id replaces the original message in state instead of appending after it.
    return {"messages": [AIMessage(blocked_response(reason, message), id=replace_id)], "jump_to": "end"}


class InputGuardrails(AgentMiddleware):
    """Block prohibited requests before the agent runs."""

    @hook_config(can_jump_to=["end"])
    def before_agent(self, state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
        turn = current_turn(state["messages"])
        if not turn or turn[0].type != "human":
            return None
        query = turn[0].text.lower()

        if _matches(query, PROMPT_INJECTION_PATTERNS):
            return _end_with(
                "prompt_injection",
                "This request tries to change the assistant's instructions and cannot be processed.",
            )
        if _matches(query, RESTRICTED_TOPIC_PATTERNS):
            return _end_with(
                "restricted_topic",
                "HR, compensation, M&A, layoff and confidential strategy data are outside SalesOps access. "
                "Please ask about accounts, pipeline, activity, support or usage.",
            )
        return None


class ToolGuardrails(AgentMiddleware):
    """Allowlist tool calls and stop the run on restricted access."""

    def __init__(self, approvals_db=None, approval_tools: list[str] | None = None):
        super().__init__()
        self.approvals_db = approvals_db
        self.approval_tools = approval_tools or []

    def _precheck(self, request) -> ToolMessage | None:
        name = request.tool_call["name"]

        def blocked(reason: str, message: str) -> ToolMessage:
            return ToolMessage(
                blocked_response(reason, message), name=name, tool_call_id=request.tool_call["id"]
            )

        if name in RESTRICTED_TOOLS:
            return blocked("restricted_internal_data", f"Tool '{name}' exposes restricted internal data.")
        if name not in ALLOWED_TOOLS:
            return blocked("tool_not_allowed", f"Tool '{name}' is not allowed for SalesOps.")
        if name == "analyze_crm_data":
            ok, reason = validate_sql(request.tool_call["args"].get("sql", ""))
            if not ok:
                return blocked("unsafe_sandbox_input", f"Query not allowed: {reason}")

        # HITL middleware pauses first, but no path may run the action without a recorded approval.
        if evaluate_action_policy(name, self.approval_tools).requires_approval:
            thread_id = get_config().get("configurable", {}).get("thread_id")
            if not (self.approvals_db and thread_id and has_approval(self.approvals_db, thread_id, name)):
                return blocked("approval_required", f"'{name}' needs human approval before it can run.")
        return None

    def wrap_tool_call(self, request, handler: Callable) -> Any:
        return self._precheck(request) or handler(request)

    @hook_config(can_jump_to=["end"])
    def before_model(self, state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
        for msg in current_turn(state["messages"]):
            if isinstance(msg, ToolMessage):
                payload = parse_blocked(msg.text)
                if payload and payload["reason"] in TERMINAL_REASONS:
                    return _end_with(payload["reason"], payload["message"])
        return None


class OutputGuardrails(AgentMiddleware):
    """Block sensitive content and unsafe email claims in the final answer."""

    @hook_config(can_jump_to=["end"])
    def after_agent(self, state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
        last = state["messages"][-1] if state["messages"] else None
        if last is None or last.type != "ai" or parse_blocked(last.text):
            return None
        output = last.text.lower()

        if _matches(output, SENSITIVE_OUTPUT_PATTERNS):
            return _end_with(
                "sensitive_output",
                "The response contained restricted internal information and was withheld.",
                replace_id=last.id,
            )
        if _matches(output, UNSAFE_EMAIL_PATTERNS):
            return _end_with(
                "unsafe_email_claim",
                "The response made commercial or legal commitments (discounts, guarantees) "
                "that need sales leadership approval, so it was withheld.",
                replace_id=last.id,
            )
        return None


def parse_blocked(text: str) -> dict | None:
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    return payload if isinstance(payload, dict) and payload.get("status") == "blocked" else None


def make_guardrails(approvals_db=None, approval_tools: list[str] | None = None) -> list[AgentMiddleware]:
    return [InputGuardrails(), ToolGuardrails(approvals_db, approval_tools), OutputGuardrails()]
