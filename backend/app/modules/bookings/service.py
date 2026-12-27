"""Service layer for tenant-scoped bookings, soft conflicts, advance balance & quotas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, or_, select

from app.core.audit import write_audit_log
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.core.idempotency import (
    check_or_reserve_idempotency,
    complete_idempotency,
    compute_request_hash,
)
from app.core.tenant_utils import calculate_line_item_totals, next_tenant_document_number
from app.db.base import new_uuid, utcnow
from app.db.models import Booking, BookingItem, Customer, Payment, Service
from app.db.session import tenant_session
from app.modules.bookings.schemas import (
    BookingCancelRequest,
    BookingCreateRequest,
    BookingItemInput,
    BookingRescheduleRequest,
    BookingStatusUpdateRequest,
    BookingUpdateRequest,
    to_naive_utc,
)
from app.modules.subscriptions.guards import EffectiveSubscription, consume_quota

_ALLOWED_BOOKING_TRANSITIONS: dict[str, set[str]] = {
    "inquiry": {"pending", "confirmed", "rescheduled", "completed", "cancelled"},
    "pending": {"confirmed", "rescheduled", "completed", "cancelled"},
    "confirmed": {"rescheduled", "completed", "cancelled"},
    "rescheduled": {"confirmed", "rescheduled", "completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
    "no_show": set(),
}


def _find_overlap_conflicts(
    session,
    *,
    event_start_at: datetime,
    event_end_at: datetime,
    exclude_booking_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return non-blocking list of overlapping active bookings in the same tenant."""
    stmt = select(Booking).where(
        Booking.archived_at.is_(None),
        Booking.status != "cancelled",
        Booking.event_start_at < event_end_at,
        Booking.event_end_at > event_start_at,
    )
    if exclude_booking_id:
        stmt = stmt.where(Booking.id != exclude_booking_id)
    rows = session.execute(stmt.order_by(Booking.event_start_at.asc()).limit(10)).scalars().all()
    return [
        {
            "id": r.id,
            "bookingNumber": r.booking_number,
            "title": r.title,
            "status": r.status,
            "eventStartAt": r.event_start_at.isoformat(),
            "eventEndAt": r.event_end_at.isoformat(),
        }
        for r in rows
    ]


def _compute_advance_paid_minor(session, booking_id: str) -> int:
    rows = session.execute(
        select(Payment.payment_type, func.coalesce(func.sum(Payment.amount_minor), 0))
        .where(Payment.booking_id == booking_id)
        .group_by(Payment.payment_type)
    ).all()
    totals = {ptype: int(val) for ptype, val in rows}
    gross = totals.get("payment", 0) + totals.get("advance", 0)
    reversals = totals.get("refund", 0) + totals.get("reversal", 0)
    return max(0, gross - reversals)


def _build_booking_items(
    session,
    *,
    booking_id: str,
    item_inputs: list[BookingItemInput],
) -> tuple[list[BookingItem], int]:
    """Validate tenant-owned services, snapshot fields, and sum estimated_total_minor."""
    if not item_inputs:
        return [], 0

    svc_ids = {i.service_id for i in item_inputs if i.service_id}
    svc_map: dict[str, Service] = {}
    if svc_ids:
        rows = (
            session.execute(
                select(Service).where(Service.id.in_(svc_ids), Service.archived_at.is_(None))
            )
            .scalars()
            .all()
        )
        svc_map = {r.id: r for r in rows}
        missing = svc_ids - set(svc_map.keys())
        if missing:
            raise NotFoundError("One or more referenced services were not found.")

    built: list[BookingItem] = []
    grand_total = 0
    for idx, inp in enumerate(item_inputs):
        svc = svc_map.get(inp.service_id) if inp.service_id else None
        name = inp.item_name or (svc.name if svc else "")
        unit_price = (
            inp.unit_price_minor
            if inp.unit_price_minor is not None
            else (svc.default_price_minor if svc else 0)
        )
        tax_bps = (
            inp.tax_rate_bps if inp.tax_rate_bps is not None else (svc.tax_rate_bps if svc else 0)
        )
        hsn = inp.hsn_sac_code if inp.hsn_sac_code is not None else (svc.hsn_sac_code if svc else None)

        calc = calculate_line_item_totals(
            quantity=inp.quantity,
            unit_price_minor=unit_price,
            discount_minor=inp.discount_minor,
            tax_rate_bps=tax_bps,
        )
        grand_total += calc.line_total_minor
        built.append(
            BookingItem(
                id=new_uuid(),
                booking_id=booking_id,
                service_id=svc.id if svc else None,
                item_name_snapshot=name,
                description=inp.description,
                hsn_sac_code=hsn,
                quantity=inp.quantity,
                unit_price_minor=unit_price,
                discount_minor=inp.discount_minor,
                tax_rate_bps=tax_bps,
                line_total_minor=calc.line_total_minor,
                sort_order=idx,
            )
        )
    return built, grand_total


