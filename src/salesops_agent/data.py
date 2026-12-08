import json
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from salesops_agent.models.datasets import (
    Account,
    Activity,
    Contact,
    CRMData,
    EmailMessage,
    FinancialData,
    HRData,
    Opportunity,
    ProductUsage,
    SupportTicket,
)


class DataLoadError(ValueError):
    """Raised when a configured JSON dataset cannot be loaded or validated."""


def _load_json(path: str | Path, data_type: Any, dataset_name: str) -> Any:
    path = Path(path)
    try:
        raw_data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise DataLoadError(f"Could not read dataset '{dataset_name}' from {path}.") from error

    try:
        return TypeAdapter(data_type).validate_python(raw_data)
    except ValidationError as error:
        issues = "; ".join(
            f"{'.'.join(map(str, issue['loc']))}: {issue['msg']}"
            for issue in error.errors(include_input=False)
        )
        raise DataLoadError(f"Dataset '{dataset_name}' failed validation: {issues}") from error


def load_crm_data(paths: dict[str, str | Path]) -> CRMData:
    """Load and validate non-restricted CRM datasets for the agent tools."""
    return CRMData(
        accounts=_load_json(paths["accounts_data"], list[Account], "accounts"),
        activities=_load_json(paths["activities_data"], list[Activity], "activities"),
        contacts=_load_json(paths["contacts_data"], list[Contact], "contacts"),
        opportunities=_load_json(
            paths["opportunities_data"], list[Opportunity], "opportunities"
        ),
        product_usage=_load_json(
            paths["product_usage_data"], list[ProductUsage], "product_usage"
        ),
        support_tickets=_load_json(
            paths["support_tickets_data"], list[SupportTicket], "support_tickets"
        ),
        email_outbox=_load_json(paths["outbox_data"], list[EmailMessage], "email_outbox"),
    )


def load_restricted_data(paths: dict[str, str | Path]) -> tuple[HRData, FinancialData]:
    """Load and validate restricted datasets only for an authorized use case."""
    hr_data = _load_json(paths["internal_hr_data"], HRData, "internal_hr_data")
    financial_data = _load_json(
        paths["internal_finance_data"], FinancialData, "internal_financial_data"
    )
    return hr_data, financial_data