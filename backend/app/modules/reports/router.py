"""Plan-gated Studio Dashboard & Reports routes (/api/v1/reports/*)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.deps import (
    StudioPrincipal,
    build_studio_owner_guard,
    get_current_studio_owner_billing_access,
)
from app.core.exceptions import build_success_envelope
from app.modules.reports import service
from app.modules.reports.schemas import ReportExportKind
from app.modules.subscriptions.guards import require_feature

reports_router = APIRouter(prefix="/reports", tags=["Dashboard & Reports"])
_read_owner = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@reports_router.get("/dashboard")
def dashboard_summary(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    sales_period: Literal["today", "yesterday", "last_7d"] = Query(
        default="today", alias="salesPeriod"
    ),
) -> dict:
    require_feature(principal.subscription, "dashboard_basic")
    return build_success_envelope(
        service.get_dashboard_summary(principal.tenant_id, sales_period=sales_period), request
    )


@reports_router.get("/notifications")
def tenant_notifications(
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
) -> dict:
    """Return real tenant-scoped Reminders, Bookings, and Subscription/Quota State alerts."""
    return build_success_envelope(
        service.get_tenant_notifications(principal.tenant_id, principal.subscription),
        request,
    )


@reports_router.get("/revenue")
def revenue_report(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    granularity: Literal["daily", "monthly"] = Query(default="daily"),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
) -> dict:
    require_feature(principal.subscription, "reports_basic")
    data = service.get_revenue_report(
        principal.tenant_id, granularity=granularity, date_from=date_from, date_to=date_to
    )
    return build_success_envelope(data, request)


@reports_router.get("/payments")
def payments_report(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
) -> dict:
    require_feature(principal.subscription, "reports_basic")
    data = service.get_payments_and_pending_report(
        principal.tenant_id, date_from=date_from, date_to=date_to
    )
    return build_success_envelope(data, request)


@reports_router.get("/bookings-orders")
def bookings_orders_report(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
) -> dict:
    require_feature(principal.subscription, "reports_basic")
    data = service.get_bookings_orders_summary(
        principal.tenant_id, date_from=date_from, date_to=date_to
    )
    return build_success_envelope(data, request)


@reports_router.get("/cashbook")
def daily_cashbook_report(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    target_date: date | None = Query(default=None, alias="targetDate"),
) -> dict:
    """Daily Cashbook reconciling Cash/UPI/Card/Bank collections vs expenses."""
    require_feature(principal.subscription, "reports_basic")
    data = service.get_daily_cashbook(principal.tenant_id, target_date=target_date)
    return build_success_envelope(data, request)


@reports_router.get("/customers")
def customer_report(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    require_feature(principal.subscription, "reports_advanced")
    return build_success_envelope(
        service.get_customer_report(principal.tenant_id, limit=limit), request
    )


@reports_router.get("/services")
def service_report(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    require_feature(principal.subscription, "reports_advanced")
    data = service.get_service_report(
        principal.tenant_id, date_from=date_from, date_to=date_to, limit=limit
    )
    return build_success_envelope(data, request)


@reports_router.get("/export")
def export_csv(
    principal: StudioPrincipal = Depends(_read_owner),
    report: ReportExportKind = Query(...),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
) -> Response:
    require_feature(principal.subscription, "export_csv")
    if report in {"customers", "services"}:
        require_feature(principal.subscription, "reports_advanced")
    csv_body, filename = service.export_report_csv(
        principal.tenant_id, report_kind=report, date_from=date_from, date_to=date_to
    )
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
