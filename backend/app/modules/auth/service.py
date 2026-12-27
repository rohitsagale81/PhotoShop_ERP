"""Authentication service: atomic onboarding, Argon2id login, EdDSA JWT & refresh rotation."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.exc import IntegrityError

from app.core.audit import write_audit_log
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AccountLockedError,
    ConflictError,
    RegistrationPendingError,
    RegistrationRejectedError,
    TenantSuspendedError,
    UnauthenticatedError,
)
from app.core.security_alerts import hash_security_key, record_security_alert
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    verify_dummy_password,
    verify_password,
)
from app.db.base import new_uuid, utcnow
from app.db.models import (
    LoginLockout,
    RefreshTokenFamily,
    StudioSignupRequest,
    SuperAdmin,
    Tenant,
    TenantSetting,
    TenantSubscription,
    User,
)
from app.db.session import control_plane_session
from app.modules.auth import repository as repo
from app.modules.auth.schemas import LoginRequest, StudioRegisterRequest
from app.modules.subscriptions.guards import load_effective_subscription


@dataclass(frozen=True)
class AuthSessionResult:
    """Issued access token + raw refresh/CSRF tokens for cookie attachment in router."""

    access_token: str
    expires_in_seconds: int
    refresh_token: str
    refresh_max_age_seconds: int
    csrf_token: str
    role: str
    user_payload: dict[str, object]
    tenant_payload: dict[str, object] | None
    subscription_payload: dict[str, object] | None


def _compute_fiscal_year(now_utc: datetime, tz_name: str, fy_start_month: int = 4) -> str:
    """Compute India-first April-March FY label (e.g., 2026-27) in tenant timezone."""
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    local_dt = now_utc.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    year = local_dt.year
    if local_dt.month < fy_start_month:
        start_year = year - 1
    else:
        start_year = year
    if fy_start_month == 1:
        return f"{start_year:04d}"
    return f"{start_year:04d}-{(start_year + 1) % 100:02d}"


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (base or "studio")[:80]


def _generate_unique_slug(session, studio_name: str) -> str:
    base = _slugify(studio_name)
    if not repo.slug_exists(session, base):
        return base
    for _ in range(5):
        candidate = f"{base[:72]}-{generate_opaque_token(4).lower()}"
        if not repo.slug_exists(session, candidate):
            return candidate
    return f"{base[:60]}-{new_uuid()[:8]}"


def _create_refresh_family(
    session,
    *,
    subject_type: str,
    user_id: str | None,
    super_admin_id: str | None,
    tenant_id: str | None,
    settings: Settings,
    ip_address: str | None,
    user_agent: str | None,
) -> tuple[RefreshTokenFamily, str, int]:
    now = utcnow()
    raw_token = generate_opaque_token(32)
    token_hash = hash_opaque_token(raw_token)
    family_id = new_uuid()

    if subject_type == "STUDIO_OWNER":
        ttl = timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS)
        abs_ttl = timedelta(days=settings.REFRESH_TOKEN_ABSOLUTE_MAX_DAYS)
    else:
        ttl = timedelta(hours=settings.ADMIN_REFRESH_TOKEN_TTL_HOURS)
        abs_ttl = ttl

    family = RefreshTokenFamily(
        id=new_uuid(),
        subject_type=subject_type,
        user_id=user_id,
        super_admin_id=super_admin_id,
        tenant_id=tenant_id,
        family_id=family_id,
        current_token_hash=token_hash,
        expires_at=now + ttl,
        absolute_expires_at=now + abs_ttl,
        ip_address=ip_address[:45] if ip_address else None,
        user_agent=user_agent[:512] if user_agent else None,
    )
    session.add(family)
    return family, raw_token, int(ttl.total_seconds())


def provision_tenant_from_signup_request(
    session,
    *,
    signup_req: StudioSignupRequest,
    admin_id: str,
    plan_code_override: str | None = None,
    billing_cycle_override: str | None = None,
    trial_days_override: int | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Tenant, User, TenantSubscription]:
    """Atomically provision tenant, single STUDIO_OWNER, settings, FY sequences & trial.

    Reuses the pre-computed Argon2id `password_hash` from `studio_signup_requests`
    (never stores or re-hashes plaintext passwords).
    """
    settings = get_settings()
    now = utcnow()
    plan_code = plan_code_override or signup_req.requested_plan_code or settings.DEFAULT_TRIAL_PLAN_CODE
    billing_cycle = billing_cycle_override or signup_req.billing_cycle or "monthly"
    trial_days = trial_days_override if trial_days_override is not None else settings.TRIAL_DAYS

    plan = repo.get_plan_by_code_and_interval(session, plan_code, billing_cycle)
    if plan is None:
        plan = repo.get_default_trial_plan(session, plan_code)
    if plan is None:
        plan = repo.get_default_trial_plan(session, settings.DEFAULT_TRIAL_PLAN_CODE)
    if plan is None:
        raise RuntimeError(
            f"Requested/default subscription plan '{plan_code}' is not seeded."
        )

    tenant_id = new_uuid()
    user_id = new_uuid()
    slug = _generate_unique_slug(session, signup_req.studio_name)
    fy = _compute_fiscal_year(now, settings.DEFAULT_TIMEZONE, fy_start_month=4)

    tenant = Tenant(
        id=tenant_id,
        name=signup_req.studio_name,
        slug=slug,
        status="active",
        country_code=settings.DEFAULT_COUNTRY,
        default_currency=settings.DEFAULT_CURRENCY,
        timezone=settings.DEFAULT_TIMEZONE,
        onboarding_completed_at=now,
    )
    user = User(
        id=user_id,
        tenant_id=tenant_id,
        full_name=signup_req.owner_name,
        email=signup_req.email,
        phone_e164=signup_req.phone_e164,
        password_hash=signup_req.password_hash,
        role="STUDIO_OWNER",
        status="active",
        token_version=1,
        failed_login_attempts=0,
    )
    studio_settings = TenantSetting(
        id=new_uuid(),
        tenant_id=tenant_id,
        studio_legal_name=signup_req.studio_name,
        studio_display_name=signup_req.studio_name,
        phone_e164=signup_req.phone_e164,
        email=signup_req.email,
        city=signup_req.city,
        country_code=settings.DEFAULT_COUNTRY,
        currency=settings.DEFAULT_CURRENCY,
        timezone=settings.DEFAULT_TIMEZONE,
        gst_enabled=False,
        tax_label="GST",
        fy_start_month=4,
        default_print_format="a4",
    )
    subscription = TenantSubscription(
        id=new_uuid(),
        tenant_id=tenant_id,
        plan_id=plan.id,
        plan_version=plan.plan_version,
        status="trialing",
        trial_starts_at=now,
        trial_ends_at=now + timedelta(days=trial_days),
        billing_provider="manual",
        is_current=True,
    )

    session.add(tenant)
    session.flush()
    session.add(user)
    session.add(studio_settings)
    session.add(subscription)
    repo.add_initial_document_sequences(session, tenant_id=tenant_id, fiscal_year=fy)
    session.flush()

    write_audit_log(
        session,
        actor_type="SUPER_ADMIN",
        actor_id=admin_id,
        tenant_id=tenant.id,
        action="tenant.provisioned_from_signup",
        resource_type="tenant",
        resource_id=tenant.id,
        outcome="SUCCESS",
        after={
            "signupRequestId": signup_req.id,
            "email": signup_req.email,
            "planCode": plan.code,
            "billingInterval": plan.billing_interval,
            "slug": slug,
            "trialDays": trial_days,
        },
        request_id=request_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return tenant, user, subscription


def register_studio_owner(
    payload: StudioRegisterRequest,
    *,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> dict[str, object]:
    """Create a pending approval signup request (does NOT create tenant/user or issue tokens)."""
    settings = get_settings()
    normalized_email = payload.email.lower().strip()
    phone = payload.phone_e164.strip() if payload.phone_e164 else None

    with control_plane_session(reason="auth_submit_signup_request", auto_commit=True) as session:
        if (
            repo.find_user_by_email(session, normalized_email) is not None
            or repo.find_active_signup_request_by_email(session, normalized_email) is not None
        ):
            write_audit_log(
                session,
                actor_type="SYSTEM",
                action="signup_request.duplicate_email",
                resource_type="studio_signup_request",
                outcome="FAILURE",
                after={"email": normalized_email},
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            raise ConflictError(
                "An account or pending registration request with this email already exists.",
                code="DUPLICATE_KEY",
            )

        if phone and (
            repo.find_user_by_phone(session, phone) is not None
            or repo.find_active_signup_request_by_phone(session, phone) is not None
        ):
            write_audit_log(
                session,
                actor_type="SYSTEM",
                action="signup_request.duplicate_phone",
                resource_type="studio_signup_request",
                outcome="FAILURE",
                after={"phone": phone},
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            raise ConflictError(
                "An account or pending registration request with this mobile number already exists.",
                code="DUPLICATE_KEY",
            )

        req = StudioSignupRequest(
            id=new_uuid(),
            studio_name=payload.studio_name,
            owner_name=payload.owner_name,
            email=normalized_email,
            phone_e164=phone,
            city=payload.city,
            password_hash=hash_password(payload.password, settings),
            requested_plan_code=payload.requested_plan_code,
            billing_cycle=payload.billing_cycle,
            notes=payload.notes,
            status="pending",
        )
        try:
            session.add(req)
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise ConflictError(
                "A registration request with this email is already pending or approved.",
                code="DUPLICATE_KEY",
            ) from exc

        write_audit_log(
            session,
            actor_type="SYSTEM",
            action="signup_request.submitted",
            resource_type="studio_signup_request",
            resource_id=req.id,
            outcome="SUCCESS",
            after={
                "email": normalized_email,
                "studioName": req.studio_name,
                "requestedPlanCode": req.requested_plan_code,
                "billingCycle": req.billing_cycle,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        return {
            "requestId": req.id,
            "status": req.status,
            "studioName": req.studio_name,
            "email": req.email,
            "requestedPlanCode": req.requested_plan_code,
            "billingCycle": req.billing_cycle,
            "message": (
                "Your registration request has been submitted and is awaiting "
                "Platform Owner approval."
            ),
        }


def _apply_auth_failure_jitter(settings: Settings) -> None:
    """Subtle non-deterministic jitter to smooth auth failure timing side-channels."""
    lo = settings.LOGIN_FAILURE_JITTER_MS_MIN
    hi = max(lo, settings.LOGIN_FAILURE_JITTER_MS_MAX)
    if hi > 0:
        import time as _time

        delay_ms = random.SystemRandom().uniform(lo, hi)
        _time.sleep(delay_ms / 1000.0)


def _lock_or_create_lockout_row(
    session,
    *,
    audience: str,
    principal_hash: str,
    ip_hash: str,
) -> LoginLockout:
    """Acquire an exclusive InnoDB X-lock on `(audience, principal_hash, ip_hash)` atomically."""
    lock_stmt = (
        select(LoginLockout)
        .where(
            LoginLockout.audience == audience,
            LoginLockout.principal_hash == principal_hash,
            LoginLockout.ip_hash == ip_hash,
        )
        .with_for_update()
    )
    row = session.execute(lock_stmt).scalar_one_or_none()
    if row is not None:
        return row
    now = utcnow()
    ensure_stmt = (
        mysql_insert(LoginLockout)
        .values(
            id=new_uuid(),
            audience=audience,
            principal_hash=principal_hash,
            ip_hash=ip_hash,
            failed_attempts=0,
            lockout_count=0,
            created_at=now,
            updated_at=now,
        )
        .on_duplicate_key_update(failed_attempts=LoginLockout.failed_attempts)
    )
    session.connection().execute(ensure_stmt)
    return session.execute(lock_stmt).scalar_one()


def _remaining_lock_seconds(locked_until: datetime | None, now: datetime) -> int:
    if locked_until is None or locked_until <= now:
        return 0
    return max(1, int((locked_until - now).total_seconds()))


def _compute_progressive_lock_minutes(lockout_count: int, settings: Settings) -> int:
    base = settings.ACCOUNT_LOCKOUT_MINUTES
    factor = 2 ** min(max(0, lockout_count - 1), 6)
    return min(settings.ACCOUNT_LOCKOUT_MAX_MINUTES, base * factor)


def _record_failed_attempt_and_maybe_lock(
    session,
    *,
    lockout_row: LoginLockout,
    now: datetime,
    settings: Settings,
    audience: str,
    normalized_email: str,
    ip_address: str | None,
    actor_id: str | None = None,
    tenant_id: str | None = None,
    request_id: str | None = None,
    user_agent: str | None = None,
    account_obj: User | SuperAdmin | None = None,
) -> int | None:
    """Increment atomic counter; on reaching threshold (default 3) lock & alert admin."""
    lockout_row.failed_attempts += 1
    lockout_row.last_failed_at = now
    if account_obj is not None:
        account_obj.failed_login_attempts = max(
            account_obj.failed_login_attempts + 1, lockout_row.failed_attempts
        )

    if lockout_row.failed_attempts >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
        lockout_row.lockout_count += 1
        lock_minutes = _compute_progressive_lock_minutes(lockout_row.lockout_count, settings)
        lock_until = now + timedelta(minutes=lock_minutes)
        lockout_row.locked_until = lock_until
        lockout_row.failed_attempts = 0
        if account_obj is not None:
            account_obj.locked_until = lock_until
            account_obj.failed_login_attempts = 0

        severity = "critical" if audience == "SUPER_ADMIN" else "high"
        record_security_alert(
            session,
            alert_type="login_lockout",
            severity=severity,
            summary=(
                f"{audience} login locked for {lock_minutes}m after "
                f"{settings.MAX_FAILED_LOGIN_ATTEMPTS} consecutive failed attempts."
            ),
            audience=audience,
            actor_id=actor_id,
            tenant_id=tenant_id,
            principal_identifier=normalized_email,
            ip_address=ip_address,
            details={
                "lockoutMinutes": lock_minutes,
                "lockoutCount": lockout_row.lockout_count,
                "maxAttempts": settings.MAX_FAILED_LOGIN_ATTEMPTS,
            },
        )
        write_audit_log(
            session,
            actor_type=audience if actor_id else "SYSTEM",  # type: ignore[arg-type]
            actor_id=actor_id,
            tenant_id=tenant_id,
            action="auth.account_locked",
            resource_type="login_lockout",
            resource_id=lockout_row.id,
            outcome="DENIED",
            reason=f"Locked {lock_minutes}m after repeated failures",
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return lock_minutes * 60
    return None


def login_studio_owner(
    payload: LoginRequest,
    *,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> AuthSessionResult:
    """Authenticate a STUDIO_OWNER with atomic 3-strike lockout, timing jitter & alerts."""
    settings = get_settings()
    normalized_email = payload.email.lower().strip()
    now = utcnow()
    p_hash = hash_security_key(normalized_email)
    i_hash = hash_security_key(ip_address)

    with control_plane_session(reason="auth_login_studio_owner", auto_commit=True) as session:
        lockout_row = _lock_or_create_lockout_row(
            session,
            audience="STUDIO_OWNER",
            principal_hash=p_hash,
            ip_hash=i_hash,
        )
        rem = _remaining_lock_seconds(lockout_row.locked_until, now)
        if rem > 0:
            verify_dummy_password(settings)
            _apply_auth_failure_jitter(settings)
            write_audit_log(
                session,
                actor_type="SYSTEM",
                action="auth.login_blocked_locked",
                resource_type="login_lockout",
                resource_id=lockout_row.id,
                outcome="DENIED",
                after={"retryAfterSeconds": rem},
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            raise AccountLockedError(retry_after=rem)

        user = repo.find_user_by_email(session, normalized_email)
        if user is None or user.archived_at is not None:
            verify_dummy_password(settings)
            latest_req = repo.find_latest_signup_request_by_email(session, normalized_email)
            if latest_req is not None and latest_req.status == "pending":
                write_audit_log(
                    session,
                    actor_type="SYSTEM",
                    action="auth.login_blocked_pending",
                    resource_type="studio_signup_request",
                    resource_id=latest_req.id,
                    outcome="DENIED",
                    after={"email": normalized_email},
                    request_id=request_id,
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                session.commit()
                raise RegistrationPendingError()
            if latest_req is not None and latest_req.status == "rejected":
                write_audit_log(
                    session,
                    actor_type="SYSTEM",
                    action="auth.login_blocked_rejected",
                    resource_type="studio_signup_request",
                    resource_id=latest_req.id,
                    outcome="DENIED",
                    after={"email": normalized_email},
                    request_id=request_id,
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                session.commit()
                raise RegistrationRejectedError(latest_req.rejection_reason)

            locked_secs = _record_failed_attempt_and_maybe_lock(
                session,
                lockout_row=lockout_row,
                now=now,
                settings=settings,
                audience="STUDIO_OWNER",
                normalized_email=normalized_email,
                ip_address=ip_address,
                request_id=request_id,
                user_agent=user_agent,
            )
            write_audit_log(
                session,
                actor_type="SYSTEM",
                action="auth.login_failed",
                resource_type="user",
                outcome="FAILURE",
                reason="unknown_email",
                after={"email": normalized_email},
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            _apply_auth_failure_jitter(settings)
            if locked_secs is not None:
                raise AccountLockedError(retry_after=locked_secs)
            raise UnauthenticatedError("Invalid email or password.")

        acct_rem = _remaining_lock_seconds(user.locked_until, now)
        if acct_rem > 0:
            verify_dummy_password(settings)
            write_audit_log(
                session,
                actor_type="STUDIO_OWNER",
                actor_id=user.id,
                tenant_id=user.tenant_id,
                action="auth.login_blocked_locked",
                resource_type="user",
                resource_id=user.id,
                outcome="DENIED",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            _apply_auth_failure_jitter(settings)
            raise AccountLockedError(retry_after=acct_rem)

        valid, upgraded_hash = verify_password(payload.password, user.password_hash, settings)
        if not valid:
            locked_secs = _record_failed_attempt_and_maybe_lock(
                session,
                lockout_row=lockout_row,
                now=now,
                settings=settings,
                audience="STUDIO_OWNER",
                normalized_email=normalized_email,
                ip_address=ip_address,
                actor_id=user.id,
                tenant_id=user.tenant_id,
                request_id=request_id,
                user_agent=user_agent,
                account_obj=user,
            )
            write_audit_log(
                session,
                actor_type="STUDIO_OWNER",
                actor_id=user.id,
                tenant_id=user.tenant_id,
                action="auth.login_failed",
                resource_type="user",
                resource_id=user.id,
                outcome="FAILURE",
                reason="bad_password",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            _apply_auth_failure_jitter(settings)
            if locked_secs is not None:
                raise AccountLockedError(retry_after=locked_secs)
            raise UnauthenticatedError("Invalid email or password.")

        if user.status != "active":
            _apply_auth_failure_jitter(settings)
            raise UnauthenticatedError("Invalid email or password.")

        tenant = session.get(Tenant, user.tenant_id)
        if tenant is None or tenant.archived_at is not None or tenant.status == "suspended":
            raise TenantSuspendedError(
                tenant.suspension_reason if tenant and tenant.suspension_reason else "Studio suspended."
            )

        if upgraded_hash:
            user.password_hash = upgraded_hash
        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_login_at = now
        lockout_row.failed_attempts = 0
        lockout_row.lockout_count = 0
        lockout_row.locked_until = None

        family, raw_rt, rt_max_age = _create_refresh_family(
            session,
            subject_type="STUDIO_OWNER",
            user_id=user.id,
            super_admin_id=None,
            tenant_id=tenant.id,
            settings=settings,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        effective_sub = load_effective_subscription(session, tenant.id, now=now)
        access_token = create_access_token(
            subject_id=user.id,
            role="STUDIO_OWNER",
            tenant_id=tenant.id,
            session_family_id=family.family_id,
            token_version=user.token_version,
            settings=settings,
        )

        write_audit_log(
            session,
            actor_type="STUDIO_OWNER",
            actor_id=user.id,
            tenant_id=tenant.id,
            action="auth.login_succeeded",
            resource_type="user",
            resource_id=user.id,
            outcome="SUCCESS",
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        return AuthSessionResult(
            access_token=access_token,
            expires_in_seconds=settings.ACCESS_TOKEN_TTL_MINUTES * 60,
            refresh_token=raw_rt,
            refresh_max_age_seconds=rt_max_age,
            csrf_token=generate_opaque_token(24),
            role="STUDIO_OWNER",
            user_payload={
                "id": user.id,
                "fullName": user.full_name,
                "email": user.email,
                "role": user.role,
            },
            tenant_payload={
                "id": tenant.id,
                "name": tenant.name,
                "slug": tenant.slug,
                "status": tenant.status,
                "timezone": tenant.timezone,
                "currency": tenant.default_currency,
            },
            subscription_payload={
                "status": effective_sub.status,
                "planCode": effective_sub.plan_code,
                "planName": effective_sub.plan_name,
            },
        )


def login_super_admin(
    payload: LoginRequest,
    *,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> AuthSessionResult:
    """Authenticate a SUPER_ADMIN with atomic 3-strike lockout, timing jitter & alerts."""
    settings = get_settings()
    normalized_email = payload.email.lower().strip()
    now = utcnow()
    p_hash = hash_security_key(normalized_email)
    i_hash = hash_security_key(ip_address)

    with control_plane_session(reason="auth_login_super_admin", auto_commit=True) as session:
        lockout_row = _lock_or_create_lockout_row(
            session,
            audience="SUPER_ADMIN",
            principal_hash=p_hash,
            ip_hash=i_hash,
        )
        rem = _remaining_lock_seconds(lockout_row.locked_until, now)
        if rem > 0:
            verify_dummy_password(settings)
            _apply_auth_failure_jitter(settings)
            write_audit_log(
                session,
                actor_type="SYSTEM",
                action="auth.admin_login_blocked_locked",
                resource_type="login_lockout",
                resource_id=lockout_row.id,
                outcome="DENIED",
                after={"retryAfterSeconds": rem},
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            raise AccountLockedError(retry_after=rem)

        admin = repo.find_super_admin_by_email(session, normalized_email)
        if admin is None:
            verify_dummy_password(settings)
            locked_secs = _record_failed_attempt_and_maybe_lock(
                session,
                lockout_row=lockout_row,
                now=now,
                settings=settings,
                audience="SUPER_ADMIN",
                normalized_email=normalized_email,
                ip_address=ip_address,
                request_id=request_id,
                user_agent=user_agent,
            )
            write_audit_log(
                session,
                actor_type="SYSTEM",
                action="auth.admin_login_failed",
                resource_type="super_admin",
                outcome="FAILURE",
                after={"email": normalized_email},
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            _apply_auth_failure_jitter(settings)
            if locked_secs is not None:
                raise AccountLockedError(retry_after=locked_secs)
            raise UnauthenticatedError("Invalid email or password.")

        acct_rem = _remaining_lock_seconds(admin.locked_until, now)
        if acct_rem > 0:
            verify_dummy_password(settings)
            session.commit()
            _apply_auth_failure_jitter(settings)
            raise AccountLockedError(retry_after=acct_rem)

        valid, upgraded_hash = verify_password(payload.password, admin.password_hash, settings)
        if not valid or admin.status != "active":
            locked_secs = _record_failed_attempt_and_maybe_lock(
                session,
                lockout_row=lockout_row,
                now=now,
                settings=settings,
                audience="SUPER_ADMIN",
                normalized_email=normalized_email,
                ip_address=ip_address,
                actor_id=admin.id,
                request_id=request_id,
                user_agent=user_agent,
                account_obj=admin,
            )
            write_audit_log(
                session,
                actor_type="SUPER_ADMIN",
                actor_id=admin.id,
                action="auth.admin_login_failed",
                resource_type="super_admin",
                resource_id=admin.id,
                outcome="FAILURE",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            _apply_auth_failure_jitter(settings)
            if locked_secs is not None:
                raise AccountLockedError(retry_after=locked_secs)
            raise UnauthenticatedError("Invalid email or password.")

        if upgraded_hash:
            admin.password_hash = upgraded_hash
        admin.failed_login_attempts = 0
        admin.locked_until = None
        admin.last_login_at = now
        lockout_row.failed_attempts = 0
        lockout_row.lockout_count = 0
        lockout_row.locked_until = None

        family, raw_rt, rt_max_age = _create_refresh_family(
            session,
            subject_type="SUPER_ADMIN",
            user_id=None,
            super_admin_id=admin.id,
            tenant_id=None,
            settings=settings,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        access_token = create_access_token(
            subject_id=admin.id,
            role="SUPER_ADMIN",
            tenant_id=None,
            session_family_id=family.family_id,
            token_version=admin.token_version,
            settings=settings,
        )

        write_audit_log(
            session,
            actor_type="SUPER_ADMIN",
            actor_id=admin.id,
            action="auth.admin_login_succeeded",
            resource_type="super_admin",
            resource_id=admin.id,
            outcome="SUCCESS",
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        return AuthSessionResult(
            access_token=access_token,
            expires_in_seconds=settings.ADMIN_ACCESS_TOKEN_TTL_MINUTES * 60,
            refresh_token=raw_rt,
            refresh_max_age_seconds=rt_max_age,
            csrf_token=generate_opaque_token(24),
            role="SUPER_ADMIN",
            user_payload={
                "id": admin.id,
                "fullName": admin.full_name,
                "email": admin.email,
                "role": "SUPER_ADMIN",
            },
            tenant_payload=None,
            subscription_payload=None,
        )


def rotate_refresh_token(
    raw_refresh_token: str,
    *,
    subject_type: str,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> AuthSessionResult:
    """Single-use refresh token rotation with automatic reuse-family revocation."""
    if not raw_refresh_token:
        raise UnauthenticatedError("Missing refresh token.")

    settings = get_settings()
    presented_hash = hash_opaque_token(raw_refresh_token)
    now = utcnow()

    with control_plane_session(reason="auth_rotate_refresh_token", auto_commit=True) as session:
        family = repo.find_refresh_family_by_current_hash(
            session, presented_hash, subject_type=subject_type, for_update=True
        )

        if family is None:
            # Check whether a previously rotated token was replayed (stolen token breach signal!).
            reused = repo.find_refresh_family_by_previous_hash(
                session, presented_hash, subject_type=subject_type, for_update=True
            )
            if reused is not None:
                repo.revoke_refresh_family(
                    session, family_id=reused.family_id, reason="reuse_detected"
                )
                write_audit_log(
                    session,
                    actor_type=subject_type,  # type: ignore[arg-type]
                    actor_id=reused.user_id or reused.super_admin_id,
                    tenant_id=reused.tenant_id,
                    action="auth.refresh_reuse_detected",
                    resource_type="refresh_token_family",
                    resource_id=reused.family_id,
                    outcome="DENIED",
                    reason="Already-rotated refresh token presented; family revoked.",
                    request_id=request_id,
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                record_security_alert(
                    session,
                    alert_type="token_reuse",
                    severity="critical",
                    summary=f"Refresh token reuse detected ({subject_type}); session family revoked.",
                    audience=subject_type,
                    actor_id=reused.user_id or reused.super_admin_id,
                    tenant_id=reused.tenant_id,
                    ip_address=ip_address,
                    details={"familyId": reused.family_id},
                )
                session.commit()
                raise UnauthenticatedError(
                    "Refresh token reuse detected. Session revoked.", code="TOKEN_REUSED"
                )
            raise UnauthenticatedError("Invalid refresh token.")

        if family.revoked_at is not None:
            write_audit_log(
                session,
                actor_type=subject_type,  # type: ignore[arg-type]
                actor_id=family.user_id or family.super_admin_id,
                tenant_id=family.tenant_id,
                action="auth.refresh_revoked_replay",
                resource_type="refresh_token_family",
                resource_id=family.family_id,
                outcome="DENIED",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            session.commit()
            raise UnauthenticatedError("Session has been revoked.", code="TOKEN_REVOKED")

        if family.expires_at <= now or family.absolute_expires_at <= now:
            family.revoked_at = now
            family.revoked_reason = "expired"
            session.commit()
            raise UnauthenticatedError("Refresh token expired.", code="TOKEN_EXPIRED")

        # Rotate token hash in place while remembering previous_token_hash for reuse detection.
        new_raw_rt = generate_opaque_token(32)
        family.previous_token_hash = family.current_token_hash
        family.current_token_hash = hash_opaque_token(new_raw_rt)
        family.rotated_at = now

        if subject_type == "STUDIO_OWNER":
            assert family.user_id and family.tenant_id
            user = session.get(User, family.user_id)
            tenant = session.get(Tenant, family.tenant_id)
            if (
                user is None
                or user.status != "active"
                or user.archived_at is not None
                or tenant is None
                or tenant.status == "suspended"
                or tenant.archived_at is not None
            ):
                family.revoked_at = now
                family.revoked_reason = "account_inactive"
                session.commit()
                raise UnauthenticatedError("Account is inactive.")

            ttl = timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS)
            family.expires_at = min(now + ttl, family.absolute_expires_at)
            access_token = create_access_token(
                subject_id=user.id,
                role="STUDIO_OWNER",
                tenant_id=tenant.id,
                session_family_id=family.family_id,
                token_version=user.token_version,
                settings=settings,
            )
            effective_sub = load_effective_subscription(session, tenant.id, now=now)
            return AuthSessionResult(
                access_token=access_token,
                expires_in_seconds=settings.ACCESS_TOKEN_TTL_MINUTES * 60,
                refresh_token=new_raw_rt,
                refresh_max_age_seconds=max(
                    1, int((family.expires_at - now).total_seconds())
                ),
                csrf_token=generate_opaque_token(24),
                role="STUDIO_OWNER",
                user_payload={
                    "id": user.id,
                    "fullName": user.full_name,
                    "email": user.email,
                    "role": user.role,
                },
                tenant_payload={
                    "id": tenant.id,
                    "name": tenant.name,
                    "slug": tenant.slug,
                    "status": tenant.status,
                    "timezone": tenant.timezone,
                    "currency": tenant.default_currency,
                },
                subscription_payload={
                    "status": effective_sub.status,
                    "planCode": effective_sub.plan_code,
                    "planName": effective_sub.plan_name,
                },
            )

        assert family.super_admin_id
        admin = session.get(SuperAdmin, family.super_admin_id)
        if admin is None or admin.status != "active":
            family.revoked_at = now
            family.revoked_reason = "admin_inactive"
            session.commit()
            raise UnauthenticatedError("Admin account is inactive.")

        ttl = timedelta(hours=settings.ADMIN_REFRESH_TOKEN_TTL_HOURS)
        family.expires_at = min(now + ttl, family.absolute_expires_at)
        access_token = create_access_token(
            subject_id=admin.id,
            role="SUPER_ADMIN",
            tenant_id=None,
            session_family_id=family.family_id,
            token_version=admin.token_version,
            settings=settings,
        )
        return AuthSessionResult(
            access_token=access_token,
            expires_in_seconds=settings.ADMIN_ACCESS_TOKEN_TTL_MINUTES * 60,
            refresh_token=new_raw_rt,
            refresh_max_age_seconds=max(1, int((family.expires_at - now).total_seconds())),
            csrf_token=generate_opaque_token(24),
            role="SUPER_ADMIN",
            user_payload={
                "id": admin.id,
                "fullName": admin.full_name,
                "email": admin.email,
                "role": "SUPER_ADMIN",
            },
            tenant_payload=None,
            subscription_payload=None,
        )


def logout_by_refresh_token(
    raw_refresh_token: str | None,
    *,
    subject_type: str,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> None:
    """Revoke the refresh token family matching the presented cookie."""
    if not raw_refresh_token:
        return
    token_hash = hash_opaque_token(raw_refresh_token)
    with control_plane_session(reason="auth_logout", auto_commit=True) as session:
        family = repo.find_refresh_family_by_current_hash(
            session, token_hash, subject_type=subject_type, for_update=True
        )
        if family is not None and family.revoked_at is None:
            repo.revoke_refresh_family(session, family_id=family.family_id, reason="logout")
            write_audit_log(
                session,
                actor_type=subject_type,  # type: ignore[arg-type]
                actor_id=family.user_id or family.super_admin_id,
                tenant_id=family.tenant_id,
                action="auth.logout",
                resource_type="refresh_token_family",
                resource_id=family.family_id,
                outcome="SUCCESS",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )


def logout_all_studio_sessions(
    *,
    user_id: str,
    tenant_id: str,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> None:
    """Revoke all refresh families and bump token_version for instant JWT invalidation."""
    with control_plane_session(reason="auth_logout_all_studio", auto_commit=True) as session:
        user = session.get(User, user_id)
        if user is not None and user.tenant_id == tenant_id:
            user.token_version += 1
        repo.revoke_all_user_sessions(session, user_id=user_id, reason="logout_all")
        write_audit_log(
            session,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="auth.logout_all",
            resource_type="user",
            resource_id=user_id,
            outcome="SUCCESS",
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
