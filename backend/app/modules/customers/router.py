"""Customer CRM-lite routes (/api/v1/customers/*)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.deps import (
    StudioPrincipal,
    build_studio_owner_guard,
    get_client_ip,
    get_current_studio_owner,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.customers import service
from app.modules.customers.schemas import CustomerCreateRequest, CustomerUpdateRequest
from app.modules.subscriptions.guards import require_feature

customers_router = APIRouter(prefix="/customers", tags=["Customers"])
_read_owner = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@customers_router.post("", status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "customers")
    data = service.create_customer(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        subscription=principal.subscription,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@customers_router.get("")
def list_customers(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    q: str | None = Query(default=None, max_length=100),
    status_filter: Literal["active", "archived", "all"] = Query(default="active", alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    require_feature(principal.subscription, "customers")
    data = service.list_customers(
        principal.tenant_id, q=q, status_filter=status_filter, limit=limit, offset=offset
    )
    return build_success_envelope(data, request)


@customers_router.get("/{customer_id}")
def get_customer(
    customer_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
) -> dict:
    require_feature(principal.subscription, "customers")
    return build_success_envelope(service.get_customer(principal.tenant_id, customer_id), request)


@customers_router.get("/{customer_id}/summary")
def get_customer_summary(
    customer_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
) -> dict:
    require_feature(principal.subscription, "customers")
    return build_success_envelope(
        service.get_customer_summary(principal.tenant_id, customer_id), request
    )


@customers_router.patch("/{customer_id}")
def update_customer(
    customer_id: str,
    payload: CustomerUpdateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "customers")
    data = service.update_customer(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        customer_id=customer_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@customers_router.delete("/{customer_id}")
def archive_customer(
    customer_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "customers")
    data = service.archive_customer(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        customer_id=customer_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@customers_router.post("/{customer_id}/restore")
def restore_customer(
    customer_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "customers")
    data = service.restore_customer(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        subscription=principal.subscription,
        customer_id=customer_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)
