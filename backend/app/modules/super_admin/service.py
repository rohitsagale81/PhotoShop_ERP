"""Super Admin control-plane service (zero routine tenant customer PII dumps)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.core.audit import write_audit_log
from app.core.config import get_settings
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.core.idempotency import (
    check_or_reserve_idempotency,
    complete_idempotency,
    compute_request_hash,
)
from app.db.base import new_uuid, utcnow
from app.db.models import (
    PlanEntitlement,
    RefreshTokenFamily,
    StudioSignupRequest,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
    SupportTicket,
    Tenant,
    TenantSubscription,
    UsageCounter,
    User,
)
from app.db.session import control_plane_session
from app.modules.auth.service import provision_tenant_from_signup_request
from app.modules.subscriptions.billing_utils import (
    compute_fy_label,
    compute_saas_gst_totals,
    next_saas_invoice_number,
)
from app.modules.subscriptions.guards import (
    invalidate_all_entitlement_caches,
    invalidate_entitlement_cache,
)
from app.modules.super_admin.schemas import (
    ManualSubscriptionActivateRequest,
    PlanCreateRequest,
    PlanEntitlementInput,
    PlanUpdateRequest,
    SignupRequestApproveRequest,
    SignupRequestRejectRequest,
    SubscriptionExtendRequest,
    TenantReactivateRequest,
    TenantSuspendRequest,
)


def _serialize_plan_entitlements(rows: list[PlanEntitlement]) -> list[dict[str, Any]]:
    return [
        {
            "id": r.id,
            "featureKey": r.feature_key,
            "valueType": r.value_type,
            "boolValue": r.bool_value,
            "intValue": r.int_value,
            "textValue": r.text_value,
        }
        for r in sorted(rows, key=lambda item: item.feature_key)
    ]


def _upsert_entitlements(session, plan_id: str, items: list[PlanEntitlementInput]) -> None:
    existing = {
        row.feature_key: row
        for row in session.execute(
            select(PlanEntitlement).where(PlanEntitlement.plan_id == plan_id)
        )
        .scalars()
        .all()
    }
    for item in items:
        row = existing.get(item.feature_key)
        if row is None:
            session.add(
                PlanEntitlement(
                    id=new_uuid(),
                    plan_id=plan_id,
                    feature_key=item.feature_key,
                    value_type=item.value_type,
                    bool_value=item.bool_value if item.value_type == "boolean" else None,
                    int_value=item.int_value if item.value_type == "integer_limit" else None,
                    text_value=item.text_value if item.value_type == "text" else None,
                )
            )
        else:
            row.value_type = item.value_type
            row.bool_value = item.bool_value if item.value_type == "boolean" else None
            row.int_value = item.int_value if item.value_type == "integer_limit" else None
            row.text_value = item.text_value if item.value_type == "text" else None


def list_tenants(
    *,
    admin_id: str,
    search: str | None = None,
    status_filter: str | None = None,
    plan_code: str | None = None,
    limit: int = 25,
    offset: int = 0,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """List operational tenant metadata only (NO customer PII, NO password hashes)."""
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with control_plane_session(reason="super_admin_list_tenants", auto_commit=True) as s:
        stmt = (
            select(Tenant, TenantSubscription, SubscriptionPlan)
            .outerjoin(
                TenantSubscription,
                (TenantSubscription.tenant_id == Tenant.id)
                & (TenantSubscription.is_current.is_(True)),
            )
            .outerjoin(SubscriptionPlan, SubscriptionPlan.id == TenantSubscription.plan_id)
        )
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(or_(Tenant.name.ilike(pattern), Tenant.slug.ilike(pattern)))
        if status_filter:
            stmt = stmt.where(Tenant.status == status_filter)
        if plan_code:
            stmt = stmt.where(SubscriptionPlan.code == plan_code)

        rows = (
            s.execute(
                stmt.order_by(Tenant.created_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .all()
        )

        items = [
            {
                "id": tenant.id,
                "name": tenant.name,
                "slug": tenant.slug,
                "status": tenant.status,
                "countryCode": tenant.country_code,
                "defaultCurrency": tenant.default_currency,
                "timezone": tenant.timezone,
                "createdAt": tenant.created_at.isoformat(),
                "suspendedAt": tenant.suspended_at.isoformat() if tenant.suspended_at else None,
                "subscription": (
                    {
                        "id": sub.id,
                        "status": sub.status,
                        "planCode": plan.code if plan else None,
                        "planName": plan.name if plan else None,
                        "trialEndsAt": sub.trial_ends_at.isoformat() if sub.trial_ends_at else None,
                        "currentPeriodEnd": (
                            sub.current_period_end.isoformat() if sub.current_period_end else None
                        ),
                        "graceEndsAt": sub.grace_ends_at.isoformat() if sub.grace_ends_at else None,
                    }
                    if sub is not None
                    else None
                ),
            }
            for tenant, sub, plan in rows
        ]

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            action="admin.tenants_listed",
            resource_type="tenant",
            outcome="SUCCESS",
            after={"count": len(items), "statusFilter": status_filter, "planCode": plan_code},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return {"items": items, "limit": bounded_limit, "offset": bounded_offset}


def inspect_tenant(
    *,
    admin_id: str,
    tenant_id: str,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Inspect single tenant operational metadata & aggregate usage counters (no PII dump)."""
    with control_plane_session(reason="super_admin_inspect_tenant", auto_commit=True) as s:
        tenant = s.get(Tenant, tenant_id)
        if tenant is None:
            raise NotFoundError("Tenant not found.")

        sub_row = s.execute(
            select(TenantSubscription, SubscriptionPlan)
            .join(SubscriptionPlan, SubscriptionPlan.id == TenantSubscription.plan_id)
            .where(
                TenantSubscription.tenant_id == tenant.id,
                TenantSubscription.is_current.is_(True),
            )
        ).first()

        counters = (
            s.execute(select(UsageCounter).where(UsageCounter.tenant_id == tenant.id))
            .scalars()
            .all()
        )
        owner_meta = s.execute(
            select(User.id, User.status, User.last_login_at, User.email_verified_at)
            .where(
                User.tenant_id == tenant.id,
                User.role == "STUDIO_OWNER",
                User.status != "archived",
            )
            .limit(1)
        ).first()

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            tenant_id=tenant.id,
            action="admin.tenant_inspected",
            resource_type="tenant",
            resource_id=tenant.id,
            outcome="SUCCESS",
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        return {
            "id": tenant.id,
            "name": tenant.name,
            "slug": tenant.slug,
            "status": tenant.status,
            "suspensionReason": tenant.suspension_reason,
            "suspendedAt": tenant.suspended_at.isoformat() if tenant.suspended_at else None,
            "countryCode": tenant.country_code,
            "defaultCurrency": tenant.default_currency,
            "timezone": tenant.timezone,
            "createdAt": tenant.created_at.isoformat(),
            "ownerPosture": (
                {
                    "userId": owner_meta.id,
                    "status": owner_meta.status,
                    "emailVerified": owner_meta.email_verified_at is not None,
                    "lastLoginAt": (
                        owner_meta.last_login_at.isoformat() if owner_meta.last_login_at else None
                    ),
                }
                if owner_meta is not None
                else None
            ),
            "subscription": (
                {
                    "id": sub_row[0].id,
                    "status": sub_row[0].status,
                    "planId": sub_row[1].id,
                    "planCode": sub_row[1].code,
                    "planName": sub_row[1].name,
                    "planVersion": sub_row[0].plan_version,
                    "billingProvider": sub_row[0].billing_provider,
                    "trialEndsAt": (
                        sub_row[0].trial_ends_at.isoformat() if sub_row[0].trial_ends_at else None
                    ),
                    "currentPeriodStart": (
                        sub_row[0].current_period_start.isoformat()
                        if sub_row[0].current_period_start
                        else None
                    ),
                    "currentPeriodEnd": (
                        sub_row[0].current_period_end.isoformat()
                        if sub_row[0].current_period_end
                        else None
                    ),
                    "graceEndsAt": (
                        sub_row[0].grace_ends_at.isoformat() if sub_row[0].grace_ends_at else None
                    ),
                }
                if sub_row is not None
                else None
            ),
            "usageCounters": [
                {
                    "metricKey": c.metric_key,
                    "periodKey": c.period_key,
                    "currentValue": c.current_value,
                }
                for c in counters
            ],
        }


