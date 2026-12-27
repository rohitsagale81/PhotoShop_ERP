"""Studio Billing customer payment routes (/api/v1/payments/*)."""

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
from app.modules.payments import service
from app.modules.payments.schemas import (
    PaymentCreateRequest,
    PaymentMode,
    PaymentRefundRequest,
    PaymentType,
)
from app.modules.subscriptions.guards import require_feature

payments_router = APIRouter(prefix="/payments", tags=["Payments (Studio Billing)"])
_read_owner = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@payments_router.post("", status_code=status.HTTP_201_CREATED)
def record_payment(
    payload: PaymentCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    require_feature(principal.subscription, "payments")
    data, is_replay = service.record_payment(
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


@payments_router.post("/{payment_id}/refund", status_code=status.HTTP_201_CREATED)
def refund_payment(
    payment_id: str,
    payload: PaymentRefundRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    require_feature(principal.subscription, "payments")
    data, is_replay = service.record_refund(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        payment_id=payment_id,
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


@payments_router.get("")
def list_payments(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    mode: PaymentMode | None = Query(default=None),
    payment_type: PaymentType | None = Query(default=None, alias="paymentType"),
    customer_id: str | None = Query(default=None, alias="customerId"),
    invoice_id: str | None = Query(default=None, alias="invoiceId"),
    booking_id: str | None = Query(default=None, alias="bookingId"),
    order_id: str | None = Query(default=None, alias="orderId"),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    require_feature(principal.subscription, "payments")
    data = service.list_payments(
        principal.tenant_id,
        mode=mode,
        payment_type=payment_type,
        customer_id=customer_id,
        invoice_id=invoice_id,
        booking_id=booking_id,
        order_id=order_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return build_success_envelope(data, request)


@payments_router.get("/{payment_id}")
def get_receipt(
    payment_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
) -> dict:
    require_feature(principal.subscription, "payments")
    return build_success_envelope(
        service.get_payment_receipt(principal.tenant_id, payment_id), request
    )
