"""Bookings & shoot calendar routes (/api/v1/bookings/*)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Header, Query, Request, status

from app.core.deps import (
    StudioPrincipal,
    build_studio_owner_guard,
    get_client_ip,
    get_current_studio_owner,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.bookings import service
from app.modules.bookings.schemas import (
    BookingCancelRequest,
    BookingCreateRequest,
    BookingRescheduleRequest,
    BookingStatus,
    BookingStatusUpdateRequest,
    BookingUpdateRequest,
)
from app.modules.subscriptions.guards import require_feature

bookings_router = APIRouter(prefix="/bookings", tags=["Bookings & Calendar"])
_read_owner = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@bookings_router.post("", status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: BookingCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    require_feature(principal.subscription, "bookings")
    data, is_replay = service.create_booking(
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


@bookings_router.get("")
def list_bookings(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    status_filter: BookingStatus | None = Query(default=None, alias="status"),
    customer_id: str | None = Query(default=None, alias="customerId"),
    date_from: datetime | None = Query(default=None, alias="dateFrom"),
    date_to: datetime | None = Query(default=None, alias="dateTo"),
    q: str | None = Query(default=None, max_length=100),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    require_feature(principal.subscription, "bookings")
    data = service.list_bookings(
        principal.tenant_id,
        status_filter=status_filter,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        q=q,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )
    return build_success_envelope(data, request)


@bookings_router.get("/{booking_id}")
def get_booking(
    booking_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
) -> dict:
    require_feature(principal.subscription, "bookings")
    return build_success_envelope(service.get_booking(principal.tenant_id, booking_id), request)


@bookings_router.patch("/{booking_id}")
def update_booking(
    booking_id: str,
    payload: BookingUpdateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "bookings")
    data = service.update_booking(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        booking_id=booking_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@bookings_router.post("/{booking_id}/reschedule")
def reschedule_booking(
    booking_id: str,
    payload: BookingRescheduleRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "bookings")
    data = service.reschedule_booking(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        booking_id=booking_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@bookings_router.post("/{booking_id}/cancel")
def cancel_booking(
    booking_id: str,
    payload: BookingCancelRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "bookings")
    data = service.cancel_booking(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        booking_id=booking_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@bookings_router.post("/{booking_id}/status")
def transition_status(
    booking_id: str,
    payload: BookingStatusUpdateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "bookings")
    data = service.transition_booking_status(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        booking_id=booking_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)
