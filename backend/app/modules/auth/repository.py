"""Database repository queries for authentication and atomic studio onboarding."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.models import (
    DocumentSequence,
    RefreshTokenFamily,
    StudioSignupRequest,
    SubscriptionPlan,
    SuperAdmin,
    Tenant,
    TenantSetting,
    TenantSubscription,
    User,
)


def find_user_by_email(session: Session, normalized_email: str) -> User | None:
    return session.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()


def find_user_by_phone(session: Session, phone_e164: str) -> User | None:
    return session.execute(
        select(User).where(User.phone_e164 == phone_e164, User.archived_at.is_(None))
    ).scalar_one_or_none()


def find_active_signup_request_by_email(
    session: Session, normalized_email: str
) -> StudioSignupRequest | None:
    return session.execute(
        select(StudioSignupRequest).where(
            StudioSignupRequest.email == normalized_email,
            StudioSignupRequest.status.in_(["pending", "approved"]),
        )
    ).scalar_one_or_none()


def find_active_signup_request_by_phone(
    session: Session, phone_e164: str
) -> StudioSignupRequest | None:
    return session.execute(
        select(StudioSignupRequest).where(
            StudioSignupRequest.phone_e164 == phone_e164,
            StudioSignupRequest.status.in_(["pending", "approved"]),
        )
    ).scalar_one_or_none()


def find_latest_signup_request_by_email(
    session: Session, normalized_email: str
) -> StudioSignupRequest | None:
    return session.execute(
        select(StudioSignupRequest)
        .where(StudioSignupRequest.email == normalized_email)
        .order_by(StudioSignupRequest.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def get_plan_by_code_and_interval(
    session: Session,
    plan_code: str,
    billing_interval: str = "monthly",
) -> SubscriptionPlan | None:
    return session.execute(
        select(SubscriptionPlan)
        .where(
            SubscriptionPlan.code == plan_code,
            SubscriptionPlan.billing_interval == billing_interval,
            SubscriptionPlan.is_active.is_(True),
        )
        .order_by(SubscriptionPlan.plan_version.desc())
        .limit(1)
    ).scalar_one_or_none()


def find_super_admin_by_email(session: Session, normalized_email: str) -> SuperAdmin | None:
    return session.execute(
        select(SuperAdmin).where(SuperAdmin.email == normalized_email)
    ).scalar_one_or_none()


def slug_exists(session: Session, slug: str) -> bool:
    return (
        session.execute(select(Tenant.id).where(Tenant.slug == slug)).scalar_one_or_none()
        is not None
    )


def get_default_trial_plan(session: Session, plan_code: str) -> SubscriptionPlan | None:
    return session.execute(
        select(SubscriptionPlan)
        .where(
            SubscriptionPlan.code == plan_code,
            SubscriptionPlan.billing_interval == "monthly",
            SubscriptionPlan.is_active.is_(True),
        )
        .order_by(SubscriptionPlan.plan_version.desc())
        .limit(1)
    ).scalar_one_or_none()


def add_initial_document_sequences(
    session: Session,
    *,
    tenant_id: str,
    fiscal_year: str,
) -> None:
    defaults = [
        ("invoice", "INV"),
        ("credit_note", "CN"),
        ("receipt", "RCPT"),
        ("booking", "BKG"),
        ("order", "ORD"),
    ]
    for doc_type, prefix in defaults:
        session.add(
            DocumentSequence(
                tenant_id=tenant_id,
                doc_type=doc_type,
                series_prefix=prefix,
                fiscal_year=fiscal_year,
                next_value=1,
                padding_width=4,
            )
        )


def find_refresh_family_by_current_hash(
    session: Session,
    token_hash: str,
    *,
    subject_type: str,
    for_update: bool = False,
) -> RefreshTokenFamily | None:
    stmt = select(RefreshTokenFamily).where(
        RefreshTokenFamily.current_token_hash == token_hash,
        RefreshTokenFamily.subject_type == subject_type,
    )
    if for_update:
        stmt = stmt.with_for_update()
    return session.execute(stmt).scalar_one_or_none()


def find_refresh_family_by_previous_hash(
    session: Session,
    token_hash: str,
    *,
    subject_type: str,
    for_update: bool = False,
) -> RefreshTokenFamily | None:
    stmt = select(RefreshTokenFamily).where(
        RefreshTokenFamily.previous_token_hash == token_hash,
        RefreshTokenFamily.subject_type == subject_type,
    )
    if for_update:
        stmt = stmt.with_for_update()
    return session.execute(stmt).scalar_one_or_none()


def revoke_refresh_family(
    session: Session,
    *,
    family_id: str,
    reason: str,
) -> None:
    session.execute(
        update(RefreshTokenFamily)
        .where(
            RefreshTokenFamily.family_id == family_id,
            RefreshTokenFamily.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow(), revoked_reason=reason[:100])
    )


def revoke_all_user_sessions(session: Session, *, user_id: str, reason: str) -> None:
    now = utcnow()
    session.execute(
        update(RefreshTokenFamily)
        .where(
            RefreshTokenFamily.subject_type == "STUDIO_OWNER",
            RefreshTokenFamily.user_id == user_id,
            RefreshTokenFamily.revoked_at.is_(None),
        )
        .values(revoked_at=now, revoked_reason=reason[:100])
    )


__all__ = [
    "find_user_by_email",
    "find_user_by_phone",
    "find_active_signup_request_by_email",
    "find_active_signup_request_by_phone",
    "find_latest_signup_request_by_email",
    "get_plan_by_code_and_interval",
    "find_super_admin_by_email",
    "slug_exists",
    "get_default_trial_plan",
    "add_initial_document_sequences",
    "find_refresh_family_by_current_hash",
    "find_refresh_family_by_previous_hash",
    "revoke_refresh_family",
    "revoke_all_user_sessions",
    "StudioSignupRequest",
    "Tenant",
    "TenantSetting",
    "TenantSubscription",
]
