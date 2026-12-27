"""Service layer for tenant-scoped orders, booking linkage, status tabs & monthly quotas."""

from __future__ import annotations

from datetime import date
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
from app.db.models import Booking, BookingItem, Customer, Invoice, Order, OrderItem, Service
from app.db.session import tenant_session
from app.modules.orders.schemas import (
    OrderCreateRequest,
    OrderItemInput,
    OrderStatusUpdateRequest,
    OrderUpdateRequest,
)
from app.modules.subscriptions.guards import EffectiveSubscription, consume_quota

_ALLOWED_ORDER_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"new", "in_progress", "ready", "cancelled"},
    "new": {"in_progress", "ready", "cancelled"},
    "in_progress": {"ready", "delivered", "cancelled"},
    "ready": {"in_progress", "delivered", "cancelled"},
    "delivered": set(),
    "cancelled": set(),
}


def _compute_unpaid_warning(session, order_id: str) -> dict[str, Any]:
    balance = int(
        session.execute(
            select(func.coalesce(func.sum(Invoice.balance_due_minor), 0)).where(
                Invoice.order_id == order_id,
                Invoice.status.in_(["issued", "partially_paid"]),
            )
        ).scalar_one()
    )
    return {"hasUnpaidBalance": balance > 0, "balanceDueMinor": balance}


