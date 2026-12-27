"""Strict Pydantic v2 DTOs for Studio Billing customer payments & refunds."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import Field, model_validator

from app.modules.auth.schemas import CamelBaseModel

PaymentMode = Literal["cash", "upi", "card", "bank_transfer", "cheque", "other"]
PaymentType = Literal["payment", "advance", "refund", "reversal"]


def to_naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


class PaymentCreateRequest(CamelBaseModel):
    customer_id: str | None = Field(default=None, min_length=36, max_length=36)
    invoice_id: str | None = Field(default=None, min_length=36, max_length=36)
    booking_id: str | None = Field(default=None, min_length=36, max_length=36)
    order_id: str | None = Field(default=None, min_length=36, max_length=36)
    payment_type: Literal["payment", "advance"] | None = None
    mode: PaymentMode
    amount_minor: int = Field(gt=0)
    reference_number: str | None = Field(default=None, max_length=120)
    received_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _require_anchor(self) -> PaymentCreateRequest:
        if not any([self.customer_id, self.invoice_id, self.booking_id, self.order_id]):
            raise ValueError("Provide customerId, invoiceId, bookingId, or orderId.")
        return self


class PaymentRefundRequest(CamelBaseModel):
    amount_minor: int = Field(gt=0)
    mode: PaymentMode | None = None
    reason: str = Field(min_length=3, max_length=500)
    reference_number: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
