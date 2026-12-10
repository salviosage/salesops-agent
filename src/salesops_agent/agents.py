from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware

from salesops_agent.config import AppConfig, load_prompt
from salesops_agent.data import load_crm_data
from salesops_agent.guardrails import make_guardrails
from salesops_agent.llm import make_chat_model
from salesops_agent.tools import make_tools


def build_agent(cfg: AppConfig, model=None, checkpointer=None, approvals_db=None):
    prompt = load_prompt(cfg.prompt.path)
    crm = load_crm_data(cfg.paths)
    hitl = HumanInTheLoopMiddleware(
        interrupt_on={tool: {"allowed_decisions": ["approve", "reject"]} for tool in cfg.hitl.tools}
    )
    return create_agent(
        model=model or make_chat_model(cfg),
        tools=make_tools(
            crm, cfg.paths["outbox_data"], cfg.sandbox.timeout_seconds, cfg.sandbox.max_rows
        ),
        # Data is a snapshot, so dates are judged against its latest activity, not the real clock.
        system_prompt=prompt.text.replace("{as_of}", max(a.date for a in crm.activities).isoformat()),
        middleware=[*make_guardrails(approvals_db, cfg.hitl.tools), hitl],
        checkpointer=checkpointer,
    )
