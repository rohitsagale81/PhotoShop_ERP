"""Tenant-scoped Studio Audit Activity routes (/api/v1/audit-logs)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Request

from app.core.deps import StudioPrincipal, build_studio_owner_guard
from app.core.exceptions import build_success_envelope
from app.modules.audit import service

audit_router = APIRouter(prefix="/audit-logs", tags=["Audit Activity"])
_read_owner = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@audit_router.get("")
def list_audit_logs(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    category: str = Query(
        default="all",
        pattern=r"^(all|bookings_orders|invoices_payments|customers_services|expenses|settings_auth)$",
    ),
    action: str | None = Query(default=None, max_length=100),
    entity_type: str | None = Query(default=None, alias="entityType", max_length=60),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    """Return strictly tenant-scoped, redacted audit activity for the authenticated studio."""
    data = service.list_tenant_audit_logs(
        principal.tenant_id,
        category=category,
        action=action,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
        q=q,
        limit=limit,
        offset=offset,
    )
    return build_success_envelope(data, request)
