"""Studio settings service (strictly tenant-scoped inside `tenant_session`)."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import select

from app.core.audit import write_audit_log
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.db.base import new_uuid
from app.db.models import TenantSetting
from app.db.session import tenant_session
from app.modules.settings.schemas import (
    MAX_LOGO_BYTES,
    MAX_QR_BYTES,
    ImageUploadMetadataRequest,
    StudioSettingsUpdateRequest,
)

# Canonical MVP payment method labels (aligned with `payments.mode` CHECK constraint).
DEFAULT_PAYMENT_METHOD_LABELS: dict[str, str] = {
    "cash": "Cash",
    "upi": "UPI",
    "card": "Card",
    "bank_transfer": "Bank Transfer",
    "cheque": "Cheque",
    "other": "Other",
}

_EXT_NORMALIZATION = {".jpeg": ".jpg", ".jpg": ".jpg", ".png": ".png", ".webp": ".webp"}


def _serialize_settings(row: TenantSetting) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenantId": row.tenant_id,
        "studioLegalName": row.studio_legal_name,
        "studioDisplayName": row.studio_display_name,
        "phoneE164": row.phone_e164,
        "email": row.email,
        "addressLine1": row.address_line1,
        "addressLine2": row.address_line2,
        "city": row.city,
        "stateName": row.state_name,
        "stateCode": row.state_code,
        "postalCode": row.postal_code,
        "countryCode": row.country_code,
        "gstEnabled": row.gst_enabled,
        "gstin": row.gstin,
        "taxLabel": row.tax_label,
        "taxInclusiveDefault": row.tax_inclusive_default,
        "currency": row.currency,
        "timezone": row.timezone,
        "fyStartMonth": row.fy_start_month,
        "invoicePrefix": row.invoice_prefix,
        "creditNotePrefix": row.credit_note_prefix,
        "receiptPrefix": row.receipt_prefix,
        "bookingPrefix": row.booking_prefix,
        "orderPrefix": row.order_prefix,
        "defaultPrintFormat": row.default_print_format,
        "invoiceTerms": row.invoice_terms,
        "invoiceFooterNote": row.invoice_footer_note,
        "thermalFooterNote": row.thermal_footer_note,
        "bankName": row.bank_name,
        "bankAccountName": row.bank_account_name,
        "bankAccountMasked": row.bank_account_masked,
        "bankIfsc": row.bank_ifsc,
        "upiId": row.upi_id,
        "paymentMethodLabels": dict(DEFAULT_PAYMENT_METHOD_LABELS),
        "logo": (
            {
                "objectKey": row.logo_object_key,
                "mimeType": row.logo_mime_type,
                "sizeBytes": row.logo_size_bytes,
            }
            if row.logo_object_key
            else None
        ),
        "upiQr": (
            {
                "objectKey": row.upi_qr_object_key,
                "mimeType": row.upi_qr_mime_type,
                "sizeBytes": row.upi_qr_size_bytes,
            }
            if row.upi_qr_object_key
            else None
        ),
        "version": row.version,
        "updatedAt": row.updated_at.isoformat(),
    }


def get_studio_settings(tenant_id: str) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        row = s.execute(
            select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Studio settings not found.")
        return _serialize_settings(row)


def update_studio_settings(
    *,
    tenant_id: str,
    user_id: str,
    payload: StudioSettingsUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(TenantSetting)
            .where(TenantSetting.tenant_id == tenant_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Studio settings not found.")

        if payload.expected_version is not None and row.version != payload.expected_version:
            raise ConflictError(
                "Settings were modified by another request. Reload and retry.",
                code="STALE_VERSION",
            )

        updates = payload.model_dump(exclude_unset=True, exclude={"expected_version"})
        if "country_code" in updates and updates["country_code"]:
            updates["country_code"] = updates["country_code"].upper()
        if "currency" in updates and updates["currency"]:
            updates["currency"] = updates["currency"].upper()

        before = {k: getattr(row, k) for k in updates.keys()}
        for field, value in updates.items():
            setattr(row, field, value)
        row.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="settings.updated",
            resource_type="tenant_settings",
            resource_id=row.id,
            outcome="SUCCESS",
            before=before,
            after={k: getattr(row, k) for k in updates.keys()},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_settings(row)


def register_branding_asset_metadata(
    *,
    tenant_id: str,
    user_id: str,
    asset_kind: str,  # 'logo' | 'upi_qr'
    payload: ImageUploadMetadataRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Validate safe image metadata and persist an isolated random UUID object key."""
    max_bytes = MAX_LOGO_BYTES if asset_kind == "logo" else MAX_QR_BYTES
    if payload.size_bytes > max_bytes:
        raise BusinessRuleError(
            f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB."
        )

    ext = _EXT_NORMALIZATION[PurePosixPath(payload.filename).suffix.lower()]
    # Never embed the user-supplied filename in the storage key.
    object_key = f"tenants/{tenant_id}/branding/{asset_kind}/{new_uuid()}{ext}"

    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(TenantSetting)
            .where(TenantSetting.tenant_id == tenant_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Studio settings not found.")

        if asset_kind == "logo":
            row.logo_object_key = object_key
            row.logo_mime_type = payload.mime_type
            row.logo_size_bytes = payload.size_bytes
        else:
            row.upi_qr_object_key = object_key
            row.upi_qr_mime_type = payload.mime_type
            row.upi_qr_size_bytes = payload.size_bytes

        row.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action=f"settings.{asset_kind}_metadata_updated",
            resource_type="tenant_settings",
            resource_id=row.id,
            outcome="SUCCESS",
            after={
                "objectKey": object_key,
                "mimeType": payload.mime_type,
                "sizeBytes": payload.size_bytes,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        return {
            "assetKind": asset_kind,
            "objectKey": object_key,
            "mimeType": payload.mime_type,
            "sizeBytes": payload.size_bytes,
            "version": row.version,
        }
