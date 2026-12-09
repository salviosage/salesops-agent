from dataclasses import dataclass


@dataclass
class PolicyDecision:
    requires_approval: bool
    reason: str = ""


def evaluate_action_policy(tool_name: str, approval_tools: list[str]) -> PolicyDecision:
    """Customer-facing actions need a human decision before they run."""
    if tool_name in approval_tools:
        return PolicyDecision(True, f"'{tool_name}' is a customer-facing action and needs approval")
    return PolicyDecision(False)
