"""Service layer for tenant-scoped CRM-lite customers and ledger summaries."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select

from app.core.audit import write_audit_log
from app.core.exceptions import ConflictError, NotFoundError
from app.core.tenant_utils import decrement_usage_counter
from app.db.base import new_uuid, utcnow
from app.db.models import Booking, Customer, Invoice, Order, Payment
from app.db.session import tenant_session
from app.modules.customers.schemas import CustomerCreateRequest, CustomerUpdateRequest
from app.modules.subscriptions.guards import EffectiveSubscription, consume_quota


def _serialize_customer(c: Customer) -> dict[str, Any]:
    return {
        "id": c.id,
        "tenantId": c.tenant_id,
        "fullName": c.full_name,
        "phoneE164": c.phone_e164,
        "altPhoneE164": c.alt_phone_e164,
        "email": c.email,
        "addressLine1": c.address_line1,
        "addressLine2": c.address_line2,
        "city": c.city,
        "stateName": c.state_name,
        "stateCode": c.state_code,
        "postalCode": c.postal_code,
        "gstin": c.gstin,
        "sourceNote": c.source_note,
        "notes": c.notes,
        "isArchived": c.archived_at is not None,
        "archivedAt": c.archived_at.isoformat() if c.archived_at else None,
        "version": c.version,
        "createdAt": c.created_at.isoformat(),
        "updatedAt": c.updated_at.isoformat(),
    }


def create_customer(
    *,
    tenant_id: str,
    user_id: str,
    subscription: EffectiveSubscription,
    payload: CustomerCreateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        consume_quota(
            s,
            tenant_id=tenant_id,
            subscription=subscription,
            metric_key="customers_total",
            limit_key="max_customers",
            delta=1,
            period_key="total",
        )

        # Non-blocking duplicate phone/email detection warning.
        dup_clauses = []
        if payload.phone_e164:
            dup_clauses.append(Customer.phone_e164 == payload.phone_e164)
        if payload.email:
            dup_clauses.append(Customer.email == payload.email)
        duplicates: list[dict[str, str]] = []
        if dup_clauses:
            matches = (
                s.execute(
                    select(Customer.id, Customer.full_name, Customer.phone_e164, Customer.email)
                    .where(Customer.archived_at.is_(None), or_(*dup_clauses))
                    .limit(5)
                )
                .all()
            )
            duplicates = [
                {
                    "id": m.id,
                    "fullName": m.full_name,
                    "phoneE164": m.phone_e164 or "",
                    "email": m.email or "",
                }
                for m in matches
            ]

        row = Customer(
            id=new_uuid(),
            full_name=payload.full_name,
            phone_e164=payload.phone_e164,
            alt_phone_e164=payload.alt_phone_e164,
            email=payload.email,
            address_line1=payload.address_line1,
            address_line2=payload.address_line2,
            city=payload.city,
            state_name=payload.state_name,
            state_code=payload.state_code,
            postal_code=payload.postal_code,
            gstin=payload.gstin,
            source_note=payload.source_note,
            notes=payload.notes,
        )
        s.add(row)
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="customer.created",
            resource_type="customer",
            resource_id=row.id,
            outcome="SUCCESS",
            after={"fullName": row.full_name, "email": row.email, "phoneE164": row.phone_e164},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        data = _serialize_customer(row)
        data["duplicateWarning"] = {"exists": bool(duplicates), "matches": duplicates}
        return data


def list_customers(
    tenant_id: str,
    *,
    q: str | None = None,
    status_filter: str = "active",
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with tenant_session(tenant_id, auto_commit=False) as s:
        stmt = select(Customer)
        if status_filter == "active":
            stmt = stmt.where(Customer.archived_at.is_(None))
        elif status_filter == "archived":
            stmt = stmt.where(Customer.archived_at.is_not(None))
        if q and q.strip():
            pat = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Customer.full_name.ilike(pat),
                    Customer.phone_e164.ilike(pat),
                    Customer.email.ilike(pat),
                )
            )

        rows = (
            s.execute(
                stmt.order_by(Customer.created_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )
        return {
            "items": [_serialize_customer(r) for r in rows],
            "limit": bounded_limit,
            "offset": bounded_offset,
        }


def get_customer(tenant_id: str, customer_id: str) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        row = s.execute(select(Customer).where(Customer.id == customer_id)).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Customer not found.")
        return _serialize_customer(row)


def update_customer(
    *,
    tenant_id: str,
    user_id: str,
    customer_id: str,
    payload: CustomerUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Customer).where(Customer.id == customer_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Customer not found.")
        if row.version != payload.expected_version:
            raise ConflictError(
                "Customer was modified by another request. Reload and retry.",
                code="STALE_VERSION",
            )

        updates = payload.model_dump(exclude_unset=True, exclude={"expected_version"})
        for field, value in updates.items():
            setattr(row, field, value)
        row.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="customer.updated",
            resource_type="customer",
            resource_id=row.id,
            outcome="SUCCESS",
            after=updates,
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_customer(row)


def archive_customer(
    *,
    tenant_id: str,
    user_id: str,
    customer_id: str,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Customer).where(Customer.id == customer_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Customer not found.")
        if row.archived_at is None:
            row.archived_at = utcnow()
            row.version += 1
            decrement_usage_counter(
                s, tenant_id=tenant_id, metric_key="customers_total", delta=1, period_key="total"
            )
            write_audit_log(
                s,
                actor_type="STUDIO_OWNER",
                actor_id=user_id,
                tenant_id=tenant_id,
                action="customer.archived",
                resource_type="customer",
                resource_id=row.id,
                outcome="SUCCESS",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        return _serialize_customer(row)


def restore_customer(
    *,
    tenant_id: str,
    user_id: str,
    subscription: EffectiveSubscription,
    customer_id: str,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Customer).where(Customer.id == customer_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Customer not found.")
        if row.archived_at is not None:
            consume_quota(
                s,
                tenant_id=tenant_id,
                subscription=subscription,
                metric_key="customers_total",
                limit_key="max_customers",
                delta=1,
                period_key="total",
            )
            row.archived_at = None
            row.version += 1
            write_audit_log(
                s,
                actor_type="STUDIO_OWNER",
                actor_id=user_id,
                tenant_id=tenant_id,
                action="customer.restored",
                resource_type="customer",
                resource_id=row.id,
                outcome="SUCCESS",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        return _serialize_customer(row)


def get_customer_summary(tenant_id: str, customer_id: str) -> dict[str, Any]:
    """Return customer ledger summary (bookings, orders, invoices, payments totals)."""
    with tenant_session(tenant_id, auto_commit=False) as s:
        customer = s.execute(
            select(Customer).where(Customer.id == customer_id)
        ).scalar_one_or_none()
        if customer is None:
            raise NotFoundError("Customer not found.")

        booking_agg = s.execute(
            select(
                func.count(),
                func.coalesce(func.sum(Booking.estimated_total_minor), 0),
            ).where(Booking.customer_id == customer_id, Booking.archived_at.is_(None))
        ).one()

        order_status_rows = s.execute(
            select(Order.status, func.count())
            .where(Order.customer_id == customer_id, Order.archived_at.is_(None))
            .group_by(Order.status)
        ).all()
        orders_by_status = {status: int(cnt) for status, cnt in order_status_rows}

        inv_agg = s.execute(
            select(
                func.count(),
                func.coalesce(func.sum(Invoice.grand_total_minor), 0),
                func.coalesce(func.sum(Invoice.paid_minor), 0),
                func.coalesce(func.sum(Invoice.balance_due_minor), 0),
            ).where(
                Invoice.customer_id == customer_id,
                Invoice.status.in_(["issued", "partially_paid", "paid"]),
                Invoice.invoice_type != "credit_note",
            )
        ).one()

        pay_rows = s.execute(
            select(
                Payment.payment_type,
                func.coalesce(func.sum(Payment.amount_minor), 0),
            )
            .where(Payment.customer_id == customer_id)
            .group_by(Payment.payment_type)
        ).all()
        pay_map = {ptype: int(total) for ptype, total in pay_rows}
        gross_received = pay_map.get("payment", 0) + pay_map.get("advance", 0)
        refunds = pay_map.get("refund", 0) + pay_map.get("reversal", 0)

        recent_bookings = (
            s.execute(
                select(Booking)
                .where(Booking.customer_id == customer_id, Booking.archived_at.is_(None))
                .order_by(Booking.event_start_at.desc())
                .limit(10)
            )
            .scalars()
            .all()
        )
        recent_orders = (
            s.execute(
                select(Order)
                .where(Order.customer_id == customer_id, Order.archived_at.is_(None))
                .order_by(Order.created_at.desc())
                .limit(10)
            )
            .scalars()
            .all()
        )

        return {
            "customer": _serialize_customer(customer),
            "bookings": {
                "count": int(booking_agg[0]),
                "estimatedTotalMinor": int(booking_agg[1]),
                "recent": [
                    {
                        "id": b.id,
                        "bookingNumber": b.booking_number,
                        "title": b.title,
                        "status": b.status,
                        "eventStartAt": b.event_start_at.isoformat(),
                    }
                    for b in recent_bookings
                ],
            },
            "orders": {
                "count": sum(orders_by_status.values()),
                "byStatus": orders_by_status,
                "recent": [
                    {
                        "id": o.id,
                        "orderNumber": o.order_number,
                        "status": o.status,
                        "orderDate": o.order_date.isoformat(),
                        "dueDate": o.due_date.isoformat() if o.due_date else None,
                    }
                    for o in recent_orders
                ],
            },
            "invoices": {
                "count": int(inv_agg[0]),
                "totalBilledMinor": int(inv_agg[1]),
                "totalPaidMinor": int(inv_agg[2]),
                "balanceDueMinor": int(inv_agg[3]),
            },
            "payments": {
                "grossReceivedMinor": gross_received,
                "refundedOrReversedMinor": refunds,
                "netReceivedMinor": gross_received - refunds,
            },
        }
