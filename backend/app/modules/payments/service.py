"""Service layer for Studio Billing payments, advances, refunds & atomic invoice updates."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.core.audit import write_audit_log
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.core.idempotency import (
    check_or_reserve_idempotency,
    complete_idempotency,
    compute_request_hash,
)
from app.core.tenant_utils import next_tenant_document_number
from app.db.base import new_uuid, utcnow
from app.db.models import Booking, Customer, Invoice, Order, Payment, TenantSetting
from app.db.session import tenant_session
from app.modules.payments.schemas import PaymentCreateRequest, PaymentRefundRequest, to_naive_utc


def _recompute_invoice_settlement(session, invoice: Invoice) -> None:
    """Recompute paid_minor, balance_due_minor, and status straight from immutable payments."""
    rows = session.execute(
        select(Payment.payment_type, func.coalesce(func.sum(Payment.amount_minor), 0))
        .where(Payment.invoice_id == invoice.id)
        .group_by(Payment.payment_type)
    ).all()
    totals = {ptype: int(val) for ptype, val in rows}
    gross = totals.get("payment", 0) + totals.get("advance", 0)
    reversals = totals.get("refund", 0) + totals.get("reversal", 0)
    net_paid = max(0, gross - reversals)

    invoice.paid_minor = net_paid
    invoice.balance_due_minor = max(
        0, invoice.grand_total_minor - invoice.credited_minor - net_paid
    )
    if invoice.status != "void" and invoice.status != "draft":
        if invoice.balance_due_minor == 0:
            invoice.status = "paid"
        elif net_paid > 0:
            invoice.status = "partially_paid"
        else:
            invoice.status = "issued"
    invoice.version += 1
    session.flush()


def _serialize_payment(p: Payment) -> dict[str, Any]:
    return {
        "id": p.id,
        "tenantId": p.tenant_id,
        "receiptNumber": p.receipt_number,
        "customerId": p.customer_id,
        "invoiceId": p.invoice_id,
        "bookingId": p.booking_id,
        "orderId": p.order_id,
        "reversesPaymentId": p.reverses_payment_id,
        "paymentType": p.payment_type,
        "mode": p.mode,
        "amountMinor": p.amount_minor,
        "currency": p.currency,
        "referenceNumber": p.reference_number,
        "receivedAt": p.received_at.isoformat(),
        "reason": p.reason,
        "notes": p.notes,
        "createdAt": p.created_at.isoformat(),
    }


def record_payment(
    *,
    tenant_id: str,
    user_id: str,
    payload: PaymentCreateRequest,
    idempotency_key: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], bool]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        idem_res = None
        if idempotency_key:
            req_hash = compute_request_hash(payload.model_dump(by_alias=True, mode="json"))
            idem_res = check_or_reserve_idempotency(
                s,
                scope="payment_create",
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
            )
            if idem_res.is_replay and idem_res.cached_body is not None:
                return idem_res.cached_body, True

        settings_row = s.execute(
            select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
        ).scalar_one()

        invoice: Invoice | None = None
        booking: Booking | None = None
        order: Order | None = None
        resolved_customer_id = payload.customer_id

        if payload.invoice_id:
            invoice = s.execute(
                select(Invoice).where(Invoice.id == payload.invoice_id).with_for_update()
            ).scalar_one_or_none()
            if invoice is None:
                raise NotFoundError("Invoice not found.")
            if invoice.invoice_type == "credit_note" or invoice.status in {"draft", "void"}:
                raise BusinessRuleError(
                    f"Cannot record payment against an invoice in '{invoice.status}' status."
                )
            if payload.amount_minor > invoice.balance_due_minor:
                raise BusinessRuleError(
                    f"Payment exceeds remaining invoice balance ({invoice.balance_due_minor} paise)."
                )
            if resolved_customer_id is None:
                resolved_customer_id = invoice.customer_id
            elif resolved_customer_id != invoice.customer_id:
                raise BusinessRuleError("Payment customerId does not match invoice customer.")

        if payload.booking_id:
            booking = s.execute(
                select(Booking).where(Booking.id == payload.booking_id)
            ).scalar_one_or_none()
            if booking is None:
                raise NotFoundError("Booking not found.")
            if resolved_customer_id is None:
                resolved_customer_id = booking.customer_id
            elif resolved_customer_id != booking.customer_id:
                raise BusinessRuleError("Payment customerId does not match booking customer.")

        if payload.order_id:
            order = s.execute(select(Order).where(Order.id == payload.order_id)).scalar_one_or_none()
            if order is None:
                raise NotFoundError("Order not found.")
            if resolved_customer_id is None:
                resolved_customer_id = order.customer_id
            elif resolved_customer_id != order.customer_id:
                raise BusinessRuleError("Payment customerId does not match order customer.")

        assert resolved_customer_id is not None
        customer = s.execute(
            select(Customer).where(Customer.id == resolved_customer_id)
        ).scalar_one_or_none()
        if customer is None:
            raise NotFoundError("Customer not found.")

        p_type = payload.payment_type or ("payment" if invoice is not None else "advance")
        rcpt_num, _ = next_tenant_document_number(s, tenant_id=tenant_id, doc_type="receipt")
        received_utc = to_naive_utc(payload.received_at) if payload.received_at else utcnow()

        payment = Payment(
            id=new_uuid(),
            receipt_number=rcpt_num,
            customer_id=customer.id,
            invoice_id=invoice.id if invoice else None,
            booking_id=booking.id if booking else (invoice.booking_id if invoice else None),
            order_id=order.id if order else (invoice.order_id if invoice else None),
            payment_type=p_type,
            mode=payload.mode,
            amount_minor=payload.amount_minor,
            currency=settings_row.currency,
            reference_number=payload.reference_number,
            received_at=received_utc,
            notes=payload.notes,
        )
        s.add(payment)
        s.flush()

        invoice_state = None
        if invoice is not None:
            _recompute_invoice_settlement(s, invoice)
            invoice_state = {
                "invoiceId": invoice.id,
                "invoiceNumber": invoice.invoice_number,
                "status": invoice.status,
                "paidMinor": invoice.paid_minor,
                "balanceDueMinor": invoice.balance_due_minor,
            }

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="payment.recorded",
            resource_type="payment",
            resource_id=payment.id,
            outcome="SUCCESS",
            after={
                "receiptNumber": payment.receipt_number,
                "paymentType": payment.payment_type,
                "mode": payment.mode,
                "amountMinor": payment.amount_minor,
                "invoiceId": payment.invoice_id,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        result = {**_serialize_payment(payment), "invoiceState": invoice_state}
        if idem_res is not None:
            complete_idempotency(s, idem_res.record, status_code=201, response_body=result)
        return result, False


def record_refund(
    *,
    tenant_id: str,
    user_id: str,
    payment_id: str,
    payload: PaymentRefundRequest,
    idempotency_key: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], bool]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        idem_res = None
        if idempotency_key:
            req_hash = compute_request_hash(
                {"paymentId": payment_id, **payload.model_dump(by_alias=True, mode="json")}
            )
            idem_res = check_or_reserve_idempotency(
                s,
                scope="payment_refund",
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
            )
            if idem_res.is_replay and idem_res.cached_body is not None:
                return idem_res.cached_body, True

        orig = s.execute(
            select(Payment).where(Payment.id == payment_id).with_for_update()
        ).scalar_one_or_none()
        if orig is None:
            raise NotFoundError("Original payment not found.")
        if orig.payment_type in {"refund", "reversal"}:
            raise BusinessRuleError("Cannot refund an existing refund or reversal entry.")

        already_refunded = int(
            s.execute(
                select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(
                    Payment.reverses_payment_id == orig.id,
                    Payment.payment_type.in_(["refund", "reversal"]),
                )
            ).scalar_one()
        )
        net_refundable = orig.amount_minor - already_refunded
        if payload.amount_minor > net_refundable:
            raise BusinessRuleError(
                f"Refund exceeds remaining refundable amount ({net_refundable} paise)."
            )

        rcpt_num, _ = next_tenant_document_number(s, tenant_id=tenant_id, doc_type="receipt")
        refund = Payment(
            id=new_uuid(),
            receipt_number=rcpt_num,
            customer_id=orig.customer_id,
            invoice_id=orig.invoice_id,
            booking_id=orig.booking_id,
            order_id=orig.order_id,
            reverses_payment_id=orig.id,
            payment_type="refund",
            mode=payload.mode or orig.mode,
            amount_minor=payload.amount_minor,
            currency=orig.currency,
            reference_number=payload.reference_number,
            received_at=utcnow(),
            reason=payload.reason,
            notes=payload.notes,
        )
        s.add(refund)
        s.flush()

        invoice_state = None
        if orig.invoice_id:
            invoice = s.execute(
                select(Invoice).where(Invoice.id == orig.invoice_id).with_for_update()
            ).scalar_one_or_none()
            if invoice is not None:
                _recompute_invoice_settlement(s, invoice)
                invoice_state = {
                    "invoiceId": invoice.id,
                    "invoiceNumber": invoice.invoice_number,
                    "status": invoice.status,
                    "paidMinor": invoice.paid_minor,
                    "balanceDueMinor": invoice.balance_due_minor,
                }

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="payment.refunded",
            resource_type="payment",
            resource_id=refund.id,
            outcome="SUCCESS",
            reason=payload.reason,
            after={
                "receiptNumber": refund.receipt_number,
                "reversesPaymentId": orig.id,
                "amountMinor": refund.amount_minor,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        result = {**_serialize_payment(refund), "invoiceState": invoice_state}
        if idem_res is not None:
            complete_idempotency(s, idem_res.record, status_code=201, response_body=result)
        return result, False


def list_payments(
    tenant_id: str,
    *,
    mode: str | None = None,
    payment_type: str | None = None,
    customer_id: str | None = None,
    invoice_id: str | None = None,
    booking_id: str | None = None,
    order_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with tenant_session(tenant_id, auto_commit=False) as s:
        settings_row = s.execute(
            select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
        ).scalar_one_or_none()
        tz = ZoneInfo(settings_row.timezone if settings_row else "Asia/Kolkata")
        utc = ZoneInfo("UTC")

        stmt = select(Payment)
        if mode:
            stmt = stmt.where(Payment.mode == mode)
        if payment_type:
            stmt = stmt.where(Payment.payment_type == payment_type)
        if customer_id:
            stmt = stmt.where(Payment.customer_id == customer_id)
        if invoice_id:
            stmt = stmt.where(Payment.invoice_id == invoice_id)
        if booking_id:
            stmt = stmt.where(Payment.booking_id == booking_id)
        if order_id:
            stmt = stmt.where(Payment.order_id == order_id)
        if date_from:
            start_utc = (
                datetime.combine(date_from, time.min, tzinfo=tz).astimezone(utc).replace(tzinfo=None)
            )
            stmt = stmt.where(Payment.received_at >= start_utc)
        if date_to:
            end_utc = (
                datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=tz)
                .astimezone(utc)
                .replace(tzinfo=None)
            )
            stmt = stmt.where(Payment.received_at < end_utc)

        rows = (
            s.execute(
                stmt.order_by(Payment.received_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )

        # Compute summary across the same filters.
        subq = stmt.subquery()
        agg_rows = s.execute(
            select(subq.c.payment_type, func.coalesce(func.sum(subq.c.amount_minor), 0)).group_by(
                subq.c.payment_type
            )
        ).all()
        totals = {pt: int(val) for pt, val in agg_rows}
        gross = totals.get("payment", 0) + totals.get("advance", 0)
        refunded = totals.get("refund", 0) + totals.get("reversal", 0)

        return {
            "items": [_serialize_payment(r) for r in rows],
            "summary": {
                "grossCollectedMinor": gross,
                "refundedMinor": refunded,
                "netCollectedMinor": gross - refunded,
            },
            "limit": bounded_limit,
            "offset": bounded_offset,
        }


def get_payment_receipt(tenant_id: str, payment_id: str) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        p = s.execute(select(Payment).where(Payment.id == payment_id)).scalar_one_or_none()
        if p is None:
            raise NotFoundError("Payment receipt not found.")
        customer = s.execute(select(Customer).where(Customer.id == p.customer_id)).scalar_one()
        inv_num = None
        if p.invoice_id:
            inv_num = s.execute(
                select(Invoice.invoice_number).where(Invoice.id == p.invoice_id)
            ).scalar_one_or_none()
        settings_row = s.execute(
            select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
        ).scalar_one()
        return {
            **_serialize_payment(p),
            "customerName": customer.full_name,
            "customerPhone": customer.phone_e164,
            "invoiceNumber": inv_num,
            "studioDisplayName": settings_row.studio_display_name,
        }
