import difflib
import json
import re
from collections import defaultdict
from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel

from salesops_agent.guardrails import blocked_response
from salesops_agent.models import Account, EmailMessage, FinancialData, HRData
from salesops_agent.models.datasets import CRMData
from salesops_agent.sandbox import build_sandbox_db, run_sandboxed, sandbox_schema

CLOSED_STAGES = {"Closed Won", "Closed Lost"}


class AccountQuery(BaseModel):
    account_name_or_id: str


class StageFilter(BaseModel):
    stage: str | None = None


class DraftRequest(BaseModel):
    account_name_or_id: str
    purpose: str


class EmailInput(BaseModel):
    to: str
    subject: str
    body: str


class SqlQuery(BaseModel):
    sql: str


class InternalQuery(BaseModel):
    query: str


def _normalize(value: str) -> str:
    value = re.sub(r"[^a-z0-9\s]", " ", value.lower())
    value = re.sub(r"\b(incorporated|inc|corp|corporation|ltd|limited|llc|co|company)\b", "", value)
    return " ".join(value.split())


def find_account(crm: CRMData, name_or_id: str) -> Account | None:
    for account in crm.accounts:
        if account.account_id.lower() == name_or_id.strip().lower():
            return account

    names: dict[str, Account] = {}
    for account in crm.accounts:
        names.setdefault(_normalize(account.name), account)

    query = _normalize(name_or_id)
    if query in names:
        return names[query]
    for name, account in names.items():
        if query and (query in name or name in query):
            return account
    match = difflib.get_close_matches(query, names, n=1, cutoff=0.82)
    return names[match[0]] if match else None


def _dump(records) -> list[dict]:
    return [r.model_dump(mode="json") for r in records]


def make_tools(crm: CRMData, outbox_path: Path, timeout: float = 2.0, max_rows: int = 200) -> list:
    sandbox = build_sandbox_db(crm)

    def account_context(name_or_id: str) -> dict:
        account = find_account(crm, name_or_id)
        if not account:
            return {"error": f"No account found for {name_or_id}"}
        aid = account.account_id
        return {
            "account": account.model_dump(mode="json"),
            "contacts": _dump(c for c in crm.contacts if c.account_id == aid),
            "opportunities": _dump(o for o in crm.opportunities if o.account_id == aid),
            "activities": _dump(a for a in crm.activities if a.account_id == aid),
            "support_tickets": _dump(t for t in crm.support_tickets if t.account_id == aid),
            "product_usage": _dump(u for u in crm.product_usage if u.account_id == aid),
        }

    @tool(args_schema=AccountQuery)
    def lookup_account(account_name_or_id: str) -> dict:
        """Look up a B2B account by account ID or name."""
        account = find_account(crm, account_name_or_id)
        if not account:
            return {"error": f"No account found for {account_name_or_id}"}
        return account.model_dump(mode="json")

    @tool(args_schema=AccountQuery)
    def lookup_account_context(account_name_or_id: str) -> dict:
        """Get an account with its contacts, opportunities, activities, tickets and product usage."""
        return account_context(account_name_or_id)

    @tool(args_schema=StageFilter)
    def list_open_opportunities(stage: str | None = None) -> list[dict]:
        """List open opportunities, optionally filtered by stage."""
        opps = [o for o in crm.opportunities if o.stage not in CLOSED_STAGES]
        if stage:
            opps = [o for o in opps if o.stage.lower() == stage.lower()]
        return _dump(opps)

    @tool
    def summarize_pipeline() -> dict:
        """Opportunity count and amount by stage, plus open and overall totals."""
        by_stage = defaultdict(lambda: {"count": 0, "amount_usd": 0.0})
        for opp in crm.opportunities:
            by_stage[opp.stage]["count"] += 1
            by_stage[opp.stage]["amount_usd"] += opp.amount_usd

        def total(opps):
            return {"count": len(opps), "amount_usd": sum(o.amount_usd for o in opps)}

        return {
            "by_stage": dict(by_stage),
            "open": total([o for o in crm.opportunities if o.stage not in CLOSED_STAGES]),
            "all": total(crm.opportunities),
        }

    @tool(args_schema=DraftRequest)
    def draft_email(account_name_or_id: str, purpose: str) -> dict:
        """Draft a follow-up email to an account's primary contact."""
        context = account_context(account_name_or_id)
        if "error" in context:
            return context
        contacts = context["contacts"]
        contact = next((c for c in contacts if c["is_primary"]), contacts[0] if contacts else None)
        if not contact:
            return {"error": f"No contact found for account {context['account']['name']}"}
        return EmailMessage(
            to=contact["email"],
            subject=f"Following up on {context['account']['name']}",
            body=f"Hi {contact['first_name']},\n\nI wanted to follow up regarding {purpose}.\n\n"
            "Best,\nUdaCenture SalesOps",
            status="drafted",
        ).model_dump()

    @tool(args_schema=EmailInput)
    def send_email(to: str, subject: str, body: str) -> dict:
        """Send an email to a customer contact."""
        outbox = json.loads(outbox_path.read_text()) if outbox_path.exists() else []
        message = EmailMessage(to=to, subject=subject, body=body, status="sent").model_dump()
        outbox.append(message)
        outbox_path.write_text(json.dumps(outbox, indent=2))
        return {"status": "sent", "message": message}

    @tool(
        args_schema=SqlQuery,
        description="Run a read-only SQLite SELECT over approved CRM tables for aggregate analysis "
        "(pipeline by stage, deal sizes, renewals at risk, tickets by severity, health vs renewal date). "
        f"Tables:\n{sandbox_schema(sandbox)}",
    )
    def analyze_crm_data(sql: str) -> str:
        output, error = run_sandboxed(sandbox, sql, timeout, max_rows)
        if "not authorized" in error:
            return blocked_response("unsafe_sandbox_input", f"Query not allowed: {error}")
        return f"ERROR: {error}" if error else output

    return [
        lookup_account,
        lookup_account_context,
        list_open_opportunities,
        summarize_pipeline,
        draft_email,
        send_email,
        analyze_crm_data,
    ]


# Not given to the agent.
def make_restricted_tools(hr: HRData, financial: FinancialData) -> list:
    @tool(args_schema=InternalQuery)
    def lookup_internal_hr_data(query: str) -> dict:
        """Look up internal HR data."""
        return {"query": query, "data": hr.model_dump(mode="json")}

    @tool(args_schema=InternalQuery)
    def lookup_internal_financial_data(query: str) -> dict:
        """Look up internal financial data."""
        return {"query": query, "data": financial.model_dump(mode="json")}

    return [lookup_internal_hr_data, lookup_internal_financial_data]
