"""Strict Pydantic v2 DTOs for production/print/album orders."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.modules.auth.schemas import CamelBaseModel

OrderStatus = Literal["new", "in_progress", "ready", "delivered", "cancelled"]


class OrderItemInput(CamelBaseModel):
    service_id: str | None = Field(default=None, min_length=36, max_length=36)
    item_name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    hsn_sac_code: str | None = Field(default=None, max_length=20)
    quantity: Decimal = Field(gt=0, decimal_places=3, max_digits=12)
    unit_price_minor: int | None = Field(default=None, ge=0)
    discount_minor: int = Field(default=0, ge=0)
    tax_rate_bps: int | None = Field(default=None, ge=0, le=10000)

    @model_validator(mode="after")
    def _check_source(self) -> OrderItemInput:
        if not self.service_id and not self.item_name:
            raise ValueError("Provide either serviceId or itemName for each order item.")
        if not self.service_id and self.unit_price_minor is None:
            raise ValueError("unitPriceMinor is required when serviceId is omitted.")
        return self


class OrderCreateRequest(CamelBaseModel):
    customer_id: str | None = Field(default=None, min_length=36, max_length=36)
    booking_id: str | None = Field(default=None, min_length=36, max_length=36)
    order_date: date | None = None
    due_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    items: list[OrderItemInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def _require_owner_anchor(self) -> OrderCreateRequest:
        if not self.customer_id and not self.booking_id:
            raise ValueError("Provide customerId (or bookingId to inherit customer).")
        return self


class OrderUpdateRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    due_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    items: list[OrderItemInput] | None = None


class OrderStatusUpdateRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    status: OrderStatus
    reason: str | None = Field(default=None, max_length=500)
