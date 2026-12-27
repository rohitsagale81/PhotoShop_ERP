"""Strict Pydantic v2 DTOs for services, packages & print products."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.modules.auth.schemas import CamelBaseModel


class ServiceCreateRequest(CamelBaseModel):
    item_type: Literal["service", "package", "product"]
    name: str = Field(min_length=2, max_length=200)
    code: str | None = Field(default=None, max_length=50)
    category: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    default_price_minor: int = Field(ge=0)
    unit_label: str = Field(default="unit", min_length=1, max_length=30)
    hsn_sac_code: str | None = Field(default=None, max_length=20)
    tax_rate_bps: int = Field(default=0, ge=0, le=10000)
    default_duration_min: int | None = Field(default=None, gt=0)
    is_active: bool = True


class ServiceUpdateRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    item_type: Literal["service", "package", "product"] | None = None
    name: str | None = Field(default=None, min_length=2, max_length=200)
    code: str | None = Field(default=None, max_length=50)
    category: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    default_price_minor: int | None = Field(default=None, ge=0)
    unit_label: str | None = Field(default=None, min_length=1, max_length=30)
    hsn_sac_code: str | None = Field(default=None, max_length=20)
    tax_rate_bps: int | None = Field(default=None, ge=0, le=10000)
    default_duration_min: int | None = Field(default=None, gt=0)
    is_active: bool | None = None


class ServiceToggleActiveRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    is_active: bool
