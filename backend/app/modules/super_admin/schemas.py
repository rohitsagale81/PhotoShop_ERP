"""Strict Pydantic v2 DTOs for Super Admin control-plane operations."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from app.modules.auth.schemas import CamelBaseModel


class TenantSuspendRequest(CamelBaseModel):
    reason: str = Field(min_length=5, max_length=500)


class TenantReactivateRequest(CamelBaseModel):
    reason: str = Field(min_length=5, max_length=500)
    restore_subscription_status: Literal["trialing", "active", "grace_period"] | None = None


class PlanEntitlementInput(CamelBaseModel):
    feature_key: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9_]+$")
    value_type: Literal["boolean", "integer_limit", "text"]
    bool_value: bool | None = None
    int_value: int | None = None
    text_value: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _validate_value_matches(self) -> PlanEntitlementInput:
        if self.value_type == "boolean" and self.bool_value is None:
            raise ValueError("boolValue is required when valueType is 'boolean'.")
        if self.value_type == "integer_limit" and self.int_value is None:
            raise ValueError("intValue is required when valueType is 'integer_limit'.")
        if self.value_type == "text" and self.text_value is None:
            raise ValueError("textValue is required when valueType is 'text'.")
        return self


class PlanCreateRequest(CamelBaseModel):
    code: Literal["basic", "advanced", "premium"]
    name: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    billing_interval: Literal["monthly", "yearly"]
    plan_version: int = Field(default=1, ge=1)
    price_minor: int = Field(ge=0)
    tax_rate_bps: int = Field(default=1800, ge=0, le=10000)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    is_public: bool = True
    is_active: bool = True
    sort_order: int = 0
    entitlements: list[PlanEntitlementInput] = Field(default_factory=list)


class PlanUpdateRequest(CamelBaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    price_minor: int | None = Field(default=None, ge=0)
    tax_rate_bps: int | None = Field(default=None, ge=0, le=10000)
    is_public: bool | None = None
    is_active: bool | None = None
    sort_order: int | None = None
    entitlements: list[PlanEntitlementInput] | None = None


class ManualSubscriptionActivateRequest(CamelBaseModel):
    """Manual bank-transfer / NEFT / IMPS / UPI SaaS subscription activation or renewal."""

    tenant_id: str = Field(min_length=36, max_length=36)
    plan_id: str = Field(min_length=36, max_length=36)
    period_days: int | None = Field(default=None, ge=1, le=730)
    payment_mode: Literal[
        "bank_transfer", "neft", "imps", "upi", "card", "netbanking"
    ] = "bank_transfer"
    amount_minor: int | None = Field(default=None, gt=0)
    discount_minor: int = Field(default=0, ge=0)
    is_inter_state: bool = True
    reference_number: str = Field(min_length=3, max_length=120)
    paid_at: datetime | None = None
    existing_invoice_id: str | None = Field(default=None, min_length=36, max_length=36)
    entitlement_overrides: dict[str, Any] | None = None
    override_reason: str | None = Field(default=None, max_length=500)
    override_expires_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _validate_override_fields(self) -> ManualSubscriptionActivateRequest:
        if self.entitlement_overrides is not None:
            if not self.override_reason or self.override_expires_at is None:
                raise ValueError(
                    "overrideReason and overrideExpiresAt are required with entitlementOverrides."
                )
        return self


class SubscriptionExtendRequest(CamelBaseModel):
    days: int = Field(ge=1, le=365)
    target_status: Literal["trialing", "active", "grace_period"] = "active"
    reason: str = Field(min_length=5, max_length=500)


class SignupRequestApproveRequest(CamelBaseModel):
    plan_code_override: Literal["basic", "advanced", "premium"] | None = None
    billing_cycle_override: Literal["monthly", "yearly"] | None = None
    trial_days: int | None = Field(default=None, ge=1, le=90)


class SignupRequestRejectRequest(CamelBaseModel):
    reason: str = Field(min_length=3, max_length=500)