def _serialize_booking(
    booking: Booking,
    *,
    items: list[BookingItem] | None = None,
    advance_paid_minor: int = 0,
    conflicts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    remaining = max(0, booking.estimated_total_minor - advance_paid_minor)
    payload: dict[str, Any] = {
        "id": booking.id,
        "tenantId": booking.tenant_id,
        "bookingNumber": booking.booking_number,
        "customerId": booking.customer_id,
        "title": booking.title,
        "eventStartAt": booking.event_start_at.isoformat(),
        "eventEndAt": booking.event_end_at.isoformat(),
        "venue": booking.venue,
        "status": booking.status,
        "estimatedTotalMinor": booking.estimated_total_minor,
        "advancePaidMinor": advance_paid_minor,
        "remainingAmountMinor": remaining,
        "notes": booking.notes,
        "rescheduleHistory": booking.reschedule_history_json or [],
        "cancellationReason": booking.cancellation_reason,
        "isArchived": booking.archived_at is not None,
        "version": booking.version,
        "createdAt": booking.created_at.isoformat(),
        "updatedAt": booking.updated_at.isoformat(),
    }
    if items is not None:
        payload["items"] = [
            {
                "id": i.id,
                "serviceId": i.service_id,
                "itemNameSnapshot": i.item_name_snapshot,
                "description": i.description,
                "hsnSacCode": i.hsn_sac_code,
                "quantity": str(i.quantity),
                "unitPriceMinor": i.unit_price_minor,
                "discountMinor": i.discount_minor,
                "taxRateBps": i.tax_rate_bps,
                "lineTotalMinor": i.line_total_minor,
                "sortOrder": i.sort_order,
            }
            for i in sorted(items, key=lambda row: row.sort_order)
        ]
    if conflicts is not None:
        payload["conflictWarning"] = {"hasConflict": bool(conflicts), "conflicts": conflicts}
    return payload


def create_booking(
    *,
    tenant_id: str,
    user_id: str,
    subscription: EffectiveSubscription,
    payload: BookingCreateRequest,
    idempotency_key: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], bool]:
    start_utc = to_naive_utc(payload.event_start_at)
    end_utc = to_naive_utc(payload.event_end_at)

    with tenant_session(tenant_id, auto_commit=True) as s:
        idem_res = None
        if idempotency_key:
            req_hash = compute_request_hash(payload.model_dump(by_alias=True, mode="json"))
            idem_res = check_or_reserve_idempotency(
                s,
                scope="booking_create",
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
            )
            if idem_res.is_replay and idem_res.cached_body is not None:
                return idem_res.cached_body, True

        # Verify customer exists inside the same tenant (composite FK also backs this).
        customer = s.execute(
            select(Customer).where(Customer.id == payload.customer_id)
        ).scalar_one_or_none()
        if customer is None:
            raise NotFoundError("Customer not found.")

        # Atomic monthly quota enforcement inside transaction (rolls back on failure!).
        consume_quota(
            s,
            tenant_id=tenant_id,
            subscription=subscription,
            metric_key="bookings_monthly",
            limit_key="max_monthly_bookings",
            delta=1,
        )

        booking_number, _ = next_tenant_document_number(
            s, tenant_id=tenant_id, doc_type="booking"
        )
        booking_id = new_uuid()
        booking_items, est_total = _build_booking_items(
            s, booking_id=booking_id, item_inputs=payload.items
        )
        conflicts = _find_overlap_conflicts(s, event_start_at=start_utc, event_end_at=end_utc)

        row = Booking(
            id=booking_id,
            booking_number=booking_number,
            customer_id=customer.id,
            title=payload.title,
            event_start_at=start_utc,
            event_end_at=end_utc,
            venue=payload.venue,
            status=payload.status,
            estimated_total_minor=est_total,
            notes=payload.notes,
        )
        s.add(row)
        s.flush()
        for item in booking_items:
            s.add(item)
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="booking.created",
            resource_type="booking",
            resource_id=row.id,
            outcome="SUCCESS",
            after={
                "bookingNumber": row.booking_number,
                "status": row.status,
                "estimatedTotalMinor": row.estimated_total_minor,
                "hasConflict": bool(conflicts),
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        result = _serialize_booking(
            row, items=booking_items, advance_paid_minor=0, conflicts=conflicts
        )
        if idem_res is not None:
            complete_idempotency(s, idem_res.record, status_code=201, response_body=result)
        return result, False


def list_bookings(
    tenant_id: str,
    *,
    status_filter: str | None = None,
    customer_id: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    q: str | None = None,
    include_archived: bool = False,
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with tenant_session(tenant_id, auto_commit=False) as s:
        stmt = select(Booking)
        if not include_archived:
            stmt = stmt.where(Booking.archived_at.is_(None))
        if status_filter:
            stmt = stmt.where(Booking.status == status_filter)
        if customer_id:
            stmt = stmt.where(Booking.customer_id == customer_id)
        if date_from:
            stmt = stmt.where(Booking.event_end_at >= to_naive_utc(date_from))
        if date_to:
            stmt = stmt.where(Booking.event_start_at <= to_naive_utc(date_to))
        if q and q.strip():
            pat = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(Booking.title.ilike(pat), Booking.booking_number.ilike(pat))
            )

        rows = (
            s.execute(
                stmt.order_by(Booking.event_start_at.asc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )
        items = [
            _serialize_booking(r, advance_paid_minor=_compute_advance_paid_minor(s, r.id))
            for r in rows
        ]
        return {"items": items, "limit": bounded_limit, "offset": bounded_offset}


def get_booking(tenant_id: str, booking_id: str) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        row = s.execute(select(Booking).where(Booking.id == booking_id)).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Booking not found.")
        b_items = (
            s.execute(select(BookingItem).where(BookingItem.booking_id == row.id))
            .scalars()
            .all()
        )
        adv = _compute_advance_paid_minor(s, row.id)
        conflicts = _find_overlap_conflicts(
            s,
            event_start_at=row.event_start_at,
            event_end_at=row.event_end_at,
            exclude_booking_id=row.id,
        )
        return _serialize_booking(row, items=b_items, advance_paid_minor=adv, conflicts=conflicts)


def update_booking(
    *,
    tenant_id: str,
    user_id: str,
    booking_id: str,
    payload: BookingUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Booking).where(Booking.id == booking_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Booking not found.")
        if row.version != payload.expected_version:
            raise ConflictError("Booking version conflict.", code="STALE_VERSION")
        if row.status in {"cancelled", "completed"}:
            raise BusinessRuleError(f"Cannot edit a booking in '{row.status}' status.")

        if payload.title is not None:
            row.title = payload.title
        if payload.venue is not None:
            row.venue = payload.venue
        if payload.notes is not None:
            row.notes = payload.notes

        if payload.items is not None:
            s.execute(delete(BookingItem).where(BookingItem.booking_id == row.id))
            new_items, est_total = _build_booking_items(
                s, booking_id=row.id, item_inputs=payload.items
            )
            for item in new_items:
                s.add(item)
            row.estimated_total_minor = est_total
            items_out = new_items
        else:
            items_out = (
                s.execute(select(BookingItem).where(BookingItem.booking_id == row.id))
                .scalars()
                .all()
            )

        row.version += 1
        s.flush()
        adv = _compute_advance_paid_minor(s, row.id)
        conflicts = _find_overlap_conflicts(
            s,
            event_start_at=row.event_start_at,
            event_end_at=row.event_end_at,
            exclude_booking_id=row.id,
        )

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="booking.updated",
            resource_type="booking",
            resource_id=row.id,
            outcome="SUCCESS",
            after={"estimatedTotalMinor": row.estimated_total_minor},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_booking(row, items=items_out, advance_paid_minor=adv, conflicts=conflicts)


def reschedule_booking(
    *,
    tenant_id: str,
    user_id: str,
    booking_id: str,
    payload: BookingRescheduleRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    new_start = to_naive_utc(payload.event_start_at)
    new_end = to_naive_utc(payload.event_end_at)

    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Booking).where(Booking.id == booking_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Booking not found.")
        if row.version != payload.expected_version:
            raise ConflictError("Booking version conflict.", code="STALE_VERSION")
        if "rescheduled" not in _ALLOWED_BOOKING_TRANSITIONS.get(row.status, set()):
            raise BusinessRuleError(f"Cannot reschedule a booking in '{row.status}' status.")

        history = list(row.reschedule_history_json or [])
        history.append(
            {
                "previousStartAt": row.event_start_at.isoformat(),
                "previousEndAt": row.event_end_at.isoformat(),
                "newStartAt": new_start.isoformat(),
                "newEndAt": new_end.isoformat(),
                "reason": payload.reason,
                "changedAt": utcnow().isoformat(),
            }
        )
        row.event_start_at = new_start
        row.event_end_at = new_end
        row.status = "rescheduled"
        row.reschedule_history_json = history
        row.version += 1
        s.flush()

        conflicts = _find_overlap_conflicts(
            s, event_start_at=new_start, event_end_at=new_end, exclude_booking_id=row.id
        )
        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="booking.rescheduled",
            resource_type="booking",
            resource_id=row.id,
            outcome="SUCCESS",
            reason=payload.reason,
            after={"eventStartAt": new_start.isoformat(), "eventEndAt": new_end.isoformat()},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_booking(
            row, advance_paid_minor=_compute_advance_paid_minor(s, row.id), conflicts=conflicts
        )


def cancel_booking(
    *,
    tenant_id: str,
    user_id: str,
    booking_id: str,
    payload: BookingCancelRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Booking).where(Booking.id == booking_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Booking not found.")
        if row.version != payload.expected_version:
            raise ConflictError("Booking version conflict.", code="STALE_VERSION")
        if "cancelled" not in _ALLOWED_BOOKING_TRANSITIONS.get(row.status, set()):
            raise BusinessRuleError(f"Cannot cancel a booking in '{row.status}' status.")

        before = {"status": row.status}
        row.status = "cancelled"
        row.cancellation_reason = payload.reason
        row.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="booking.cancelled",
            resource_type="booking",
            resource_id=row.id,
            outcome="SUCCESS",
            reason=payload.reason,
            before=before,
            after={"status": "cancelled"},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_booking(row, advance_paid_minor=_compute_advance_paid_minor(s, row.id))


def transition_booking_status(
    *,
    tenant_id: str,
    user_id: str,
    booking_id: str,
    payload: BookingStatusUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Booking).where(Booking.id == booking_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Booking not found.")
        if row.version != payload.expected_version:
            raise ConflictError("Booking version conflict.", code="STALE_VERSION")
        if payload.status not in _ALLOWED_BOOKING_TRANSITIONS.get(row.status, set()):
            raise BusinessRuleError(
                f"Invalid booking status transition: '{row.status}' -> '{payload.status}'."
            )
        if payload.status == "cancelled" and not payload.reason:
            raise BusinessRuleError("Cancellation reason is required.")

        before = {"status": row.status}
        row.status = payload.status
        if payload.status == "cancelled":
            row.cancellation_reason = payload.reason
        row.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="booking.status_changed",
            resource_type="booking",
            resource_id=row.id,
            outcome="SUCCESS",
            reason=payload.reason,
            before=before,
            after={"status": row.status},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_booking(row, advance_paid_minor=_compute_advance_paid_minor(s, row.id))
