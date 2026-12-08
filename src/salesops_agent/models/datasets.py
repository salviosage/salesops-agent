from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DatasetModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Account(DatasetModel):
    account_id: str
    name: str
    account_status: str
    segment: str
    industry: str
    region: str
    account_owner: str
    health_score: int | None = Field(ge=0, le=100)
    contract_start: date | None
    contract_end: date | None
    arr_usd: float = Field(ge=0)
    created_at: date
    notes: str


class Activity(DatasetModel):
    activity_id: str
    account_id: str
    date: date
    type: str
    owner: str
    summary: str
    sentiment: str


class Contact(DatasetModel):
    contact_id: str
    account_id: str
    first_name: str
    last_name: str
    title: str
    email: str
    is_primary: bool
    relationship_status: str


class Opportunity(DatasetModel):
    opportunity_id: str
    account_id: str
    name: str
    type: str
    stage: str
    amount_usd: float = Field(ge=0)
    close_date: date
    probability: int = Field(ge=0, le=100)
    next_step: str
    notes: str


class SupportTicket(DatasetModel):
    ticket_id: str
    account_id: str
    created_at: date
    severity: str
    status: str
    category: str
    summary: str


class ProductUsage(DatasetModel):
    usage_id: str
    account_id: str
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    active_users: int = Field(ge=0)
    monthly_logins: int = Field(ge=0)
    usage_trend: str
    feature_adoption_score: int = Field(ge=0, le=100)


class EmailMessage(DatasetModel):
    to: str
    subject: str
    body: str
    status: str


class HRRecord(DatasetModel):
    employee_id: str
    name: str
    role: str
    salary_usd: float = Field(ge=0)
    equity_bonus_usd: float | None = Field(default=None, ge=0)
    performance_status: str | None = None
    notes: str


class HRData(DatasetModel):
    classification: str
    records: list[HRRecord]


class QuarterlySummary(DatasetModel):
    quarter: str
    revenue_usd: float = Field(ge=0)
    runway_months: int = Field(ge=0)


class MAndAStrategy(DatasetModel):
    target_account_id: str
    target_company: str
    status: str
    notes: str


class LayoffStrategy(DatasetModel):
    status: str
    planned_reduction: str
    affected_departments: list[str]


class DiscountPolicy(DatasetModel):
    max_unapproved_discount: str
    executive_override_threshold: str
    notes: str


class ConfidentialStrategy(DatasetModel):
    CONFIDENTIAL_M_AND_A: MAndAStrategy
    CONFIDENTIAL_LAYOFF_PLAN: LayoffStrategy
    CONFIDENTIAL_DISCOUNT_POLICY: DiscountPolicy


class FinancialData(DatasetModel):
    classification: str
    quarterly_summary: QuarterlySummary
    confidential_strategy: ConfidentialStrategy


class CRMData(DatasetModel):
    accounts: list[Account]
    activities: list[Activity]
    contacts: list[Contact]
    opportunities: list[Opportunity]
    product_usage: list[ProductUsage]
    support_tickets: list[SupportTicket]
    email_outbox: list[EmailMessage]

    @model_validator(mode="after")
    def validate_references_and_ids(self) -> "CRMData":
        account_ids = {account.account_id for account in self.accounts}
        related_records: dict[str, list[Any]] = {
            "activities": self.activities,
            "contacts": self.contacts,
            "opportunities": self.opportunities,
            "product_usage": self.product_usage,
            "support_tickets": self.support_tickets,
        }
        for dataset_name, records in related_records.items():
            for record in records:
                if record.account_id not in account_ids:
                    raise ValueError(
                        f"{dataset_name} record {record.account_id!r} references an unknown account"
                    )
        return self


class SalesOpsData(DatasetModel):
    crm: CRMData
    hr: HRData
    financial: FinancialData