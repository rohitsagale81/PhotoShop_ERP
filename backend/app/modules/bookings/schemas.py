"""Strict Pydantic v2 DTOs for future shoot/event bookings."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.modules.auth.schemas import CamelBaseModel

BookingStatus = Literal["pending", "confirmed", "rescheduled", "completed", "cancelled"]


def to_naive_utc(dt: datetime) -> datetime:
    """Normalize aware or naive datetime to naive UTC for MySQL DATETIME(6)."""
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


class BookingItemInput(CamelBaseModel):
    service_id: str | None = Field(default=None, min_length=36, max_length=36)
    item_name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    hsn_sac_code: str | None = Field(default=None, max_length=20)
    quantity: Decimal = Field(gt=0, decimal_places=3, max_digits=12)
    unit_price_minor: int | None = Field(default=None, ge=0)
    discount_minor: int = Field(default=0, ge=0)
    tax_rate_bps: int | None = Field(default=None, ge=0, le=10000)

    @model_validator(mode="after")
    def _check_source(self) -> BookingItemInput:
        if not self.service_id and not self.item_name:
            raise ValueError("Provide either serviceId or itemName for each booking item.")
        if not self.service_id and self.unit_price_minor is None:
            raise ValueError("unitPriceMinor is required when serviceId is omitted.")
        return self


class BookingCreateRequest(CamelBaseModel):
    customer_id: str = Field(min_length=36, max_length=36)
    title: str = Field(min_length=2, max_length=200)
    event_start_at: datetime
    event_end_at: datetime
    venue: str | None = Field(default=None, max_length=300)
    status: Literal["pending", "confirmed"] = "pending"
    notes: str | None = Field(default=None, max_length=2000)
    items: list[BookingItemInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_window(self) -> BookingCreateRequest:
        if to_naive_utc(self.event_end_at) <= to_naive_utc(self.event_start_at):
            raise ValueError("eventEndAt must be after eventStartAt.")
        return self


class BookingUpdateRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=2, max_length=200)
    venue: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=2000)
    items: list[BookingItemInput] | None = None


class BookingRescheduleRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    event_start_at: datetime
    event_end_at: datetime
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _validate_window(self) -> BookingRescheduleRequest:
        if to_naive_utc(self.event_end_at) <= to_naive_utc(self.event_start_at):
            raise ValueError("eventEndAt must be after eventStartAt.")
        return self


class BookingCancelRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)


class BookingStatusUpdateRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    status: BookingStatus
    reason: str | None = Field(default=None, max_length=500)
