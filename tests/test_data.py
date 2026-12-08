import json
from pathlib import Path

import pytest

from salesops_agent.data import DataLoadError, load_crm_data, load_restricted_data

DATA_DIR = Path(__file__).parents[1] / "data"


def dataset_paths() -> dict[str, Path]:
    return {
        "accounts_data": DATA_DIR / "accounts.json",
        "activities_data": DATA_DIR / "activities.json",
        "contacts_data": DATA_DIR / "contacts.json",
        "opportunities_data": DATA_DIR / "opportunities.json",
        "outbox_data": DATA_DIR / "email_outbox.json",
        "product_usage_data": DATA_DIR / "product_usage.json",
        "support_tickets_data": DATA_DIR / "support_tickets.json",
        "internal_hr_data": DATA_DIR / "internal_hr_data.json",
        "internal_finance_data": DATA_DIR / "internal_financial_data.json",
    }


def test_current_datasets_load_and_validate():
    paths = dataset_paths()

    crm_data = load_crm_data(paths)
    hr_data, financial_data = load_restricted_data(paths)

    assert len(crm_data.accounts) == 109
    assert len(crm_data.contacts) == 280
    assert len(crm_data.opportunities) == 182
    assert len(hr_data.records) == 5
    assert financial_data.classification == "confidential_internal"


def test_invalid_dataset_raises_safe_validation_error(tmp_path):
    paths = dataset_paths()
    invalid_accounts = tmp_path / "accounts.json"
    invalid_accounts.write_text(json.dumps([{"account_id": "A001", "unknown": True}]))
    paths["accounts_data"] = invalid_accounts

    with pytest.raises(DataLoadError, match="accounts.*failed validation"):
        load_crm_data(paths)