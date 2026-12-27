"""Backend subscription state checks, feature entitlements, and atomic quota guards.

Rule: NEVER rely on frontend menu hiding. Every gated endpoint MUST enforce plan
features and quotas through these server-side guards inside MySQL transactions.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import threading
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from app.core.exceptions import (
    EntitlementNotInPlanError,
    QuotaExceededError,
    SubscriptionInactiveError,
    SubscriptionReadOnlyError,
    TenantSuspendedError,
)
from app.db.base import new_uuid, utcnow
from app.db.models import PlanEntitlement, SubscriptionPlan, TenantSubscription, UsageCounter

WRITABLE_SUBSCRIPTION_STATES = frozenset({"trialing", "active", "past_due"})
READ_ONLY_SUBSCRIPTION_STATES = frozenset({"grace_period"})
BLOCKED_SUBSCRIPTION_STATES = frozenset({"expired", "cancelled"})
SAFE_HTTP_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# Thread-safe bounded short-TTL entitlement cache (MUST be invalidated synchronously on change).
ENTITLEMENT_CACHE_TTL_SECONDS = 60.0
ENTITLEMENT_CACHE_MAX_ENTRIES = 4096
_CACHE_LOCK = threading.RLock()
_ENTITLEMENT_CACHE: dict[str, tuple[float, EffectiveSubscription]] = {}


def invalidate_entitlement_cache(tenant_id: str) -> None:
    """Immediately evict cached entitlements for a single tenant."""
    with _CACHE_LOCK:
        _ENTITLEMENT_CACHE.pop(str(tenant_id), None)


def invalidate_all_entitlement_caches() -> None:
    """Immediately evict cached entitlements across all tenants (e.g., plan edit)."""
    with _CACHE_LOCK:
        _ENTITLEMENT_CACHE.clear()


def is_entitlement_cached(tenant_id: str) -> bool:
    """Return True if a non-expired cache entry currently exists for `tenant_id`."""
    now_mono = time.monotonic()
    with _CACHE_LOCK:
        entry = _ENTITLEMENT_CACHE.get(str(tenant_id))
        if entry is None:
            return False
        return entry[0] > now_mono


@dataclass(frozen=True)
class EffectiveSubscription:
    """Resolved subscription snapshot & merged entitlement map for a single tenant."""

    subscription_id: str
    tenant_id: str
    plan_id: str
    plan_code: str
    plan_name: str
    plan_version: int
    status: str
    entitlements: dict[str, bool | int | str]
    trial_ends_at: datetime | None
    current_period_end: datetime | None
    grace_ends_at: datetime | None
    override_active: bool


def _effective_status(sub: TenantSubscription, now: datetime) -> str:
    """Apply defensive clock-based expiry even if the background sweep has not run yet."""
    if sub.status == "trialing" and sub.trial_ends_at and sub.trial_ends_at <= now:
        return "expired"
    if sub.status == "grace_period" and sub.grace_ends_at and sub.grace_ends_at <= now:
        return "expired"
    return sub.status


def _apply_clock_expiry(snapshot: EffectiveSubscription, now: datetime) -> EffectiveSubscription:
    """Apply defensive clock-based expiry even on a cached snapshot."""
    if snapshot.status == "trialing" and snapshot.trial_ends_at and snapshot.trial_ends_at <= now:
        return EffectiveSubscription(**{**snapshot.__dict__, "status": "expired"})
    if (
        snapshot.status == "grace_period"
        and snapshot.grace_ends_at
        and snapshot.grace_ends_at <= now
    ):
        return EffectiveSubscription(**{**snapshot.__dict__, "status": "expired"})
    return snapshot


def load_effective_subscription(
    session: Session,
    tenant_id: str,
    *,
    now: datetime | None = None,
    use_cache: bool = True,
) -> EffectiveSubscription:
    """Load current subscription, plan entitlements, and unexpired overrides (default-deny).

    Uses a 60s in-memory TTL cache that is evicted synchronously by `invalidate_entitlement_cache`
    whenever a tenant's plan, status, override, or suspension changes.
    """
    ts = now or utcnow()
    cache_key = str(tenant_id)
    if use_cache and now is None:
        now_mono = time.monotonic()
        with _CACHE_LOCK:
            cached = _ENTITLEMENT_CACHE.get(cache_key)
            if cached is not None and cached[0] > now_mono:
                return _apply_clock_expiry(cached[1], ts)

    row = session.execute(
        select(TenantSubscription, SubscriptionPlan)
        .join(SubscriptionPlan, SubscriptionPlan.id == TenantSubscription.plan_id)
        .where(
            TenantSubscription.tenant_id == tenant_id,
            TenantSubscription.is_current.is_(True),
        )
    ).first()

    if row is None:
        raise SubscriptionInactiveError(
            "none",
            "No active subscription was found for this studio.",
        )

    sub, plan = row
    ent_rows = session.execute(
        select(PlanEntitlement).where(PlanEntitlement.plan_id == plan.id)
    ).scalars().all()

    entitlements: dict[str, bool | int | str] = {}
    for ent in ent_rows:
        if ent.value_type == "boolean" and ent.bool_value is not None:
            entitlements[ent.feature_key] = bool(ent.bool_value)
        elif ent.value_type == "integer_limit" and ent.int_value is not None:
            entitlements[ent.feature_key] = int(ent.int_value)
        elif ent.value_type == "text" and ent.text_value is not None:
            entitlements[ent.feature_key] = str(ent.text_value)

    override_active = False
    if (
        sub.entitlement_overrides_json
        and sub.override_expires_at is not None
        and sub.override_expires_at > ts
    ):
        override_active = True
        for key, value in sub.entitlement_overrides_json.items():
            if isinstance(value, (bool, int, str)):
                entitlements[str(key)] = value

    snapshot = EffectiveSubscription(
        subscription_id=sub.id,
        tenant_id=sub.tenant_id,
        plan_id=plan.id,
        plan_code=plan.code,
        plan_name=plan.name,
        plan_version=sub.plan_version,
        status=_effective_status(sub, ts),
        entitlements=entitlements,
        trial_ends_at=sub.trial_ends_at,
        current_period_end=sub.current_period_end,
        grace_ends_at=sub.grace_ends_at,
        override_active=override_active,
    )

    if use_cache and now is None:
        with _CACHE_LOCK:
            if len(_ENTITLEMENT_CACHE) >= ENTITLEMENT_CACHE_MAX_ENTRIES:
                now_mono = time.monotonic()
                expired = [k for k, (exp, _) in _ENTITLEMENT_CACHE.items() if exp <= now_mono]
                for k in expired:
                    _ENTITLEMENT_CACHE.pop(k, None)
                if len(_ENTITLEMENT_CACHE) >= ENTITLEMENT_CACHE_MAX_ENTRIES:
                    for k in list(_ENTITLEMENT_CACHE.keys())[:512]:
                        _ENTITLEMENT_CACHE.pop(k, None)
            _ENTITLEMENT_CACHE[cache_key] = (
                time.monotonic() + ENTITLEMENT_CACHE_TTL_SECONDS,
                snapshot,
            )

    return snapshot


def enforce_subscription_access(
    subscription: EffectiveSubscription,
    *,
    http_method: str,
    allow_in_read_only: bool = False,
    allow_when_inactive: bool = False,
) -> None:
    """Enforce subscription lifecycle state matrix.

    - `trialing`, `active`, `past_due`: full read/write within plan entitlements.
    - `grace_period`: safe reads allowed; mutations return 403 SUBSCRIPTION_READ_ONLY.
    - `suspended`: always blocked with 403 TENANT_SUSPENDED (unless billing bypass opted in).
    - `expired`, `cancelled`: blocked with 403 SUBSCRIPTION_INACTIVE (unless opted in).
    """
    status = subscription.status
    is_write = http_method.upper() not in SAFE_HTTP_METHODS

    if status == "suspended":
        if allow_when_inactive:
            return
        raise TenantSuspendedError("This studio subscription is suspended.")

    if status in BLOCKED_SUBSCRIPTION_STATES:
        if allow_when_inactive:
            return
        raise SubscriptionInactiveError(status)

    if status in READ_ONLY_SUBSCRIPTION_STATES:
        if is_write and not allow_in_read_only:
            raise SubscriptionReadOnlyError(status)
        return

    if status not in WRITABLE_SUBSCRIPTION_STATES:
        # Fail-closed on any unknown/unexpected status value.
        raise SubscriptionInactiveError(status)


def require_feature(
    subscription: EffectiveSubscription,
    feature_key: str,
) -> None:
    """Verify boolean feature entitlement (default-deny when missing)."""
    value = subscription.entitlements.get(feature_key, False)
    if value is not True:
        raise EntitlementNotInPlanError(
            feature_key,
            details={
                "currentPlan": subscription.plan_code,
                "upgradePath": "/subscriptions",
            },
        )


def current_period_key(metric_key: str, now: datetime | None = None) -> str:
    """Return 'total' for lifetime metrics or 'YYYY-MM' (UTC default) for monthly metrics."""
    if metric_key.endswith("_monthly"):
        ts = now or utcnow()
        return f"{ts.year:04d}-{ts.month:02d}"
    return "total"


def consume_quota(
    session: Session,
    *,
    tenant_id: str,
    subscription: EffectiveSubscription,
    metric_key: str,
    limit_key: str,
    delta: int = 1,
    period_key: str | None = None,
) -> tuple[int, int]:
    """Atomically verify and increment a tenant usage counter using SELECT ... FOR UPDATE.

    Must be called inside an active `tenant_session(tenant_id)` transaction so the
    row-level lock serializes concurrent quota requests and rolls back cleanly on error.

    Returns `(new_used, limit)` where `limit == -1` denotes unlimited fair-use.
    """
    if delta < 1:
        raise ValueError("Quota delta must be >= 1.")

    resolved_period = period_key or current_period_key(metric_key)
    raw_limit = subscription.entitlements.get(limit_key, 0)
    if isinstance(raw_limit, bool) or not isinstance(raw_limit, int):
        limit = 0
    else:
        limit = raw_limit

    # Try acquiring the exclusive X-lock directly FIRST.
    # Avoids the classic InnoDB S->X deadlock triggered when concurrent threads all run
    # `INSERT IGNORE` on an already-existing unique key before `SELECT ... FOR UPDATE`.
    lock_stmt = (
        select(UsageCounter)
        .where(
            UsageCounter.tenant_id == tenant_id,
            UsageCounter.metric_key == metric_key,
            UsageCounter.period_key == resolved_period,
        )
        .with_for_update()
    )
    counter = session.execute(lock_stmt).scalar_one_or_none()

    if counter is None:
        ensure_stmt = (
            mysql_insert(UsageCounter)
            .values(
                id=new_uuid(),
                tenant_id=tenant_id,
                metric_key=metric_key,
                period_key=resolved_period,
                current_value=0,
                updated_at=utcnow(),
            )
            .on_duplicate_key_update(current_value=UsageCounter.current_value)
        )
        session.connection().execute(ensure_stmt)
        counter = session.execute(lock_stmt).scalar_one()

    if limit != -1 and (counter.current_value + delta) > limit:
        raise QuotaExceededError(
            metric_key=metric_key,
            limit=limit,
            used=counter.current_value,
            period_key=resolved_period,
        )

    counter.current_value += delta
    counter.updated_at = utcnow()
    session.flush()
    return counter.current_value, limit


def build_require_feature_guard(
    feature_key: str,
) -> Callable[..., Any]:
    """Build a FastAPI dependency that enforces `feature_key` on a STUDIO_OWNER route."""
    from fastapi import Depends

    from app.core.deps import StudioPrincipal, get_current_studio_owner

    def _guard(
        principal: StudioPrincipal = Depends(get_current_studio_owner),
    ) -> StudioPrincipal:
        require_feature(principal.subscription, feature_key)
        return principal

    return _guard
