"""Orders & production workflow routes (/api/v1/orders/*)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Header, Query, Request, status

from app.core.deps import (
    StudioPrincipal,
    build_studio_owner_guard,
    get_client_ip,
    get_current_studio_owner,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.orders import service
from app.modules.orders.schemas import (
    OrderCreateRequest,
    OrderStatus,
    OrderStatusUpdateRequest,
    OrderUpdateRequest,
)
from app.modules.subscriptions.guards import require_feature

orders_router = APIRouter(prefix="/orders", tags=["Orders"])
_read_owner = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@orders_router.post("", status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    require_feature(principal.subscription, "orders")
    data, is_replay = service.create_order(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        subscription=principal.subscription,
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


@orders_router.get("")
def list_orders(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    status_filter: OrderStatus | None = Query(default=None, alias="status"),
    customer_id: str | None = Query(default=None, alias="customerId"),
    booking_id: str | None = Query(default=None, alias="bookingId"),
    due_from: date | None = Query(default=None, alias="dueFrom"),
    due_to: date | None = Query(default=None, alias="dueTo"),
    q: str | None = Query(default=None, max_length=100),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    require_feature(principal.subscription, "orders")
    data = service.list_orders(
        principal.tenant_id,
        status_filter=status_filter,
        customer_id=customer_id,
        booking_id=booking_id,
        due_from=due_from,
        due_to=due_to,
        q=q,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )
    return build_success_envelope(data, request)


@orders_router.get("/{order_id}")
def get_order(
    order_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
) -> dict:
    require_feature(principal.subscription, "orders")
    return build_success_envelope(service.get_order(principal.tenant_id, order_id), request)


@orders_router.patch("/{order_id}")
def update_order(
    order_id: str,
    payload: OrderUpdateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "orders")
    data = service.update_order(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        order_id=order_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@orders_router.post("/{order_id}/status")
def transition_status(
    order_id: str,
    payload: OrderStatusUpdateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "orders")
    data = service.transition_order_status(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        order_id=order_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)
