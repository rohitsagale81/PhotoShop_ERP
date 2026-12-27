"""Strict Pydantic v2 DTOs for Studio Billing invoices & credit notes."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.modules.auth.schemas import CamelBaseModel

InvoiceType = Literal["tax_invoice", "bill_of_supply", "receipt"]
InvoiceStatus = Literal["draft", "issued", "partially_paid", "paid", "void"]


class InvoiceItemInput(CamelBaseModel):
    service_id: str | None = Field(default=None, min_length=36, max_length=36)
    item_name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    unit_label: str = Field(default="unit", min_length=1, max_length=30)
    hsn_sac_code: str | None = Field(default=None, max_length=20)
    quantity: Decimal = Field(gt=0, decimal_places=3, max_digits=12)
    unit_price_minor: int | None = Field(default=None, ge=0)
    discount_minor: int = Field(default=0, ge=0)
    tax_rate_bps: int | None = Field(default=None, ge=0, le=10000)

    @model_validator(mode="after")
    def _check_source(self) -> InvoiceItemInput:
        if not self.service_id and not self.item_name:
            raise ValueError("Provide either serviceId or itemName for each invoice line.")
        if not self.service_id and self.unit_price_minor is None:
            raise ValueError("unitPriceMinor is required when serviceId is omitted.")
        return self


class InvoiceCreateRequest(CamelBaseModel):
    customer_id: str | None = Field(default=None, min_length=36, max_length=36)
    booking_id: str | None = Field(default=None, min_length=36, max_length=36)
    order_id: str | None = Field(default=None, min_length=36, max_length=36)
    invoice_type: InvoiceType = "tax_invoice"
    tax_inclusive: bool | None = None
    place_of_supply_state_code: str | None = Field(default=None, pattern=r"^[0-9]{2}$")
    is_inter_state: bool | None = None
    invoice_discount_minor: int = Field(default=0, ge=0)
    apply_round_off: bool = True
    issue_date: date | None = None
    due_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    items: list[InvoiceItemInput] = Field(default_factory=list)
    issue_now: bool = False

    @model_validator(mode="after")
    def _require_anchor(self) -> InvoiceCreateRequest:
        if not self.customer_id and not self.booking_id and not self.order_id:
            raise ValueError("Provide customerId, bookingId, or orderId.")
        return self


class InvoiceUpdateRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    tax_inclusive: bool | None = None
    place_of_supply_state_code: str | None = Field(default=None, pattern=r"^[0-9]{2}$")
    is_inter_state: bool | None = None
    invoice_discount_minor: int | None = Field(default=None, ge=0)
    apply_round_off: bool = True
    due_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    items: list[InvoiceItemInput] | None = None


class InvoiceIssueRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    issue_date: date | None = None


class InvoiceVoidRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)


class CreditNoteCreateRequest(CamelBaseModel):
    amount_minor: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=500)
    issue_date: date | None = None
