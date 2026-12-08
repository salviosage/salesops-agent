from langchain.agents import create_agent

from salesops_agent.config import AppConfig, load_prompt
from salesops_agent.data import load_crm_data
from salesops_agent.guardrails import make_guardrails
from salesops_agent.llm import make_chat_model
from salesops_agent.tools import make_tools


def build_agent(cfg: AppConfig, model=None, checkpointer=None):
    prompt = load_prompt(cfg.prompt.path)
    crm = load_crm_data(cfg.paths)
    return create_agent(
        model=model or make_chat_model(cfg),
        tools=make_tools(crm, cfg.paths["outbox_data"]),
        system_prompt=prompt.text,
        middleware=make_guardrails(),
        checkpointer=checkpointer,
    )