def _build_order_items(
    session,
    *,
    order_id: str,
    item_inputs: list[OrderItemInput],
) -> tuple[list[OrderItem], int]:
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
        if svc_ids - set(svc_map.keys()):
            raise NotFoundError("One or more referenced services were not found.")

    built: list[OrderItem] = []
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
        hsn = (
            inp.hsn_sac_code if inp.hsn_sac_code is not None else (svc.hsn_sac_code if svc else None)
        )
        calc = calculate_line_item_totals(
            quantity=inp.quantity,
            unit_price_minor=unit_price,
            discount_minor=inp.discount_minor,
            tax_rate_bps=tax_bps,
        )
        grand_total += calc.line_total_minor
        built.append(
            OrderItem(
                id=new_uuid(),
                order_id=order_id,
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


def _serialize_order(
    order: Order,
    *,
    items: list[OrderItem] | None = None,
    unpaid_warning: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": order.id,
        "tenantId": order.tenant_id,
        "orderNumber": order.order_number,
        "customerId": order.customer_id,
        "bookingId": order.booking_id,
        "orderDate": order.order_date.isoformat(),
        "dueDate": order.due_date.isoformat() if order.due_date else None,
        "deliveredAt": order.delivered_at.isoformat() if order.delivered_at else None,
        "status": order.status,
        "estimatedTotalMinor": order.estimated_total_minor,
        "notes": order.notes,
        "cancellationReason": order.cancellation_reason,
        "isArchived": order.archived_at is not None,
        "version": order.version,
        "createdAt": order.created_at.isoformat(),
        "updatedAt": order.updated_at.isoformat(),
    }
    if items is not None:
        out["items"] = [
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
    if unpaid_warning is not None:
        out["unpaidBalanceWarning"] = unpaid_warning
    return out


def create_order(
    *,
    tenant_id: str,
    user_id: str,
    subscription: EffectiveSubscription,
    payload: OrderCreateRequest,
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
                scope="order_create",
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
            )
            if idem_res.is_replay and idem_res.cached_body is not None:
                return idem_res.cached_body, True

        booking: Booking | None = None
        resolved_customer_id = payload.customer_id
        if payload.booking_id:
            booking = s.execute(
                select(Booking).where(Booking.id == payload.booking_id)
            ).scalar_one_or_none()
            if booking is None:
                raise NotFoundError("Linked booking not found.")
            if resolved_customer_id is None:
                resolved_customer_id = booking.customer_id
            elif resolved_customer_id != booking.customer_id:
                raise BusinessRuleError("Order customerId does not match the linked booking's customer.")

        assert resolved_customer_id is not None
        customer = s.execute(
            select(Customer).where(Customer.id == resolved_customer_id)
        ).scalar_one_or_none()
        if customer is None:
            raise NotFoundError("Customer not found.")

        # Atomic monthly quota enforcement inside transaction (rolls back on failure!).
        consume_quota(
            s,
            tenant_id=tenant_id,
            subscription=subscription,
            metric_key="orders_monthly",
            limit_key="max_monthly_orders",
            delta=1,
        )

        order_number, _ = next_tenant_document_number(s, tenant_id=tenant_id, doc_type="order")
        order_id = new_uuid()

        if payload.items:
            order_items, est_total = _build_order_items(
                s, order_id=order_id, item_inputs=payload.items
            )
        elif booking is not None:
            # Copy booking line items cleanly when creating an order from a booking without overrides.
            b_items = (
                s.execute(select(BookingItem).where(BookingItem.booking_id == booking.id))
                .scalars()
                .all()
            )
            order_items = [
                OrderItem(
                    id=new_uuid(),
                    order_id=order_id,
                    service_id=bi.service_id,
                    item_name_snapshot=bi.item_name_snapshot,
                    description=bi.description,
                    hsn_sac_code=bi.hsn_sac_code,
                    quantity=bi.quantity,
                    unit_price_minor=bi.unit_price_minor,
                    discount_minor=bi.discount_minor,
                    tax_rate_bps=bi.tax_rate_bps,
                    line_total_minor=bi.line_total_minor,
                    sort_order=bi.sort_order,
                )
                for bi in b_items
            ]
            est_total = sum(oi.line_total_minor for oi in order_items)
        else:
            order_items, est_total = [], 0

        row = Order(
            id=order_id,
            order_number=order_number,
            customer_id=customer.id,
            booking_id=booking.id if booking else None,
            order_date=payload.order_date or utcnow().date(),
            due_date=payload.due_date,
            status="new",
            estimated_total_minor=est_total,
            notes=payload.notes,
        )
        s.add(row)
        s.flush()
        for item in order_items:
            s.add(item)
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="order.created",
            resource_type="order",
            resource_id=row.id,
            outcome="SUCCESS",
            after={
                "orderNumber": row.order_number,
                "bookingId": row.booking_id,
                "status": row.status,
                "estimatedTotalMinor": row.estimated_total_minor,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        result = _serialize_order(row, items=order_items)
        if idem_res is not None:
            complete_idempotency(s, idem_res.record, status_code=201, response_body=result)
        return result, False


def list_orders(
    tenant_id: str,
    *,
    status_filter: str | None = None,
    customer_id: str | None = None,
    booking_id: str | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    q: str | None = None,
    include_archived: bool = False,
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with tenant_session(tenant_id, auto_commit=False) as s:
        base_stmt = select(Order)
        if not include_archived:
            base_stmt = base_stmt.where(Order.archived_at.is_(None))
        if customer_id:
            base_stmt = base_stmt.where(Order.customer_id == customer_id)
        if booking_id:
            base_stmt = base_stmt.where(Order.booking_id == booking_id)
        if due_from:
            base_stmt = base_stmt.where(Order.due_date >= due_from)
        if due_to:
            base_stmt = base_stmt.where(Order.due_date <= due_to)
        if q and q.strip():
            pat = f"%{q.strip()}%"
            base_stmt = base_stmt.where(
                or_(Order.order_number.ilike(pat), Order.notes.ilike(pat))
            )

        stmt = base_stmt.where(Order.status == status_filter) if status_filter else base_stmt
        rows = (
            s.execute(
                stmt.order_by(Order.created_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )

        # Status tab counts for Studio UI.
        counts_stmt = select(Order.status, func.count()).group_by(Order.status)
        if not include_archived:
            counts_stmt = counts_stmt.where(Order.archived_at.is_(None))
        status_counts = {st: int(cnt) for st, cnt in s.execute(counts_stmt).all()}

        return {
            "items": [_serialize_order(r) for r in rows],
            "statusCounts": {
                "new": status_counts.get("new", 0),
                "in_progress": status_counts.get("in_progress", 0),
                "ready": status_counts.get("ready", 0),
                "delivered": status_counts.get("delivered", 0),
                "cancelled": status_counts.get("cancelled", 0),
            },
            "limit": bounded_limit,
            "offset": bounded_offset,
        }


def get_order(tenant_id: str, order_id: str) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        row = s.execute(select(Order).where(Order.id == order_id)).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Order not found.")
        o_items = (
            s.execute(select(OrderItem).where(OrderItem.order_id == row.id)).scalars().all()
        )
        return _serialize_order(
            row, items=o_items, unpaid_warning=_compute_unpaid_warning(s, row.id)
        )


def update_order(
    *,
    tenant_id: str,
    user_id: str,
    order_id: str,
    payload: OrderUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Order).where(Order.id == order_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Order not found.")
        if row.version != payload.expected_version:
            raise ConflictError("Order version conflict.", code="STALE_VERSION")
        if row.status in {"delivered", "cancelled"}:
            raise BusinessRuleError(f"Cannot edit an order in '{row.status}' status.")

        if payload.due_date is not None:
            row.due_date = payload.due_date
        if payload.notes is not None:
            row.notes = payload.notes

        if payload.items is not None:
            s.execute(delete(OrderItem).where(OrderItem.order_id == row.id))
            new_items, est_total = _build_order_items(
                s, order_id=row.id, item_inputs=payload.items
            )
            for item in new_items:
                s.add(item)
            row.estimated_total_minor = est_total
            items_out = new_items
        else:
            items_out = (
                s.execute(select(OrderItem).where(OrderItem.order_id == row.id)).scalars().all()
            )

        row.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="order.updated",
            resource_type="order",
            resource_id=row.id,
            outcome="SUCCESS",
            after={"estimatedTotalMinor": row.estimated_total_minor},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_order(row, items=items_out)


def transition_order_status(
    *,
    tenant_id: str,
    user_id: str,
    order_id: str,
    payload: OrderStatusUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Order).where(Order.id == order_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Order not found.")
        if row.version != payload.expected_version:
            raise ConflictError("Order version conflict.", code="STALE_VERSION")
        if payload.status not in _ALLOWED_ORDER_TRANSITIONS.get(row.status, set()):
            raise BusinessRuleError(
                f"Invalid order status transition: '{row.status}' -> '{payload.status}'."
            )
        if payload.status == "cancelled" and not payload.reason:
            raise BusinessRuleError("Cancellation reason is required.")

        before = {"status": row.status}
        row.status = payload.status
        if payload.status == "delivered":
            row.delivered_at = utcnow()
        elif payload.status == "cancelled":
            row.cancellation_reason = payload.reason
        row.version += 1
        s.flush()

        unpaid = _compute_unpaid_warning(s, row.id) if row.status == "delivered" else None
        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="order.status_changed",
            resource_type="order",
            resource_id=row.id,
            outcome="SUCCESS",
            reason=payload.reason,
            before=before,
            after={"status": row.status},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_order(row, unpaid_warning=unpaid)
