"""Service layer for STUDIO_OWNER SaaS subscription status, plans, requests & billing history."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.config import get_settings
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.core.idempotency import (
    check_or_reserve_idempotency,
    complete_idempotency,
    compute_request_hash,
)
from app.db.base import new_uuid, utcnow
from app.db.models import (
    PlanEntitlement,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
    TenantSubscription,
    UsageCounter,
)
from app.db.session import control_plane_session
from app.modules.subscriptions.billing_utils import (
    compute_fy_label,
    compute_saas_gst_totals,
    next_saas_invoice_number,
)
from app.modules.subscriptions.guards import (
    current_period_key,
    load_effective_subscription,
)
from app.modules.subscriptions.provider import get_saas_billing_provider
from app.modules.subscriptions.schemas import SubscriptionChangeRequest

_REPORTED_METRICS: list[tuple[str, str]] = [
    ("bookings_monthly", "max_monthly_bookings"),
    ("orders_monthly", "max_monthly_orders"),
    ("invoices_monthly", "max_monthly_invoices"),
    ("customers_total", "max_customers"),
    ("catalog_total", "max_catalog_items"),
    ("storage_bytes", "max_storage_mb"),
]


def _serialize_entitlements(rows: list[PlanEntitlement]) -> dict[str, bool | int | str]:
    out: dict[str, bool | int | str] = {}
    for ent in rows:
        if ent.value_type == "boolean" and ent.bool_value is not None:
            out[ent.feature_key] = bool(ent.bool_value)
        elif ent.value_type == "integer_limit" and ent.int_value is not None:
            out[ent.feature_key] = int(ent.int_value)
        elif ent.value_type == "text" and ent.text_value is not None:
            out[ent.feature_key] = str(ent.text_value)
    return out


def get_current_subscription_overview(tenant_id: str) -> dict[str, Any]:
    """Return current plan, effective entitlements, usage counters, and lifecycle dates."""
    now = utcnow()
    with control_plane_session(
        reason="subscription_owner_read_current", auto_commit=False
    ) as session:
        eff = load_effective_subscription(session, tenant_id, use_cache=True)
        sub_row = session.execute(
            select(TenantSubscription).where(TenantSubscription.id == eff.subscription_id)
        ).scalar_one()

        period_keys = {m: current_period_key(m, now) for m, _ in _REPORTED_METRICS}
        counter_rows = (
            session.execute(
                select(UsageCounter).where(
                    UsageCounter.tenant_id == tenant_id,
                    UsageCounter.metric_key.in_([m for m, _ in _REPORTED_METRICS]),
                )
            )
            .scalars()
            .all()
        )
        counter_map = {(c.metric_key, c.period_key): c.current_value for c in counter_rows}

        quota_usage: dict[str, dict[str, Any]] = {}
        for metric_key, limit_key in _REPORTED_METRICS:
            p_key = period_keys[metric_key]
            used = int(counter_map.get((metric_key, p_key), 0))
            raw_limit = eff.entitlements.get(limit_key, 0)
            limit = raw_limit if isinstance(raw_limit, int) and not isinstance(raw_limit, bool) else 0
            quota_usage[metric_key] = {
                "used": used,
                "limit": limit,
                "periodKey": p_key,
            }

        return {
            "subscriptionId": eff.subscription_id,
            "tenantId": tenant_id,
            "plan": {
                "id": eff.plan_id,
                "code": eff.plan_code,
                "name": eff.plan_name,
                "version": eff.plan_version,
            },
            "status": eff.status,
            "billingProvider": sub_row.billing_provider,
            "cancelAtPeriodEnd": bool(sub_row.cancel_at_period_end),
            "overrideActive": eff.override_active,
            "trialStartsAt": sub_row.trial_starts_at.isoformat() if sub_row.trial_starts_at else None,
            "trialEndsAt": sub_row.trial_ends_at.isoformat() if sub_row.trial_ends_at else None,
            "currentPeriodStart": (
                sub_row.current_period_start.isoformat() if sub_row.current_period_start else None
            ),
            "currentPeriodEnd": (
                sub_row.current_period_end.isoformat() if sub_row.current_period_end else None
            ),
            "graceEndsAt": sub_row.grace_ends_at.isoformat() if sub_row.grace_ends_at else None,
            "readOnlyEndsAt": (
                sub_row.read_only_ends_at.isoformat() if sub_row.read_only_ends_at else None
            ),
            "entitlements": eff.entitlements,
            "quotaUsage": quota_usage,
        }


def list_public_plans() -> list[dict[str, Any]]:
    """List active public SaaS plans (Basic, Advanced, Premium — monthly/yearly)."""
    with control_plane_session(reason="subscription_list_public_plans", auto_commit=False) as s:
        plans = (
            s.execute(
                select(SubscriptionPlan)
                .where(
                    SubscriptionPlan.is_active.is_(True),
                    SubscriptionPlan.is_public.is_(True),
                )
                .order_by(SubscriptionPlan.sort_order.asc(), SubscriptionPlan.price_minor.asc())
            )
            .scalars()
            .all()
        )
        if not plans:
            return []

        plan_ids = [p.id for p in plans]
        ent_rows = (
            s.execute(select(PlanEntitlement).where(PlanEntitlement.plan_id.in_(plan_ids)))
            .scalars()
            .all()
        )
        ent_by_plan: dict[str, list[PlanEntitlement]] = {pid: [] for pid in plan_ids}
        for e in ent_rows:
            ent_by_plan[e.plan_id].append(e)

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
                "entitlements": _serialize_entitlements(ent_by_plan[p.id]),
            }
            for p in plans
        ]


def request_plan_change(
    *,
    tenant_id: str,
    user_id: str,
    payload: SubscriptionChangeRequest,
    idempotency_key: str | None,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> tuple[dict[str, Any], bool]:
    """Create an unpaid SaaS upgrade/renewal invoice & return payment instructions.

    Never activates a plan without verified payment or Super Admin confirmation!
    Returns `(data, is_replay)`.
    """
    settings = get_settings()
    now = utcnow()
    provider = get_saas_billing_provider(settings.SAAS_BILLING_PROVIDER)

    with control_plane_session(reason="subscription_owner_change_request", auto_commit=True) as s:
        idem_res = None
        if idempotency_key:
            req_hash = compute_request_hash(payload.model_dump(by_alias=True))
            idem_res = check_or_reserve_idempotency(
                s,
                scope="subscription_change_request",
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
            )
            if idem_res.is_replay and idem_res.cached_body is not None:
                return idem_res.cached_body, True

        plan = s.execute(
            select(SubscriptionPlan).where(
                SubscriptionPlan.id == payload.plan_id,
                SubscriptionPlan.is_active.is_(True),
                SubscriptionPlan.is_public.is_(True),
            )
        ).scalar_one_or_none()
        if plan is None:
            raise NotFoundError("Selected subscription plan is not available.")

        sub = s.execute(
            select(TenantSubscription)
            .where(
                TenantSubscription.tenant_id == tenant_id,
                TenantSubscription.is_current.is_(True),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if sub is None:
            raise BusinessRuleError("No current subscription found for tenant.")

        fy = compute_fy_label(now, settings.DEFAULT_TIMEZONE, fy_start_month=4)
        inv_number = next_saas_invoice_number(s, fy)
        totals = compute_saas_gst_totals(
            subtotal_minor=plan.price_minor,
            discount_minor=0,
            tax_rate_bps=plan.tax_rate_bps,
            is_inter_state=True,
        )

        saas_inv = SubscriptionInvoice(
            id=new_uuid(),
            tenant_id=tenant_id,
            subscription_id=sub.id,
            invoice_number=inv_number,
            fiscal_year=fy,
            status="issued",
            currency=plan.currency,
            subtotal_minor=totals.subtotal_minor,
            discount_minor=totals.discount_minor,
            taxable_minor=totals.taxable_minor,
            cgst_minor=totals.cgst_minor,
            sgst_minor=totals.sgst_minor,
            igst_minor=totals.igst_minor,
            tax_minor=totals.tax_minor,
            grand_total_minor=totals.grand_total_minor,
            paid_minor=0,
            due_date=(now + timedelta(days=7)).date(),
            issued_at=now,
            billing_snapshot_json={
                "requestType": payload.request_type,
                "targetPlanId": plan.id,
                "targetPlanCode": plan.code,
                "targetPlanName": plan.name,
                "billingInterval": plan.billing_interval,
                "planVersion": plan.plan_version,
                "provider": provider.provider_name,
            },
            notes=payload.notes,
        )
        s.add(saas_inv)
        s.flush()

        checkout = provider.create_checkout(
            tenant_id=tenant_id,
            saas_invoice_number=inv_number,
            amount_minor=totals.grand_total_minor,
            currency=plan.currency,
        )

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="subscription.change_requested",
            resource_type="subscription_invoice",
            resource_id=saas_inv.id,
            outcome="SUCCESS",
            after={
                "requestType": payload.request_type,
                "targetPlanCode": plan.code,
                "invoiceNumber": inv_number,
                "grandTotalMinor": totals.grand_total_minor,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        result = {
            "subscriptionInvoiceId": saas_inv.id,
            "invoiceNumber": saas_inv.invoice_number,
            "status": saas_inv.status,
            "requestType": payload.request_type,
            "targetPlan": {
                "id": plan.id,
                "code": plan.code,
                "name": plan.name,
                "billingInterval": plan.billing_interval,
            },
            "subtotalMinor": totals.subtotal_minor,
            "taxMinor": totals.tax_minor,
            "grandTotalMinor": totals.grand_total_minor,
            "currency": plan.currency,
            "provider": checkout.provider,
            "checkoutMode": checkout.mode,
            "paymentInstructions": checkout.payment_instructions,
        }
        if idem_res is not None:
            complete_idempotency(s, idem_res.record, status_code=201, response_body=result)
        return result, False


def get_saas_billing_history(
    tenant_id: str,
    *,
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    """Return this tenant's SaaS invoices & SaaS payments ONLY (never Studio invoices)."""
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with control_plane_session(reason="subscription_owner_billing_history", auto_commit=False) as s:
        invoices = (
            s.execute(
                select(SubscriptionInvoice)
                .where(SubscriptionInvoice.tenant_id == tenant_id)
                .order_by(SubscriptionInvoice.created_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )
        payments = (
            s.execute(
                select(SubscriptionPayment)
                .where(SubscriptionPayment.tenant_id == tenant_id)
                .order_by(SubscriptionPayment.created_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )

        return {
            "invoices": [
                {
                    "id": inv.id,
                    "invoiceNumber": inv.invoice_number,
                    "fiscalYear": inv.fiscal_year,
                    "status": inv.status,
                    "currency": inv.currency,
                    "subtotalMinor": inv.subtotal_minor,
                    "discountMinor": inv.discount_minor,
                    "taxableMinor": inv.taxable_minor,
                    "cgstMinor": inv.cgst_minor,
                    "sgstMinor": inv.sgst_minor,
                    "igstMinor": inv.igst_minor,
                    "taxMinor": inv.tax_minor,
                    "grandTotalMinor": inv.grand_total_minor,
                    "paidMinor": inv.paid_minor,
                    "issuedAt": inv.issued_at.isoformat() if inv.issued_at else None,
                    "paidAt": inv.paid_at.isoformat() if inv.paid_at else None,
                    "dueDate": inv.due_date.isoformat() if inv.due_date else None,
                }
                for inv in invoices
            ],
            "payments": [
                {
                    "id": pay.id,
                    "subscriptionInvoiceId": pay.subscription_invoice_id,
                    "paymentProvider": pay.payment_provider,
                    "paymentMode": pay.payment_mode,
                    "amountMinor": pay.amount_minor,
                    "currency": pay.currency,
                    "status": pay.status,
                    "referenceNumber": pay.reference_number,
                    "paidAt": pay.paid_at.isoformat() if pay.paid_at else None,
                }
                for pay in payments
            ],
        }
