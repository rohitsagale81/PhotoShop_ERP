"""Service layer for tenant-scoped services & packages catalog."""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select

from app.core.audit import write_audit_log
from app.core.exceptions import ConflictError, NotFoundError
from app.core.tenant_utils import decrement_usage_counter
from app.db.base import new_uuid, utcnow
from app.db.models import Service
from app.db.session import tenant_session
from app.modules.services.schemas import (
    ServiceCreateRequest,
    ServiceToggleActiveRequest,
    ServiceUpdateRequest,
)
from app.modules.subscriptions.guards import EffectiveSubscription, consume_quota


def _serialize_service(s: Service) -> dict[str, Any]:
    return {
        "id": s.id,
        "tenantId": s.tenant_id,
        "itemType": s.item_type,
        "name": s.name,
        "code": s.code,
        "category": s.category,
        "description": s.description,
        "defaultPriceMinor": s.default_price_minor,
        "unitLabel": s.unit_label,
        "hsnSacCode": s.hsn_sac_code,
        "taxRateBps": s.tax_rate_bps,
        "defaultDurationMin": s.default_duration_min,
        "isActive": s.is_active,
        "isArchived": s.archived_at is not None,
        "version": s.version,
        "createdAt": s.created_at.isoformat(),
        "updatedAt": s.updated_at.isoformat(),
    }


def create_service(
    *,
    tenant_id: str,
    user_id: str,
    subscription: EffectiveSubscription,
    payload: ServiceCreateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        consume_quota(
            s,
            tenant_id=tenant_id,
            subscription=subscription,
            metric_key="catalog_total",
            limit_key="max_catalog_items",
            delta=1,
            period_key="total",
        )
        row = Service(
            id=new_uuid(),
            item_type=payload.item_type,
            name=payload.name,
            code=payload.code,
            category=payload.category,
            description=payload.description,
            default_price_minor=payload.default_price_minor,
            unit_label=payload.unit_label,
            hsn_sac_code=payload.hsn_sac_code,
            tax_rate_bps=payload.tax_rate_bps,
            default_duration_min=payload.default_duration_min,
            is_active=payload.is_active,
        )
        s.add(row)
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="service.created",
            resource_type="service",
            resource_id=row.id,
            outcome="SUCCESS",
            after={"name": row.name, "itemType": row.item_type, "priceMinor": row.default_price_minor},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_service(row)


def list_services(
    tenant_id: str,
    *,
    q: str | None = None,
    item_type: str | None = None,
    category: str | None = None,
    is_active: bool | None = None,
    status_filter: str = "active",
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with tenant_session(tenant_id, auto_commit=False) as s:
        stmt = select(Service)
        if status_filter == "active":
            stmt = stmt.where(Service.archived_at.is_(None))
        elif status_filter == "archived":
            stmt = stmt.where(Service.archived_at.is_not(None))
        if item_type:
            stmt = stmt.where(Service.item_type == item_type)
        if category:
            stmt = stmt.where(Service.category == category)
        if is_active is not None:
            stmt = stmt.where(Service.is_active.is_(is_active))
        if q and q.strip():
            pat = f"%{q.strip()}%"
            stmt = stmt.where(or_(Service.name.ilike(pat), Service.code.ilike(pat)))

        rows = (
            s.execute(
                stmt.order_by(Service.name.asc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )
        return {
            "items": [_serialize_service(r) for r in rows],
            "limit": bounded_limit,
            "offset": bounded_offset,
        }


def get_service(tenant_id: str, service_id: str) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        row = s.execute(select(Service).where(Service.id == service_id)).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Service not found.")
        return _serialize_service(row)


def update_service(
    *,
    tenant_id: str,
    user_id: str,
    service_id: str,
    payload: ServiceUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Service).where(Service.id == service_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Service not found.")
        if row.version != payload.expected_version:
            raise ConflictError(
                "Service was modified by another request. Reload and retry.",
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
            action="service.updated",
            resource_type="service",
            resource_id=row.id,
            outcome="SUCCESS",
            after=updates,
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_service(row)


def toggle_service_active(
    *,
    tenant_id: str,
    user_id: str,
    service_id: str,
    payload: ServiceToggleActiveRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Service).where(Service.id == service_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Service not found.")
        if row.version != payload.expected_version:
            raise ConflictError("Service version conflict.", code="STALE_VERSION")
        row.is_active = payload.is_active
        row.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="service.active_toggled",
            resource_type="service",
            resource_id=row.id,
            outcome="SUCCESS",
            after={"isActive": row.is_active},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_service(row)


def archive_service(
    *,
    tenant_id: str,
    user_id: str,
    service_id: str,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Service).where(Service.id == service_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Service not found.")
        if row.archived_at is None:
            row.archived_at = utcnow()
            row.is_active = False
            row.version += 1
            decrement_usage_counter(
                s, tenant_id=tenant_id, metric_key="catalog_total", delta=1, period_key="total"
            )
            write_audit_log(
                s,
                actor_type="STUDIO_OWNER",
                actor_id=user_id,
                tenant_id=tenant_id,
                action="service.archived",
                resource_type="service",
                resource_id=row.id,
                outcome="SUCCESS",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        return _serialize_service(row)


def restore_service(
    *,
    tenant_id: str,
    user_id: str,
    subscription: EffectiveSubscription,
    service_id: str,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Service).where(Service.id == service_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Service not found.")
        if row.archived_at is not None:
            consume_quota(
                s,
                tenant_id=tenant_id,
                subscription=subscription,
                metric_key="catalog_total",
                limit_key="max_catalog_items",
                delta=1,
                period_key="total",
            )
            row.archived_at = None
            row.is_active = True
            row.version += 1
            write_audit_log(
                s,
                actor_type="STUDIO_OWNER",
                actor_id=user_id,
                tenant_id=tenant_id,
                action="service.restored",
                resource_type="service",
                resource_id=row.id,
                outcome="SUCCESS",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        return _serialize_service(row)
