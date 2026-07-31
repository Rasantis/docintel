"""Document schemas.

Adding a new document type means adding a Pydantic model here and registering it
in DOCUMENT_TYPES — the extraction pipeline, the confidence gate, the reviewer
queue and the eval harness all pick it up without changes. That is the whole
point of the design: the schema is the contract, everything else is generic.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Box(BaseModel):
    """Where a value was found, normalised 0-1 so it survives any render scale."""

    page: int = 0
    x: float
    y: float
    w: float
    h: float


class Field_(BaseModel):
    """A single extracted value, with the evidence and the model's confidence."""

    value: str | None = None
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    box: Box | None = None
    source_text: str | None = None

    @property
    def needs_review(self) -> bool:
        return self.confidence < 0.85


class LineItem(BaseModel):
    description: Field_
    quantity: Field_
    unit_price: Field_
    total: Field_


class Invoice(BaseModel):
    """Accounts-payable invoice — the highest-volume document type in enterprise
    document AI, and the reason most teams start an extraction pipeline at all."""

    document_type: Literal["invoice"] = "invoice"
    invoice_number: Field_
    issue_date: Field_
    due_date: Field_
    vendor_name: Field_
    vendor_tax_id: Field_
    bill_to: Field_
    subtotal: Field_
    tax: Field_
    total_amount: Field_
    currency: Field_
    line_items: list[LineItem] = []


class Paystub(BaseModel):
    """Payslip — the core income-verification document in lending. Every field
    here feeds an underwriting decision, which is why the confidence gate matters
    more than raw accuracy: a wrong gross pay is worse than a flagged one."""

    document_type: Literal["paystub"] = "paystub"
    employee_name: Field_
    employer_name: Field_
    pay_period_start: Field_
    pay_period_end: Field_
    pay_date: Field_
    gross_pay: Field_
    net_pay: Field_
    federal_tax: Field_
    ytd_gross: Field_


DOCUMENT_TYPES: dict[str, type[BaseModel]] = {
    "invoice": Invoice,
    "paystub": Paystub,
}


def field_names(doc_type: str) -> list[str]:
    """Scalar fields the model has to fill for a given document type."""
    model = DOCUMENT_TYPES[doc_type]
    return [
        name
        for name, f in model.model_fields.items()
        if name not in ("document_type", "line_items")
    ]


class ExtractionResult(BaseModel):
    document_id: str
    document_type: str
    fields: dict[str, Field_]
    line_items: list[LineItem] = []
    # observability — the numbers the Ops panel reads
    model: str = ""
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    pages: int = 1

    @property
    def review_queue(self) -> list[str]:
        return [name for name, f in self.fields.items() if f.needs_review]

    @field_validator("fields")
    @classmethod
    def _no_empty(cls, v: dict[str, Field_]) -> dict[str, Field_]:
        return v or {}
