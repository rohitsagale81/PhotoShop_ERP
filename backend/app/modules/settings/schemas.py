"""Strict Pydantic v2 DTOs for Studio Settings (extra='forbid', India GST/FY validation)."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from app.modules.auth.schemas import CamelBaseModel

_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
_STATE_CODE_RE = re.compile(r"^[0-9]{2}$")
_IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_UPI_RE = re.compile(r"^[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z]{2,32}$")
_PREFIX_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,14}$")

ALLOWED_IMAGE_MIME_TO_EXT: dict[str, set[str]] = {
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/webp": {".webp"},
}
MAX_LOGO_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_QR_BYTES = 1 * 1024 * 1024  # 1 MB


class StudioSettingsUpdateRequest(CamelBaseModel):
    """Partial update schema for tenant_settings (blocks tenant_id/object_key mass-assign)."""

    expected_version: int | None = Field(default=None, ge=1)
    studio_legal_name: str | None = Field(default=None, min_length=2, max_length=200)
    studio_display_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$")
    email: str | None = Field(default=None, max_length=255)
    address_line1: str | None = Field(default=None, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    state_name: str | None = Field(default=None, max_length=100)
    state_code: str | None = Field(default=None, max_length=4)
    postal_code: str | None = Field(default=None, max_length=20)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    gst_enabled: bool | None = None
    gstin: str | None = Field(default=None, max_length=20)
    tax_label: str | None = Field(default=None, min_length=1, max_length=20)
    tax_inclusive_default: bool | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    timezone: str | None = Field(default=None, max_length=64)
    fy_start_month: int | None = Field(default=None, ge=1, le=12)
    invoice_prefix: str | None = Field(default=None, max_length=20)
    credit_note_prefix: str | None = Field(default=None, max_length=20)
    receipt_prefix: str | None = Field(default=None, max_length=20)
    booking_prefix: str | None = Field(default=None, max_length=20)
    order_prefix: str | None = Field(default=None, max_length=20)
    default_print_format: Literal["a4", "thermal80", "thermal58"] | None = None
    invoice_terms: str | None = Field(default=None, max_length=2000)
    invoice_footer_note: str | None = Field(default=None, max_length=500)
    thermal_footer_note: str | None = Field(default=None, max_length=255)
    bank_name: str | None = Field(default=None, max_length=150)
    bank_account_name: str | None = Field(default=None, max_length=150)
    bank_account_masked: str | None = Field(default=None, max_length=40)
    bank_ifsc: str | None = Field(default=None, max_length=20)
    upi_id: str | None = Field(default=None, max_length=120)

    @field_validator("gstin")
    @classmethod
    def _validate_gstin(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        normalized = value.upper().strip()
        if not _GSTIN_RE.match(normalized):
            raise ValueError("Invalid Indian GSTIN format.")
        return normalized

    @field_validator("state_code")
    @classmethod
    def _validate_state_code(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not _STATE_CODE_RE.match(value.strip()):
            raise ValueError("stateCode must be a 2-digit numeric GST state code.")
        return value.strip()

    @field_validator("bank_ifsc")
    @classmethod
    def _validate_ifsc(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        normalized = value.upper().strip()
        if not _IFSC_RE.match(normalized):
            raise ValueError("Invalid IFSC code format.")
        return normalized

    @field_validator("upi_id")
    @classmethod
    def _validate_upi(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not _UPI_RE.match(value.strip()):
            raise ValueError("Invalid UPI ID format (expected handle@bank).")
        return value.strip()

    @field_validator(
        "invoice_prefix",
        "credit_note_prefix",
        "receipt_prefix",
        "booking_prefix",
        "order_prefix",
    )
    @classmethod
    def _validate_prefix(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.upper().strip()
        if not _PREFIX_RE.match(normalized):
            raise ValueError("Prefix must be uppercase alphanumeric/hyphen (max 15 chars).")
        return normalized

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except Exception as exc:
            raise ValueError(f"Unknown IANA timezone '{value}'.") from exc
        return value


class ImageUploadMetadataRequest(CamelBaseModel):
    """Safe metadata validation for studio logo or UPI QR uploads (strictly NO SVG)."""

    filename: str = Field(min_length=3, max_length=200)
    mime_type: str = Field(min_length=5, max_length=100)
    size_bytes: int = Field(gt=0)

    @model_validator(mode="after")
    def _validate_safe_image(self) -> ImageUploadMetadataRequest:
        raw_name = self.filename
        if "\x00" in raw_name or "/" in raw_name or "\\" in raw_name or ".." in raw_name:
            raise ValueError("Invalid filename characters.")
        if PurePosixPath(raw_name).name != raw_name:
            raise ValueError("Filename must not contain directory paths.")

        ext = PurePosixPath(raw_name).suffix.lower()
        mime = self.mime_type.lower().strip()

        if "svg" in mime or ext in {".svg", ".svgz"}:
            raise ValueError("SVG images are strictly disallowed for security reasons.")

        allowed_exts = ALLOWED_IMAGE_MIME_TO_EXT.get(mime)
        if allowed_exts is None:
            raise ValueError("Unsupported image MIME type. Allowed: image/png, image/jpeg, image/webp.")
        if ext not in allowed_exts:
            raise ValueError(f"File extension '{ext}' does not match MIME type '{mime}'.")

        self.mime_type = mime
        return self
