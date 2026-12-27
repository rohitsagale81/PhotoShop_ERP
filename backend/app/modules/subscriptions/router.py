"""STUDIO_OWNER self-service SaaS subscription routes (/api/v1/subscriptions/*)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request, status

from app.core.deps import (
    StudioPrincipal,
    get_client_ip,
    get_current_studio_owner_billing_access,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.subscriptions import service
from app.modules.subscriptions.schemas import SubscriptionChangeRequest

subscriptions_router = APIRouter(prefix="/subscriptions", tags=["Subscriptions (SaaS Billing)"])


@subscriptions_router.get("/current")
def get_current(
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
) -> dict:
    """Return current plan, effective entitlements, quota usage & expiry/grace dates."""
    data = service.get_current_subscription_overview(principal.tenant_id)
    return build_success_envelope(data, request)


@subscriptions_router.get("/plans")
def list_plans(
    request: Request,
    _principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
) -> dict:
    """List active public SaaS plans (Basic, Advanced, Premium — monthly/yearly)."""
    data = service.list_public_plans()
    return build_success_envelope(data, request)


@subscriptions_router.post("/requests", status_code=status.HTTP_201_CREATED)
def create_change_request(
    payload: SubscriptionChangeRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    """Request upgrade or renewal (creates unpaid SaaS invoice with manual transfer info)."""
    data, is_replay = service.request_plan_change(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        payload=payload,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(
        data,
        request,
        meta={"idempotencyReplay": is_replay} if is_replay else None,
    )


@subscriptions_router.get("/billing-history")
def billing_history(
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    """Return tenant's SaaS invoices & payments ONLY (isolated from Studio customer invoices)."""
    data = service.get_saas_billing_history(principal.tenant_id, limit=limit, offset=offset)
    return build_success_envelope(data, request, meta={"limit": limit, "offset": offset})
