"""Strict Pydantic v2 DTOs for authentication endpoints (extra='forbid', camelCase JSON)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field
from pydantic.alias_generators import to_camel


class CamelBaseModel(BaseModel):
    """Shared strict DTO base: forbids unexpected fields (blocks tenant_id/role mass-assign)."""

    model_config = ConfigDict(
        extra="forbid",
        alias_generator=to_camel,
        populate_by_name=True,
        str_strip_whitespace=True,
    )


class StudioRegisterRequest(CamelBaseModel):
    """Studio Owner registration request payload (creates pending approval queue item)."""

    studio_name: str = Field(min_length=2, max_length=200)
    owner_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    phone_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$")
    city: str | None = Field(default=None, max_length=100)
    password: str = Field(min_length=10, max_length=128)
    requested_plan_code: Literal["basic", "advanced", "premium"] = "basic"
    billing_cycle: Literal["monthly", "yearly"] = "monthly"
    notes: str | None = Field(default=None, max_length=1000)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    country_code: str = Field(default="IN", min_length=2, max_length=2)


class RegistrationSubmittedData(CamelBaseModel):
    """HTTP 202 response for approval-gated studio signup requests (no tokens issued)."""

    request_id: str
    status: str = "pending"
    studio_name: str
    email: str
    requested_plan_code: str
    billing_cycle: str
    message: str


class LoginRequest(CamelBaseModel):
    """Email + password login payload shared by studio owner and super admin endpoints."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponseData(CamelBaseModel):
    """Access token response payload (refresh token travels solely via HttpOnly cookie)."""

    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    role: str
    user: dict[str, Any]
    tenant: dict[str, Any] | None = None
    subscription: dict[str, Any] | None = None


class MeResponseData(CamelBaseModel):
    """Authenticated owner profile, tenant summary, and effective entitlements (UX only)."""

    user_id: str
    full_name: str
    email: str
    role: str
    tenant_id: str
    subscription_status: str
    plan_code: str
    plan_name: str
    trial_ends_at: datetime | None = None
    current_period_end: datetime | None = None
    grace_ends_at: datetime | None = None
    entitlements: dict[str, bool | int | str]
