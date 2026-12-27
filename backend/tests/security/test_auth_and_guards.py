"""Security tests for config validation, EdDSA auth, CSRF, refresh reuse, RBAC & entitlements.

Runs against the real MySQL `Studio_Erp` database and cleans up all test artifacts in teardown.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.audit import redact_payload
from app.core.config import Settings, get_settings
from app.core.deps import (
    StudioPrincipal,
    SuperAdminPrincipal,
    get_current_studio_owner,
    get_current_super_admin,
)
from app.core.exceptions import QuotaExceededError, build_success_envelope
from app.core.security import hash_password
from app.db.base import new_uuid, utcnow
from app.db.models import (
    AuditLog,
    DocumentSequence,
    RefreshTokenFamily,
    StudioSignupRequest,
    SubscriptionPlan,
    SuperAdmin,
    Tenant,
    TenantSetting,
    TenantSubscription,
    UsageCounter,
    User,
)
from app.db.session import control_plane_session, tenant_session
from app.main import create_app
from app.modules.auth.service import provision_tenant_from_signup_request
from app.modules.subscriptions.guards import (
    build_require_feature_guard,
    consume_quota,
    invalidate_entitlement_cache,
    load_effective_subscription,
)


def _cleanup_test_data(tenant_ids: list[str], admin_ids: list[str], emails: list[str]) -> None:
    with control_plane_session(reason="pytest_cleanup_auth_tests", auto_commit=True) as s:
        if tenant_ids:
            s.execute(
                delete(StudioSignupRequest).where(
                    StudioSignupRequest.created_tenant_id.in_(tenant_ids)
                )
            )
            s.execute(delete(AuditLog).where(AuditLog.tenant_id.in_(tenant_ids)))
            s.execute(delete(RefreshTokenFamily).where(RefreshTokenFamily.tenant_id.in_(tenant_ids)))
            s.execute(delete(UsageCounter).where(UsageCounter.tenant_id.in_(tenant_ids)))
            s.execute(delete(DocumentSequence).where(DocumentSequence.tenant_id.in_(tenant_ids)))
            s.execute(delete(TenantSetting).where(TenantSetting.tenant_id.in_(tenant_ids)))
            s.execute(delete(TenantSubscription).where(TenantSubscription.tenant_id.in_(tenant_ids)))
            s.execute(delete(User).where(User.tenant_id.in_(tenant_ids)))
            s.execute(delete(Tenant).where(Tenant.id.in_(tenant_ids)))
        if admin_ids:
            s.execute(
                delete(AuditLog).where(AuditLog.actor_id.in_(admin_ids))
            )
            s.execute(
                delete(RefreshTokenFamily).where(RefreshTokenFamily.super_admin_id.in_(admin_ids))
            )
            s.execute(delete(SuperAdmin).where(SuperAdmin.id.in_(admin_ids)))
        if emails:
            s.execute(delete(StudioSignupRequest).where(StudioSignupRequest.email.in_(emails)))
            # Clean any unknown-email login audit logs generated during negative tests.
            s.execute(
                delete(AuditLog).where(
                    AuditLog.action.in_(
                        [
                            "auth.login_failed",
                            "auth.admin_login_failed",
                            "auth.register_duplicate_email",
                            "signup_request.submitted",
                            "signup_request.duplicate_email",
                            "signup_request.duplicate_phone",
                            "auth.login_blocked_pending",
                            "auth.login_blocked_rejected",
                        ]
                    )
                )
            )


@pytest.fixture()
def test_app() -> tuple[FastAPI, TestClient, list[str], list[str], list[str]]:
    app = create_app()
    settings = get_settings()

    # Attach minimal synthetic test routes strictly inside pytest app instance to verify guards.
    @app.get(f"{settings.API_V1_PREFIX}/_test/studio-resource")
    def _studio_read(principal: StudioPrincipal = Depends(get_current_studio_owner)) -> dict:
        return build_success_envelope({"tenantId": principal.tenant_id})

    @app.post(f"{settings.API_V1_PREFIX}/_test/studio-resource")
    def _studio_write(principal: StudioPrincipal = Depends(get_current_studio_owner)) -> dict:
        return build_success_envelope({"tenantId": principal.tenant_id, "written": True})

    @app.get(f"{settings.API_V1_PREFIX}/_test/export-csv")
    def _gated_csv(
        principal: StudioPrincipal = Depends(build_require_feature_guard("export_csv")),
    ) -> dict:
        return build_success_envelope({"plan": principal.subscription.plan_code})

    @app.get(f"{settings.API_V1_PREFIX}/admin/_test/platform-only")
    def _admin_only(admin: SuperAdminPrincipal = Depends(get_current_super_admin)) -> dict:
        return build_success_envelope({"adminId": admin.admin_id})

    tenant_ids: list[str] = []
    admin_ids: list[str] = []
    emails: list[str] = []

    with TestClient(app) as client:
        try:
            yield app, client, tenant_ids, admin_ids, emails
        finally:
            _cleanup_test_data(tenant_ids, admin_ids, emails)


def _register_studio(client: TestClient, tag: str) -> dict:
    email = f"owner-{tag}@phototest.example"
    unique_digits = f"{int(tag, 16) % 100_000_000:08d}"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "studioName": f"Studio {tag}",
            "ownerName": f"Owner {tag}",
            "email": email,
            "phoneE164": f"+9198{unique_digits}",
            "password": "StrongPassword!123",
        },
    )
    assert resp.status_code == 202, resp.text
    assert "accessToken" not in resp.json()["data"]
    req_id = resp.json()["data"]["requestId"]

    # Login must be blocked while request is pending.
    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword!123"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "REGISTRATION_PENDING"

    # Provision directly as Platform Owner approval for test fixtures.
    with control_plane_session(reason="pytest_approve_signup_fixture", auto_commit=True) as s:
        req = s.get(StudioSignupRequest, req_id)
        assert req is not None
        tenant, _, _ = provision_tenant_from_signup_request(
            s, signup_req=req, admin_id="pytest-fixture"
        )
        req.status = "approved"
        req.created_tenant_id = tenant.id
        req.reviewed_at = utcnow()

    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword!123"},
    )
    assert login.status_code == 200, login.text
    return login.json()["data"]


def test_config_fail_fast_validation() -> None:
    priv = Ed25519PrivateKey.generate()
    priv_pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()

    base = {
        "DATABASE_URL": "mysql+pymysql://app_runtime:secret@localhost:3306/Studio_Erp",
        "JWT_PRIVATE_KEY_PEM": priv_pem,
        "JWT_PUBLIC_KEY_PEM": pub_pem,
    }

    # Reject non-EdDSA algorithms.
    with pytest.raises(Exception):
        Settings(**{**base, "JWT_ALGORITHM": "HS256"})

    # Reject identical studio/admin audiences.
    with pytest.raises(Exception):
        Settings(**{**base, "JWT_AUDIENCE_STUDIO": "same", "JWT_AUDIENCE_ADMIN": "same"})

    # Reject production root DB user & insecure cookies.
    with pytest.raises(Exception):
        Settings(
            **{
                **base,
                "APP_ENV": "production",
                "REFRESH_COOKIE_SECURE": True,
                "DATABASE_URL": "mysql+pymysql://root:pw@localhost:3306/Studio_Erp",
            }
        )
    with pytest.raises(Exception):
        Settings(**{**base, "APP_ENV": "production", "REFRESH_COOKIE_SECURE": False})


def test_health_headers_and_redaction(
    test_app: tuple[FastAPI, TestClient, list[str], list[str], list[str]],
) -> None:
    _, client, _, _, _ = test_app
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["database"] == "ok"
    assert resp.headers.get("X-Request-Id")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"

    redacted = redact_payload(
        {
            "password": "secret!",
            "accessToken": "abc.def.ghi",
            "email": "rohit@example.com",
            "phoneE164": "+919876543210",
            "planCode": "basic",
        }
    )
    assert redacted["password"] == "[REDACTED]"
    assert redacted["accessToken"] == "[REDACTED]"
    assert redacted["email"] == "ro***@example.com"
    assert redacted["phoneE164"] == "+9***10"
    assert redacted["planCode"] == "basic"


def test_signup_atomic_login_mass_assignment_and_spoofing(
    test_app: tuple[FastAPI, TestClient, list[str], list[str], list[str]],
) -> None:
    _, client, tenant_ids, _, emails = test_app
    tag_a = new_uuid()[:8]
    tag_b = new_uuid()[:8]

    # Reject mass-assignment attempt supplying tenantId/role in body.
    bad_signup = client.post(
        "/api/v1/auth/register",
        json={
            "studioName": "Bad Studio",
            "ownerName": "Bad Owner",
            "email": f"bad-{tag_a}@phototest.example",
            "password": "StrongPassword!123",
            "role": "SUPER_ADMIN",
        },
    )
    assert bad_signup.status_code == 400
    assert bad_signup.json()["error"]["code"] == "VALIDATION_ERROR"

    data_a = _register_studio(client, tag_a)
    data_b = _register_studio(client, tag_b)
    tid_a = data_a["tenant"]["id"]
    tid_b = data_b["tenant"]["id"]
    tenant_ids.extend([tid_a, tid_b])
    emails.extend([data_a["user"]["email"], data_b["user"]["email"]])

    # Verify atomic provisioning rows created.
    with control_plane_session(reason="pytest_verify_atomic_signup", auto_commit=False) as s:
        assert s.execute(select(TenantSetting).where(TenantSetting.tenant_id == tid_a)).first()
        seqs = (
            s.execute(select(DocumentSequence).where(DocumentSequence.tenant_id == tid_a))
            .scalars()
            .all()
        )
        assert len(seqs) == 5
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == tid_a)
        ).scalar_one()
        assert sub.status == "trialing"

    # Duplicate email returns 409.
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "studioName": "Dup Studio",
            "ownerName": "Dup Owner",
            "email": data_a["user"]["email"],
            "password": "StrongPassword!123",
        },
    )
    assert dup.status_code == 409

    # Cross-tenant header spoofing blocked with 403 + DENIED audit log persisted.
    token_a = data_a["accessToken"]
    spoof_hdr = client.get(
        "/api/v1/_test/studio-resource",
        headers={"Authorization": f"Bearer {token_a}", "X-Tenant-Id": tid_b},
    )
    assert spoof_hdr.status_code == 403
    assert spoof_hdr.json()["error"]["code"] == "TENANT_SPOOFING_DETECTED"

    # Cross-tenant query param spoofing blocked as well.
    spoof_qry = client.get(
        f"/api/v1/_test/studio-resource?tenant_id={tid_b}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert spoof_qry.status_code == 403
    assert spoof_qry.json()["error"]["code"] == "TENANT_SPOOFING_DETECTED"

    with control_plane_session(reason="pytest_check_spoof_audit", auto_commit=False) as s:
        spoof_logs = (
            s.execute(
                select(AuditLog).where(
                    AuditLog.tenant_id == tid_a,
                    AuditLog.action == "security.tenant_spoof_attempt",
                )
            )
            .scalars()
            .all()
        )
        assert len(spoof_logs) == 2
        assert all(log.outcome == "DENIED" for log in spoof_logs)


def test_audience_mismatch_and_super_admin_separation(
    test_app: tuple[FastAPI, TestClient, list[str], list[str], list[str]],
) -> None:
    _, client, tenant_ids, admin_ids, emails = test_app
    tag = new_uuid()[:8]
    studio_data = _register_studio(client, tag)
    tenant_ids.append(studio_data["tenant"]["id"])
    emails.append(studio_data["user"]["email"])

    admin_id = new_uuid()
    admin_email = f"admin-{tag}@phototest.example"
    admin_ids.append(admin_id)
    emails.append(admin_email)
    with control_plane_session(reason="pytest_seed_super_admin", auto_commit=True) as s:
        s.add(
            SuperAdmin(
                id=admin_id,
                full_name="Platform Root",
                email=admin_email,
                password_hash=hash_password("AdminStrong!999"),
                status="active",
                mfa_enabled=True,
            )
        )

    admin_login = client.post(
        "/api/v1/admin/auth/login",
        json={"email": admin_email, "password": "AdminStrong!999"},
    )
    assert admin_login.status_code == 200, admin_login.text
    admin_token = admin_login.json()["data"]["accessToken"]
    studio_token = studio_data["accessToken"]

    # Studio token rejected on /admin/* route.
    r1 = client.get(
        "/api/v1/admin/_test/platform-only",
        headers={"Authorization": f"Bearer {studio_token}"},
    )
    assert r1.status_code == 401

    # Super Admin token rejected on studio route.
    r2 = client.get(
        "/api/v1/_test/studio-resource",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r2.status_code == 401

    # Valid audience succeeds on its own plane.
    r3 = client.get(
        "/api/v1/admin/_test/platform-only",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r3.status_code == 200

    # Tampered alg=none token rejected.
    forged = jwt.encode({"sub": admin_id, "role": "SUPER_ADMIN"}, key="", algorithm="none")
    r4 = client.get(
        "/api/v1/admin/_test/platform-only",
        headers={"Authorization": f"Bearer {forged}"},
    )
    assert r4.status_code == 401


def test_csrf_refresh_rotation_reuse_revocation_and_logout_all(
    test_app: tuple[FastAPI, TestClient, list[str], list[str], list[str]],
) -> None:
    _, client, tenant_ids, _, emails = test_app
    tag = new_uuid()[:8]
    settings = get_settings()

    data = _register_studio(client, tag)
    tid = data["tenant"]["id"]
    tenant_ids.append(tid)
    emails.append(data["user"]["email"])

    rt_1 = client.cookies.get(settings.REFRESH_COOKIE_NAME)
    csrf_1 = client.cookies.get(settings.CSRF_COOKIE_NAME)
    assert rt_1 and csrf_1

    # Missing CSRF token / custom header MUST fail 403.
    no_csrf = client.post("/api/v1/auth/refresh")
    assert no_csrf.status_code == 403
    assert no_csrf.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

    # Valid CSRF + Origin rotates rt_1 -> rt_2.
    rot = client.post(
        "/api/v1/auth/refresh",
        headers={
            "Origin": settings.cors_origins_list[0],
            settings.CSRF_HEADER_NAME: settings.CSRF_HEADER_VALUE,
            settings.CSRF_TOKEN_HEADER_NAME: csrf_1,
        },
    )
    assert rot.status_code == 200, rot.text
    rt_2 = client.cookies.get(settings.REFRESH_COOKIE_NAME)
    csrf_2 = client.cookies.get(settings.CSRF_COOKIE_NAME)
    assert rt_2 and rt_2 != rt_1

    # Replaying old rt_1 triggers reuse breach -> revokes ENTIRE family!
    client.cookies.set(settings.REFRESH_COOKIE_NAME, rt_1, path="/api/v1/auth")
    reuse = client.post(
        "/api/v1/auth/refresh",
        headers={
            "Origin": settings.cors_origins_list[0],
            settings.CSRF_HEADER_NAME: settings.CSRF_HEADER_VALUE,
            settings.CSRF_TOKEN_HEADER_NAME: csrf_2,
        },
    )
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "TOKEN_REUSED"

    # Even the newer rt_2 MUST now be rejected because the whole family was revoked!
    client.cookies.set(settings.REFRESH_COOKIE_NAME, rt_2, path="/api/v1/auth")
    after_revoke = client.post(
        "/api/v1/auth/refresh",
        headers={
            "Origin": settings.cors_origins_list[0],
            settings.CSRF_HEADER_NAME: settings.CSRF_HEADER_VALUE,
            settings.CSRF_TOKEN_HEADER_NAME: csrf_2,
        },
    )
    assert after_revoke.status_code == 401
    assert after_revoke.json()["error"]["code"] == "TOKEN_REVOKED"

    # Logout-all bumps token_version so existing access JWT immediately fails.
    token = rot.json()["data"]["accessToken"]
    lo = client.post(
        "/api/v1/auth/logout-all",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert lo.status_code == 200
    after_lo = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert after_lo.status_code == 401
    assert after_lo.json()["error"]["code"] == "TOKEN_REVOKED"

    with control_plane_session(reason="pytest_verify_reuse_audit", auto_commit=False) as s:
        reuse_log = s.execute(
            select(AuditLog).where(
                AuditLog.tenant_id == tid,
                AuditLog.action == "auth.refresh_reuse_detected",
            )
        ).first()
        assert reuse_log is not None


def test_subscription_states_feature_entitlements_and_atomic_quota(
    test_app: tuple[FastAPI, TestClient, list[str], list[str], list[str]],
) -> None:
    _, client, tenant_ids, _, emails = test_app
    tag = new_uuid()[:8]
    data = _register_studio(client, tag)
    tid = data["tenant"]["id"]
    token = data["accessToken"]
    tenant_ids.append(tid)
    emails.append(data["user"]["email"])
    hdr = {"Authorization": f"Bearer {token}"}

    # Trial (Basic) allows write, blocks `export_csv` with 403 ENTITLEMENT_NOT_IN_PLAN.
    assert client.post("/api/v1/_test/studio-resource", headers=hdr).status_code == 200
    csv_basic = client.get("/api/v1/_test/export-csv", headers=hdr)
    assert csv_basic.status_code == 403
    assert csv_basic.json()["error"]["code"] == "ENTITLEMENT_NOT_IN_PLAN"

    # Upgrade to Advanced -> `export_csv` succeeds immediately.
    with control_plane_session(reason="pytest_upgrade_advanced", auto_commit=True) as s:
        adv_plan = s.execute(
            select(SubscriptionPlan).where(
                SubscriptionPlan.code == "advanced",
                SubscriptionPlan.billing_interval == "monthly",
            )
        ).scalar_one()
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == tid)
        ).scalar_one()
        sub.plan_id = adv_plan.id
        sub.status = "active"
    invalidate_entitlement_cache(tid)
    assert client.get("/api/v1/_test/export-csv", headers=hdr).status_code == 200

    # `grace_period`: GET allowed, POST blocked with 403 SUBSCRIPTION_READ_ONLY.
    with control_plane_session(reason="pytest_set_grace", auto_commit=True) as s:
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == tid)
        ).scalar_one()
        sub.status = "grace_period"
        sub.grace_ends_at = utcnow() + timedelta(days=5)
    invalidate_entitlement_cache(tid)
    assert client.get("/api/v1/_test/studio-resource", headers=hdr).status_code == 200
    grace_post = client.post("/api/v1/_test/studio-resource", headers=hdr)
    assert grace_post.status_code == 403
    assert grace_post.json()["error"]["code"] == "SUBSCRIPTION_READ_ONLY"

    # `expired` / `cancelled`: blocked with 403 SUBSCRIPTION_INACTIVE (/auth/me stays open!).
    for blocked_state in ("expired", "cancelled"):
        with control_plane_session(reason="pytest_set_inactive", auto_commit=True) as s:
            sub = s.execute(
                select(TenantSubscription).where(TenantSubscription.tenant_id == tid)
            ).scalar_one()
            sub.status = blocked_state
        invalidate_entitlement_cache(tid)
        r = client.get("/api/v1/_test/studio-resource", headers=hdr)
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "SUBSCRIPTION_INACTIVE"
        assert client.get("/api/v1/auth/me", headers=hdr).status_code == 200

    # `suspended`: blocked with 403 TENANT_SUSPENDED.
    with control_plane_session(reason="pytest_set_suspended", auto_commit=True) as s:
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == tid)
        ).scalar_one()
        sub.status = "suspended"
    invalidate_entitlement_cache(tid)
    susp = client.get("/api/v1/_test/studio-resource", headers=hdr)
    assert susp.status_code == 403
    assert susp.json()["error"]["code"] == "TENANT_SUSPENDED"

    # Restore to Basic (`max_monthly_invoices = 75`) & test atomic concurrent FOR UPDATE quota!
    with control_plane_session(reason="pytest_seed_quota_edge", auto_commit=True) as s:
        basic_plan = s.execute(
            select(SubscriptionPlan).where(
                SubscriptionPlan.code == "basic",
                SubscriptionPlan.billing_interval == "monthly",
            )
        ).scalar_one()
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == tid)
        ).scalar_one()
        sub.plan_id = basic_plan.id
        sub.status = "active"
        now = utcnow()
        s.add(
            UsageCounter(
                id=new_uuid(),
                tenant_id=tid,
                metric_key="invoices_monthly",
                period_key=f"{now.year:04d}-{now.month:02d}",
                current_value=74,  # Exactly 1 slot left!
            )
        )
    invalidate_entitlement_cache(tid)

    def _attempt_consume(_: int) -> str:
        try:
            with tenant_session(tid, auto_commit=True) as session:
                eff = load_effective_subscription(session, tid)
                consume_quota(
                    session,
                    tenant_id=tid,
                    subscription=eff,
                    metric_key="invoices_monthly",
                    limit_key="max_monthly_invoices",
                    delta=1,
                )
            return "OK"
        except QuotaExceededError:
            return "QUOTA_EXCEEDED"

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(_attempt_consume, range(8)))

    assert outcomes.count("OK") == 1, outcomes
    assert outcomes.count("QUOTA_EXCEEDED") == 7, outcomes