def suspend_tenant(
    *,
    admin_id: str,
    tenant_id: str,
    payload: TenantSuspendRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Suspend tenant, revoke all active refresh families, bump token_version & evict cache."""
    now = utcnow()
    with control_plane_session(reason="super_admin_suspend_tenant", auto_commit=True) as s:
        tenant = s.execute(
            select(Tenant).where(Tenant.id == tenant_id).with_for_update()
        ).scalar_one_or_none()
        if tenant is None:
            raise NotFoundError("Tenant not found.")

        before_state = {"tenantStatus": tenant.status}
        tenant.status = "suspended"
        tenant.suspension_reason = payload.reason
        tenant.suspended_at = now
        tenant.version += 1

        sub = s.execute(
            select(TenantSubscription)
            .where(
                TenantSubscription.tenant_id == tenant.id,
                TenantSubscription.is_current.is_(True),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if sub is not None:
            before_state["subscriptionStatus"] = sub.status
            sub.status = "suspended"
            sub.version += 1

        # Instant JWT revocation + refresh session family invalidation.
        s.execute(
            update(User)
            .where(User.tenant_id == tenant.id)
            .values(token_version=User.token_version + 1)
        )
        s.execute(
            update(RefreshTokenFamily)
            .where(
                RefreshTokenFamily.tenant_id == tenant.id,
                RefreshTokenFamily.revoked_at.is_(None),
            )
            .values(revoked_at=now, revoked_reason="tenant_suspended")
        )

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            tenant_id=tenant.id,
            action="admin.tenant_suspended",
            resource_type="tenant",
            resource_id=tenant.id,
            outcome="SUCCESS",
            reason=payload.reason,
            before=before_state,
            after={
                "tenantStatus": "suspended",
                "subscriptionStatus": sub.status if sub else None,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    invalidate_entitlement_cache(tenant_id)
    return {"tenantId": tenant_id, "status": "suspended", "suspendedAt": now.isoformat()}


def reactivate_tenant(
    *,
    admin_id: str,
    tenant_id: str,
    payload: TenantReactivateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Reactivate suspended tenant, restore valid subscription status & evict cache."""
    now = utcnow()
    with control_plane_session(reason="super_admin_reactivate_tenant", auto_commit=True) as s:
        tenant = s.execute(
            select(Tenant).where(Tenant.id == tenant_id).with_for_update()
        ).scalar_one_or_none()
        if tenant is None:
            raise NotFoundError("Tenant not found.")

        before_state = {"tenantStatus": tenant.status}
        tenant.status = "active"
        tenant.suspension_reason = None
        tenant.suspended_at = None
        tenant.version += 1

        sub = s.execute(
            select(TenantSubscription)
            .where(
                TenantSubscription.tenant_id == tenant.id,
                TenantSubscription.is_current.is_(True),
            )
            .with_for_update()
        ).scalar_one_or_none()
        restored_sub_status = None
        if sub is not None:
            before_state["subscriptionStatus"] = sub.status
            if payload.restore_subscription_status is not None:
                sub.status = payload.restore_subscription_status
            elif sub.current_period_end and sub.current_period_end > now:
                sub.status = "active"
            elif sub.trial_ends_at and sub.trial_ends_at > now:
                sub.status = "trialing"
            else:
                sub.status = "expired"
            sub.version += 1
            restored_sub_status = sub.status

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            tenant_id=tenant.id,
            action="admin.tenant_reactivated",
            resource_type="tenant",
            resource_id=tenant.id,
            outcome="SUCCESS",
            reason=payload.reason,
            before=before_state,
            after={"tenantStatus": "active", "subscriptionStatus": restored_sub_status},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    invalidate_entitlement_cache(tenant_id)
    return {
        "tenantId": tenant_id,
        "status": "active",
        "subscriptionStatus": restored_sub_status,
    }


def list_all_plans() -> list[dict[str, Any]]:
    with control_plane_session(reason="super_admin_list_plans", auto_commit=False) as s:
        plans = (
            s.execute(
                select(SubscriptionPlan).order_by(
                    SubscriptionPlan.sort_order.asc(),
                    SubscriptionPlan.plan_version.desc(),
                )
            )
            .scalars()
            .all()
        )
        ent_rows = (
            s.execute(
                select(PlanEntitlement).where(
                    PlanEntitlement.plan_id.in_([p.id for p in plans])
                )
            )
            .scalars()
            .all()
            if plans
            else []
        )
        by_plan: dict[str, list[PlanEntitlement]] = {p.id: [] for p in plans}
        for e in ent_rows:
            by_plan[e.plan_id].append(e)

        return [
            {
                "id": p.id,
                "code": p.code,
                "name": p.name,
                "description": p.description,
                "billingInterval": p.billing_interval,
                "planVersion": p.plan_version,
                "priceMinor": p.price_minor,
                "taxRateBps": p.tax_rate_bps,
                "currency": p.currency,
                "isPublic": p.is_public,
                "isActive": p.is_active,
                "sortOrder": p.sort_order,
                "entitlements": _serialize_plan_entitlements(by_plan[p.id]),
            }
            for p in plans
        ]


def create_plan(
    *,
    admin_id: str,
    payload: PlanCreateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with control_plane_session(reason="super_admin_create_plan", auto_commit=True) as s:
        plan = SubscriptionPlan(
            id=new_uuid(),
            code=payload.code,
            name=payload.name,
            description=payload.description,
            billing_interval=payload.billing_interval,
            plan_version=payload.plan_version,
            price_minor=payload.price_minor,
            tax_rate_bps=payload.tax_rate_bps,
            currency=payload.currency.upper(),
            is_public=payload.is_public,
            is_active=payload.is_active,
            sort_order=payload.sort_order,
        )
        try:
            s.add(plan)
            s.flush()
            if payload.entitlements:
                _upsert_entitlements(s, plan.id, payload.entitlements)
                s.flush()
        except IntegrityError as exc:
            s.rollback()
            raise ConflictError(
                "A plan with this code, billing interval, and version already exists.",
                code="DUPLICATE_KEY",
            ) from exc

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            action="admin.plan_created",
            resource_type="subscription_plan",
            resource_id=plan.id,
            outcome="SUCCESS",
            after={
                "code": plan.code,
                "billingInterval": plan.billing_interval,
                "planVersion": plan.plan_version,
                "priceMinor": plan.price_minor,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        ents = (
            s.execute(select(PlanEntitlement).where(PlanEntitlement.plan_id == plan.id))
            .scalars()
            .all()
        )
        result = {
            "id": plan.id,
            "code": plan.code,
            "name": plan.name,
            "billingInterval": plan.billing_interval,
            "planVersion": plan.plan_version,
            "priceMinor": plan.price_minor,
            "taxRateBps": plan.tax_rate_bps,
            "currency": plan.currency,
            "isPublic": plan.is_public,
            "isActive": plan.is_active,
            "entitlements": _serialize_plan_entitlements(ents),
        }

    invalidate_all_entitlement_caches()
    return result


def update_plan(
    *,
    admin_id: str,
    plan_id: str,
    payload: PlanUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with control_plane_session(reason="super_admin_update_plan", auto_commit=True) as s:
        plan = s.execute(
            select(SubscriptionPlan).where(SubscriptionPlan.id == plan_id).with_for_update()
        ).scalar_one_or_none()
        if plan is None:
            raise NotFoundError("Subscription plan not found.")

        before = {"priceMinor": plan.price_minor, "isActive": plan.is_active}
        if payload.name is not None:
            plan.name = payload.name
        if payload.description is not None:
            plan.description = payload.description
        if payload.price_minor is not None:
            plan.price_minor = payload.price_minor
        if payload.tax_rate_bps is not None:
            plan.tax_rate_bps = payload.tax_rate_bps
        if payload.is_public is not None:
            plan.is_public = payload.is_public
        if payload.is_active is not None:
            plan.is_active = payload.is_active
        if payload.sort_order is not None:
            plan.sort_order = payload.sort_order
        if payload.entitlements is not None:
            _upsert_entitlements(s, plan.id, payload.entitlements)
        s.flush()

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            action="admin.plan_updated",
            resource_type="subscription_plan",
            resource_id=plan.id,
            outcome="SUCCESS",
            before=before,
            after={
                "priceMinor": plan.price_minor,
                "isActive": plan.is_active,
                "entitlementsUpdated": payload.entitlements is not None,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        ents = (
            s.execute(select(PlanEntitlement).where(PlanEntitlement.plan_id == plan.id))
            .scalars()
            .all()
        )
        result = {
            "id": plan.id,
            "code": plan.code,
            "name": plan.name,
            "billingInterval": plan.billing_interval,
            "planVersion": plan.plan_version,
            "priceMinor": plan.price_minor,
            "taxRateBps": plan.tax_rate_bps,
            "currency": plan.currency,
            "isPublic": plan.is_public,
            "isActive": plan.is_active,
            "entitlements": _serialize_plan_entitlements(ents),
        }

    invalidate_all_entitlement_caches()
    return result


def manual_activate_subscription(
    *,
    admin_id: str,
    payload: ManualSubscriptionActivateRequest,
    idempotency_key: str | None,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Activate/renew/extend a SaaS subscription after manual NEFT/IMPS/UPI bank verification."""
    settings = get_settings()
    now = utcnow()
    paid_at = payload.paid_at.replace(tzinfo=None) if payload.paid_at else now

    with control_plane_session(reason="super_admin_manual_saas_activate", auto_commit=True) as s:
        idem_res = None
        if idempotency_key:
            req_hash = compute_request_hash(payload.model_dump(by_alias=True, mode="json"))
            idem_res = check_or_reserve_idempotency(
                s,
                scope="admin_saas_activate",
                tenant_id=payload.tenant_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
            )
            if idem_res.is_replay and idem_res.cached_body is not None:
                return idem_res.cached_body, True

        tenant = s.execute(
            select(Tenant).where(Tenant.id == payload.tenant_id).with_for_update()
        ).scalar_one_or_none()
        if tenant is None:
            raise NotFoundError("Tenant not found.")

        plan = s.get(SubscriptionPlan, payload.plan_id)
        if plan is None:
            raise NotFoundError("Subscription plan not found.")

        sub = s.execute(
            select(TenantSubscription)
            .where(
                TenantSubscription.tenant_id == tenant.id,
                TenantSubscription.is_current.is_(True),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if sub is None:
            raise BusinessRuleError("Tenant has no current subscription record.")

        days = payload.period_days or (365 if plan.billing_interval == "yearly" else 30)
        # Preserve remaining paid days when renewing early on the active subscription.
        base_start = (
            sub.current_period_end
            if sub.status == "active" and sub.current_period_end and sub.current_period_end > now
            else now
        )
        new_period_end = base_start + timedelta(days=days)
        new_grace_end = new_period_end + timedelta(days=settings.GRACE_PERIOD_DAYS)
        new_read_only_end = new_grace_end + timedelta(days=settings.READ_ONLY_EXPIRED_DAYS)

        totals = compute_saas_gst_totals(
            subtotal_minor=plan.price_minor,
            discount_minor=payload.discount_minor,
            tax_rate_bps=plan.tax_rate_bps,
            is_inter_state=payload.is_inter_state,
        )
        captured_amount = (
            payload.amount_minor if payload.amount_minor is not None else totals.grand_total_minor
        )

        # Settle an existing unpaid SaaS invoice if supplied, else generate a new SAAS FY invoice.
        if payload.existing_invoice_id:
            saas_inv = s.execute(
                select(SubscriptionInvoice)
                .where(
                    SubscriptionInvoice.id == payload.existing_invoice_id,
                    SubscriptionInvoice.tenant_id == tenant.id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if saas_inv is None:
                raise NotFoundError("Referenced SaaS invoice not found for tenant.")
            saas_inv.paid_minor += captured_amount
            saas_inv.status = "paid" if saas_inv.paid_minor >= saas_inv.grand_total_minor else "issued"
            saas_inv.paid_at = paid_at if saas_inv.status == "paid" else saas_inv.paid_at
        else:
            fy = compute_fy_label(now, settings.DEFAULT_TIMEZONE, fy_start_month=4)
            inv_num = next_saas_invoice_number(s, fy)
            saas_inv = SubscriptionInvoice(
                id=new_uuid(),
                tenant_id=tenant.id,
                subscription_id=sub.id,
                invoice_number=inv_num,
                fiscal_year=fy,
                status="paid" if captured_amount >= totals.grand_total_minor else "issued",
                currency=plan.currency,
                subtotal_minor=totals.subtotal_minor,
                discount_minor=totals.discount_minor,
                taxable_minor=totals.taxable_minor,
                cgst_minor=totals.cgst_minor,
                sgst_minor=totals.sgst_minor,
                igst_minor=totals.igst_minor,
                tax_minor=totals.tax_minor,
                grand_total_minor=totals.grand_total_minor,
                paid_minor=captured_amount,
                due_date=now.date(),
                issued_at=now,
                paid_at=paid_at if captured_amount >= totals.grand_total_minor else None,
                billing_snapshot_json={
                    "tenantName": tenant.name,
                    "planCode": plan.code,
                    "planName": plan.name,
                    "billingInterval": plan.billing_interval,
                    "planVersion": plan.plan_version,
                    "periodDays": days,
                    "provider": "manual",
                    "referenceNumber": payload.reference_number,
                },
                notes=payload.notes,
                created_by_admin_id=admin_id,
            )
            s.add(saas_inv)
            s.flush()

        saas_pay = SubscriptionPayment(
            id=new_uuid(),
            tenant_id=tenant.id,
            subscription_invoice_id=saas_inv.id,
            subscription_id=sub.id,
            payment_provider="manual",
            payment_mode=payload.payment_mode,
            amount_minor=captured_amount,
            currency=plan.currency,
            status="captured",
            reference_number=payload.reference_number,
            paid_at=paid_at,
            recorded_by_admin_id=admin_id,
            notes=payload.notes,
        )
        s.add(saas_pay)

        before_sub = {"status": sub.status, "planId": sub.plan_id}
        sub.plan_id = plan.id
        sub.plan_version = plan.plan_version
        sub.status = "active"
        sub.billing_provider = "manual"
        sub.current_period_start = base_start if base_start == now else sub.current_period_start
        sub.current_period_end = new_period_end
        sub.grace_ends_at = new_grace_end
        sub.read_only_ends_at = new_read_only_end
        sub.cancel_at_period_end = False
        sub.cancelled_at = None
        if payload.entitlement_overrides is not None:
            sub.entitlement_overrides_json = payload.entitlement_overrides
            sub.override_reason = payload.override_reason
            sub.override_expires_at = (
                payload.override_expires_at.replace(tzinfo=None)
                if payload.override_expires_at
                else None
            )
            sub.override_by_admin_id = admin_id
        sub.version += 1

        # Reactivate tenant automatically if suspended strictly due to payment expiry.
        if tenant.status == "suspended":
            tenant.status = "active"
            tenant.suspension_reason = None
            tenant.suspended_at = None
            tenant.version += 1

        s.flush()

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            tenant_id=tenant.id,
            action="admin.subscription_activated",
            resource_type="tenant_subscription",
            resource_id=sub.id,
            outcome="SUCCESS",
            reason=payload.notes or f"Manual activation ref {payload.reference_number}",
            before=before_sub,
            after={
                "status": "active",
                "planCode": plan.code,
                "invoiceNumber": saas_inv.invoice_number,
                "amountMinor": captured_amount,
                "referenceNumber": payload.reference_number,
                "currentPeriodEnd": new_period_end.isoformat(),
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        result = {
            "tenantId": tenant.id,
            "subscriptionId": sub.id,
            "status": sub.status,
            "planCode": plan.code,
            "planName": plan.name,
            "currentPeriodEnd": new_period_end.isoformat(),
            "graceEndsAt": new_grace_end.isoformat(),
            "subscriptionInvoice": {
                "id": saas_inv.id,
                "invoiceNumber": saas_inv.invoice_number,
                "status": saas_inv.status,
                "grandTotalMinor": saas_inv.grand_total_minor,
                "paidMinor": saas_inv.paid_minor,
            },
            "subscriptionPayment": {
                "id": saas_pay.id,
                "paymentMode": saas_pay.payment_mode,
                "amountMinor": saas_pay.amount_minor,
                "referenceNumber": saas_pay.reference_number,
            },
        }
        if idem_res is not None:
            complete_idempotency(s, idem_res.record, status_code=200, response_body=result)

    invalidate_entitlement_cache(payload.tenant_id)
    return result, False


def extend_subscription(
    *,
    admin_id: str,
    tenant_id: str,
    payload: SubscriptionExtendRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Extend trial/active/grace window without creating a fake payment record."""
    now = utcnow()
    with control_plane_session(reason="super_admin_extend_subscription", auto_commit=True) as s:
        sub = s.execute(
            select(TenantSubscription)
            .where(
                TenantSubscription.tenant_id == tenant_id,
                TenantSubscription.is_current.is_(True),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if sub is None:
            raise NotFoundError("Tenant subscription not found.")

        before = {"status": sub.status}
        sub.status = payload.target_status
        if payload.target_status == "trialing":
            anchor = sub.trial_ends_at if sub.trial_ends_at and sub.trial_ends_at > now else now
            sub.trial_ends_at = anchor + timedelta(days=payload.days)
            new_end = sub.trial_ends_at
        elif payload.target_status == "grace_period":
            anchor = sub.grace_ends_at if sub.grace_ends_at and sub.grace_ends_at > now else now
            sub.grace_ends_at = anchor + timedelta(days=payload.days)
            new_end = sub.grace_ends_at
        else:
            anchor = (
                sub.current_period_end
                if sub.current_period_end and sub.current_period_end > now
                else now
            )
            sub.current_period_end = anchor + timedelta(days=payload.days)
            new_end = sub.current_period_end
        sub.version += 1

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            tenant_id=tenant_id,
            action="admin.subscription_extended",
            resource_type="tenant_subscription",
            resource_id=sub.id,
            outcome="SUCCESS",
            reason=payload.reason,
            before=before,
            after={
                "status": sub.status,
                "daysAdded": payload.days,
                "newEnd": new_end.isoformat(),
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    invalidate_entitlement_cache(tenant_id)
    return {
        "tenantId": tenant_id,
        "subscriptionId": sub.id,
        "status": sub.status,
        "newEnd": new_end.isoformat(),
    }


def get_platform_kpis() -> dict[str, Any]:
    """Aggregate platform-only SaaS KPIs (zero tenant customer PII)."""
    now = utcnow()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    with control_plane_session(reason="super_admin_platform_kpis", auto_commit=False) as s:
        tenant_status_rows = s.execute(
            select(Tenant.status, func.count()).group_by(Tenant.status)
        ).all()
        tenants_by_status = {status: int(cnt) for status, cnt in tenant_status_rows}

        sub_status_rows = s.execute(
            select(TenantSubscription.status, func.count())
            .where(TenantSubscription.is_current.is_(True))
            .group_by(TenantSubscription.status)
        ).all()
        subs_by_status = {status: int(cnt) for status, cnt in sub_status_rows}

        total_revenue_minor = int(
            s.execute(
                select(func.coalesce(func.sum(SubscriptionPayment.amount_minor), 0)).where(
                    SubscriptionPayment.status == "captured"
                )
            ).scalar_one()
        )
        month_revenue_minor = int(
            s.execute(
                select(func.coalesce(func.sum(SubscriptionPayment.amount_minor), 0)).where(
                    SubscriptionPayment.status == "captured",
                    SubscriptionPayment.paid_at >= month_start,
                )
            ).scalar_one()
        )
        paid_invoices_count = int(
            s.execute(
                select(func.count())
                .select_from(SubscriptionInvoice)
                .where(SubscriptionInvoice.status == "paid")
            ).scalar_one()
        )
        refunded_minor = int(
            s.execute(
                select(func.coalesce(func.sum(SubscriptionPayment.amount_minor), 0)).where(
                    SubscriptionPayment.status == "refunded"
                )
            ).scalar_one()
        )
        pending_signup_requests = int(
            s.execute(
                select(func.count())
                .select_from(StudioSignupRequest)
                .where(StudioSignupRequest.status == "pending")
            ).scalar_one()
        )
        open_support_tickets = int(
            s.execute(
                select(func.count())
                .select_from(SupportTicket)
                .where(SupportTicket.status.in_(["open", "in_progress", "waiting_owner"]))
            ).scalar_one()
        )
        unread_support_tickets = int(
            s.execute(
                select(func.count())
                .select_from(SupportTicket)
                .where(
                    SupportTicket.status.in_(["open", "in_progress"]),
                    SupportTicket.last_reply_by == "STUDIO_OWNER",
                )
            ).scalar_one()
        )

        return {
            "tenants": {
                "total": sum(tenants_by_status.values()),
                "active": tenants_by_status.get("active", 0),
                "suspended": tenants_by_status.get("suspended", 0),
                "archived": tenants_by_status.get("archived", 0),
            },
            "subscriptionsByStatus": subs_by_status,
            "pendingSignupRequests": pending_signup_requests,
            "openSupportTickets": open_support_tickets,
            "unreadSupportTickets": unread_support_tickets,
            "saasRevenue": {
                "currency": "INR",
                "totalCapturedMinor": total_revenue_minor,
                "currentMonthCapturedMinor": month_revenue_minor,
                "refundedMinor": refunded_minor,
                "paidInvoiceCount": paid_invoices_count,
            },
        }


def _serialize_signup_request(row: StudioSignupRequest) -> dict[str, Any]:
    """Serialize signup request (NEVER exposes password_hash)."""
    return {
        "id": row.id,
        "studioName": row.studio_name,
        "ownerName": row.owner_name,
        "email": row.email,
        "phoneE164": row.phone_e164,
        "city": row.city,
        "requestedPlanCode": row.requested_plan_code,
        "billingCycle": row.billing_cycle,
        "notes": row.notes,
        "status": row.status,
        "rejectionReason": row.rejection_reason,
        "reviewedByAdminId": row.reviewed_by_admin_id,
        "reviewedAt": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "createdTenantId": row.created_tenant_id,
        "createdAt": row.created_at.isoformat(),
        "updatedAt": row.updated_at.isoformat(),
    }


def list_signup_requests(
    *,
    admin_id: str,
    status_filter: str | None = "pending",
    limit: int = 25,
    offset: int = 0,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with control_plane_session(reason="super_admin_list_signup_requests", auto_commit=True) as s:
        stmt = select(StudioSignupRequest)
        if status_filter and status_filter != "all":
            stmt = stmt.where(StudioSignupRequest.status == status_filter)

        rows = (
            s.execute(
                stmt.order_by(StudioSignupRequest.created_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )
        count_rows = s.execute(
            select(StudioSignupRequest.status, func.count()).group_by(StudioSignupRequest.status)
        ).all()
        counts_map = {st: int(cnt) for st, cnt in count_rows}

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            action="admin.signup_requests_listed",
            resource_type="studio_signup_request",
            outcome="SUCCESS",
            after={"statusFilter": status_filter or "all", "count": len(rows)},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        return {
            "items": [_serialize_signup_request(r) for r in rows],
            "counts": {
                "pending": counts_map.get("pending", 0),
                "approved": counts_map.get("approved", 0),
                "rejected": counts_map.get("rejected", 0),
                "all": sum(counts_map.values()),
            },
            "limit": bounded_limit,
            "offset": bounded_offset,
        }


def approve_signup_request(
    *,
    admin_id: str,
    signup_request_id: str,
    payload: SignupRequestApproveRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Atomically approve signup request and provision tenant + single STUDIO_OWNER."""
    now = utcnow()
    with control_plane_session(reason="super_admin_approve_signup_req", auto_commit=True) as s:
        req = s.execute(
            select(StudioSignupRequest)
            .where(StudioSignupRequest.id == signup_request_id)
            .with_for_update()
        ).scalar_one_or_none()
        if req is None:
            raise NotFoundError("Signup request not found.")
        if req.status != "pending":
            raise ConflictError(f"Signup request is already '{req.status}'.")

        existing_user = s.execute(
            select(User.id).where(User.email == req.email)
        ).scalar_one_or_none()
        if existing_user is not None:
            raise ConflictError(
                "A user account with this email already exists.",
                code="DUPLICATE_KEY",
            )

        tenant, user, sub = provision_tenant_from_signup_request(
            s,
            signup_req=req,
            admin_id=admin_id,
            plan_code_override=payload.plan_code_override,
            billing_cycle_override=payload.billing_cycle_override,
            trial_days_override=payload.trial_days,
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        req.status = "approved"
        req.created_tenant_id = tenant.id
        req.reviewed_by_admin_id = admin_id
        req.reviewed_at = now
        s.flush()

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            tenant_id=tenant.id,
            action="admin.signup_request_approved",
            resource_type="studio_signup_request",
            resource_id=req.id,
            outcome="SUCCESS",
            after={
                "email": req.email,
                "createdTenantId": tenant.id,
                "createdUserId": user.id,
                "subscriptionStatus": sub.status,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return {
            "request": _serialize_signup_request(req),
            "tenantId": tenant.id,
            "userId": user.id,
            "subscriptionStatus": sub.status,
        }


def reject_signup_request(
    *,
    admin_id: str,
    signup_request_id: str,
    payload: SignupRequestRejectRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Reject a pending signup request with mandatory audit reason."""
    now = utcnow()
    with control_plane_session(reason="super_admin_reject_signup_req", auto_commit=True) as s:
        req = s.execute(
            select(StudioSignupRequest)
            .where(StudioSignupRequest.id == signup_request_id)
            .with_for_update()
        ).scalar_one_or_none()
        if req is None:
            raise NotFoundError("Signup request not found.")
        if req.status != "pending":
            raise ConflictError(f"Signup request is already '{req.status}'.")

        req.status = "rejected"
        req.rejection_reason = payload.reason
        req.reviewed_by_admin_id = admin_id
        req.reviewed_at = now
        s.flush()

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            action="admin.signup_request_rejected",
            resource_type="studio_signup_request",
            resource_id=req.id,
            outcome="SUCCESS",
            reason=payload.reason,
            after={"email": req.email, "status": "rejected"},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_signup_request(req)
