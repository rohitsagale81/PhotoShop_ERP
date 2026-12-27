"""Service layer for tenant-scoped read-only Studio Audit Activity feed."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select

from app.core.audit import redact_payload
from app.db.models import AuditLog, TenantSetting
from app.db.session import control_plane_session

CATEGORY_RESOURCE_MAP: dict[str, tuple[str, ...]] = {
    "bookings_orders": ("booking", "order"),
    "invoices_payments": ("invoice", "payment"),
    "customers_services": ("customer", "service"),
    "expenses": ("expense",),
    "settings_auth": (
        "tenant_settings",
        "tenant_subscription",
        "subscription_invoice",
        "user",
        "tenant",
        "refresh_token_family",
        "support_ticket",
    ),
}

_SUMMARY_VERBS = {
    "created": "Created",
    "draft_created": "Created draft",
    "draft_updated": "Updated draft",
    "draft_discarded": "Discarded draft",
    "updated": "Updated",
    "issued": "Issued & locked",
    "voided": "Voided",
    "credit_note_issued": "Issued credit note",
    "recorded": "Recorded",
    "refunded": "Refunded",
    "archived": "Archived",
    "restored": "Restored",
    "status_changed": "Updated status",
    "rescheduled": "Rescheduled",
    "cancelled": "Cancelled",
    "login_succeeded": "Signed in",
    "login_failed": "Failed sign-in",
    "logout": "Signed out",
    "logout_all": "Signed out all devices",
}


def _human_summary(action: str, resource_type: str, outcome: str) -> str:
    parts = action.split(".", 1)
    verb_raw = parts[1] if len(parts) > 1 else parts[0]
    verb = _SUMMARY_VERBS.get(verb_raw, verb_raw.replace("_", " ").capitalize())
    label = resource_type.replace("_", " ")
    if outcome == "DENIED":
        return f"Blocked: {verb} ({label})"
    if outcome == "FAILURE":
        return f"Failed: {verb} ({label})"
    return f"{verb} {label}"


def list_tenant_audit_logs(
    tenant_id: str,
    *,
    category: str = "all",
    action: str | None = None,
    entity_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return strictly tenant-scoped redacted audit logs (never exposes cross-tenant rows)."""
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with control_plane_session(reason="studio_owner_view_audit_logs", auto_commit=False) as s:
        tz_name = s.execute(
            select(TenantSetting.timezone).where(TenantSetting.tenant_id == tenant_id)
        ).scalar_one_or_none()
        try:
            tz = ZoneInfo(tz_name or "Asia/Kolkata")
        except Exception:
            tz = ZoneInfo("Asia/Kolkata")
        utc = ZoneInfo("UTC")

        # HARD TENANT BOUNDARY: ALWAYS filter AuditLog.tenant_id == principal.tenant_id.
        stmt = select(AuditLog).where(AuditLog.tenant_id == tenant_id)

        if category and category != "all":
            mapped = CATEGORY_RESOURCE_MAP.get(category)
            if mapped:
                stmt = stmt.where(AuditLog.resource_type.in_(mapped))

        if entity_type and entity_type.strip():
            stmt = stmt.where(AuditLog.resource_type == entity_type.strip())

        if action and action.strip():
            stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))

        if date_from:
            start_utc = (
                datetime.combine(date_from, time.min, tzinfo=tz).astimezone(utc).replace(tzinfo=None)
            )
            stmt = stmt.where(AuditLog.occurred_at >= start_utc)

        if date_to:
            end_utc = (
                datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=tz)
                .astimezone(utc)
                .replace(tzinfo=None)
            )
            stmt = stmt.where(AuditLog.occurred_at < end_utc)

        if q and q.strip():
            pat = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    AuditLog.action.ilike(pat),
                    AuditLog.resource_type.ilike(pat),
                    AuditLog.resource_id.ilike(pat),
                    AuditLog.reason.ilike(pat),
                )
            )

        total = int(s.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
        rows = (
            s.execute(
                stmt.order_by(AuditLog.occurred_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )

        items = [
            {
                "id": r.id,
                "occurredAt": r.occurred_at.isoformat(),
                "actorType": r.actor_type,
                # Never leak internal Super Admin UUIDs or system internals to tenant owners.
                "actorId": r.actor_id if r.actor_type == "STUDIO_OWNER" else None,
                "action": r.action,
                "entityType": r.resource_type,
                "entityId": r.resource_id,
                "outcome": r.outcome,
                "summary": _human_summary(r.action, r.resource_type, r.outcome),
                "reason": r.reason,
                "before": redact_payload(r.before_redacted_json),
                "after": redact_payload(r.after_redacted_json),
                "requestId": r.request_id,
            }
            for r in rows
        ]

        return {
            "items": items,
            "total": total,
            "limit": bounded_limit,
            "offset": bounded_offset,
            "timezone": str(tz),
        }
