"""Strict Pydantic v2 DTOs for Studio Expenses (extra='forbid', camelCase JSON)."""

from __future__ import annotations

from datetime import date
from pathlib import PurePosixPath
from typing import Literal

from pydantic import Field, model_validator

from app.modules.auth.schemas import CamelBaseModel

ExpenseCategory = Literal[
    "equipment_purchase",
    "printing_material",
    "frames_albums",
    "rent",
    "electricity",
    "travel",
    "internet",
    "marketing",
    "maintenance",
    "other",
]
ExpensePaymentMode = Literal["cash", "upi", "card", "bank_transfer", "cheque", "other"]

ALLOWED_RECEIPT_MIME_TO_EXT: dict[str, set[str]] = {
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/webp": {".webp"},
    "application/pdf": {".pdf"},
}
MAX_RECEIPT_BYTES = 5 * 1024 * 1024  # 5 MB


class ReceiptMetadataInput(CamelBaseModel):
    """Safe metadata for an expense bill/receipt (strictly NO SVG/SVGZ)."""

    filename: str = Field(min_length=3, max_length=200)
    mime_type: str = Field(min_length=5, max_length=100)
    size_bytes: int = Field(gt=0, le=MAX_RECEIPT_BYTES)

    @model_validator(mode="after")
    def _validate_safe_receipt(self) -> ReceiptMetadataInput:
        raw = self.filename
        if "\x00" in raw or "/" in raw or "\\" in raw or ".." in raw:
            raise ValueError("Invalid filename characters.")
        if PurePosixPath(raw).name != raw:
            raise ValueError("Filename must not contain directory paths.")

        ext = PurePosixPath(raw).suffix.lower()
        mime = self.mime_type.lower().strip()
        if "svg" in mime or ext in {".svg", ".svgz"}:
            raise ValueError("SVG files are strictly disallowed for security reasons.")
        allowed_exts = ALLOWED_RECEIPT_MIME_TO_EXT.get(mime)
        if allowed_exts is None:
            raise ValueError(
                "Unsupported receipt MIME type. Allowed: image/png, image/jpeg, image/webp, application/pdf."
            )
        if ext not in allowed_exts:
            raise ValueError(f"File extension '{ext}' does not match MIME type '{mime}'.")
        self.mime_type = mime
        return self


class ExpenseCreateRequest(CamelBaseModel):
    category: ExpenseCategory
    title: str = Field(min_length=2, max_length=200)
    vendor_name: str | None = Field(default=None, max_length=150)
    amount_paise: int = Field(gt=0)
    tax_paise: int = Field(default=0, ge=0)
    payment_mode: ExpensePaymentMode
    expense_date: date
    reference_no: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    receipt: ReceiptMetadataInput | None = None


class ExpenseUpdateRequest(CamelBaseModel):
    expected_version: int = Field(ge=1)
    category: ExpenseCategory | None = None
    title: str | None = Field(default=None, min_length=2, max_length=200)
    vendor_name: str | None = Field(default=None, max_length=150)
    amount_paise: int | None = Field(default=None, gt=0)
    tax_paise: int | None = Field(default=None, ge=0)
    payment_mode: ExpensePaymentMode | None = None
    expense_date: date | None = None
    reference_no: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
