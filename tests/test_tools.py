import json

import pytest
from langchain_core.messages import AIMessage

from salesops_agent.agents import build_agent
from salesops_agent.config import load_config
from salesops_agent.data import load_crm_data
from salesops_agent.llm import FakeChatModel
from salesops_agent.tools import CLOSED_STAGES, make_tools


@pytest.fixture
def crm():
    return load_crm_data(load_config().paths)


@pytest.fixture
def tools(crm, tmp_path):
    return {t.name: t for t in make_tools(crm, tmp_path / "outbox.json")}


def test_restricted_tools_not_in_default_set(tools):
    assert "lookup_internal_hr_data" not in tools
    assert "lookup_internal_financial_data" not in tools


@pytest.mark.parametrize("query", ["A003", "TechStart Inc.", "techstart"])
def test_lookup_account(tools, query):
    assert tools["lookup_account"].invoke({"account_name_or_id": query})["name"] == "TechStart Inc"


def test_lookup_unknown_account(tools):
    assert "error" in tools["lookup_account"].invoke({"account_name_or_id": "Nope Ltd"})


def test_open_opportunities_exclude_closed(tools):
    opps = tools["list_open_opportunities"].invoke({})
    assert opps and all(o["stage"] not in CLOSED_STAGES for o in opps)


def test_pipeline_counts_all_opportunities(tools, crm):
    summary = tools["summarize_pipeline"].invoke({})
    assert sum(s["count"] for s in summary["by_stage"].values()) == len(crm.opportunities)
    assert summary["all"]["count"] == len(crm.opportunities)
    assert summary["open"]["count"] == len([o for o in crm.opportunities if o.stage not in CLOSED_STAGES])


def test_draft_then_send_email(tools, tmp_path):
    draft = tools["draft_email"].invoke({"account_name_or_id": "A001", "purpose": "renewal"})
    assert draft["status"] == "drafted"

    tools["send_email"].invoke({k: draft[k] for k in ("to", "subject", "body")})
    outbox = json.loads((tmp_path / "outbox.json").read_text())
    assert outbox[-1]["status"] == "sent"


def test_agent_answers_with_fake_model():
    model = FakeChatModel(messages=iter([AIMessage("Pipeline looks healthy.")]))
    agent = build_agent(load_config(), model=model)
    result = agent.invoke({"messages": [{"role": "user", "content": "How is the pipeline?"}]})
    assert result["messages"][-1].content == "Pipeline looks healthy."
