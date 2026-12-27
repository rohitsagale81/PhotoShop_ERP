"""Strict Pydantic v2 DTOs for CRM-lite customers."""

from __future__ import annotations

import re

from pydantic import Field, field_validator

from app.modules.auth.schemas import CamelBaseModel

_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
_STATE_CODE_RE = re.compile(r"^[0-9]{2}$")


class CustomerCreateRequest(CamelBaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    phone_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$")
    alt_phone_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$")
    email: str | None = Field(default=None, max_length=255)
    address_line1: str | None = Field(default=None, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    state_name: str | None = Field(default=None, max_length=100)
    state_code: str | None = Field(default=None, max_length=4)
    postal_code: str | None = Field(default=None, max_length=20)
    gstin: str | None = Field(default=None, max_length=20)
    source_note: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("email")
    @classmethod
    def _norm_email(cls, value: str | None) -> str | None:
        if not value:
            return None
        cleaned = value.strip().lower()
        if "@" not in cleaned:
            raise ValueError("Invalid email address.")
        return cleaned

    @field_validator("gstin")
    @classmethod
    def _check_gstin(cls, value: str | None) -> str | None:
        if not value:
            return None
        norm = value.strip().upper()
        if not _GSTIN_RE.match(norm):
            raise ValueError("Invalid Indian GSTIN format.")
        return norm

    @field_validator("state_code")
    @classmethod
    def _check_state_code(cls, value: str | None) -> str | None:
        if not value:
            return None
        norm = value.strip()
        if not _STATE_CODE_RE.match(norm):
            raise ValueError("stateCode must be a 2-digit GST state code.")
        return norm


class CustomerUpdateRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$")
    alt_phone_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$")
    email: str | None = Field(default=None, max_length=255)
    address_line1: str | None = Field(default=None, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    state_name: str | None = Field(default=None, max_length=100)
    state_code: str | None = Field(default=None, max_length=4)
    postal_code: str | None = Field(default=None, max_length=20)
    gstin: str | None = Field(default=None, max_length=20)
    source_note: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("email")
    @classmethod
    def _norm_email(cls, value: str | None) -> str | None:
        if not value:
            return None
        cleaned = value.strip().lower()
        if "@" not in cleaned:
            raise ValueError("Invalid email address.")
        return cleaned

    @field_validator("gstin")
    @classmethod
    def _check_gstin(cls, value: str | None) -> str | None:
        if not value:
            return None
        norm = value.strip().upper()
        if not _GSTIN_RE.match(norm):
            raise ValueError("Invalid Indian GSTIN format.")
        return norm

    @field_validator("state_code")
    @classmethod
    def _check_state_code(cls, value: str | None) -> str | None:
        if not value:
            return None
        norm = value.strip()
        if not _STATE_CODE_RE.match(norm):
            raise ValueError("stateCode must be a 2-digit GST state code.")
        return norm
