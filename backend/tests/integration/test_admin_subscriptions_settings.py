"""Integration & security tests for super_admin, subscriptions, and settings modules.

Runs against the live MySQL `Studio_Erp` database and cleans up all test artifacts in teardown.
"""

from __future__ import annotations

import hashlib
import hmac

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.security import hash_password
from app.db.base import new_uuid, utcnow
from app.db.models import (
    AuditLog,
    DocumentSequence,
    IdempotencyKey,
    PlanEntitlement,
    RefreshTokenFamily,
    StudioSignupRequest,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
    SuperAdmin,
    Tenant,
    TenantSetting,
    TenantSubscription,
    UsageCounter,
    User,
)
from app.db.session import control_plane_session
from app.main import create_app
from app.modules.subscriptions.guards import is_entitlement_cached
from app.modules.subscriptions.provider import get_saas_billing_provider


def _cleanup(
    tenant_ids: list[str],
    admin_ids: list[str],
    plan_ids: list[str],
    req_ids: list[str] | None = None,
) -> None:
    with control_plane_session(reason="pytest_cleanup_p2_p4", auto_commit=True) as s:
        if req_ids:
            s.execute(delete(StudioSignupRequest).where(StudioSignupRequest.id.in_(req_ids)))
        if tenant_ids:
            s.execute(
                delete(StudioSignupRequest).where(
                    StudioSignupRequest.created_tenant_id.in_(tenant_ids)
                )
            )
            s.execute(delete(IdempotencyKey).where(IdempotencyKey.tenant_id.in_(tenant_ids)))
            s.execute(delete(SubscriptionPayment).where(SubscriptionPayment.tenant_id.in_(tenant_ids)))
            s.execute(delete(SubscriptionInvoice).where(SubscriptionInvoice.tenant_id.in_(tenant_ids)))
            s.execute(delete(AuditLog).where(AuditLog.tenant_id.in_(tenant_ids)))
            s.execute(delete(RefreshTokenFamily).where(RefreshTokenFamily.tenant_id.in_(tenant_ids)))
            s.execute(delete(UsageCounter).where(UsageCounter.tenant_id.in_(tenant_ids)))
            s.execute(delete(DocumentSequence).where(DocumentSequence.tenant_id.in_(tenant_ids)))
            s.execute(delete(TenantSetting).where(TenantSetting.tenant_id.in_(tenant_ids)))
            s.execute(delete(TenantSubscription).where(TenantSubscription.tenant_id.in_(tenant_ids)))
            s.execute(delete(User).where(User.tenant_id.in_(tenant_ids)))
            s.execute(delete(Tenant).where(Tenant.id.in_(tenant_ids)))
        if admin_ids:
            s.execute(delete(AuditLog).where(AuditLog.actor_id.in_(admin_ids)))
            s.execute(
                delete(RefreshTokenFamily).where(RefreshTokenFamily.super_admin_id.in_(admin_ids))
            )
            s.execute(delete(SuperAdmin).where(SuperAdmin.id.in_(admin_ids)))
        if plan_ids:
            s.execute(delete(PlanEntitlement).where(PlanEntitlement.plan_id.in_(plan_ids)))
            s.execute(delete(SubscriptionPlan).where(SubscriptionPlan.id.in_(plan_ids)))


@pytest.fixture()
def env_ctx():
    app = create_app()
    tenant_ids: list[str] = []
    admin_ids: list[str] = []
    plan_ids: list[str] = []
    req_ids: list[str] = []

    tag = new_uuid()[:8]
    admin_id = new_uuid()
    admin_email = f"super-{tag}@phototest.example"
    admin_ids.append(admin_id)
    with control_plane_session(reason="pytest_seed_super_admin_p2", auto_commit=True) as s:
        s.add(
            SuperAdmin(
                id=admin_id,
                full_name="Platform Admin",
                email=admin_email,
                password_hash=hash_password("SuperAdmin!2026"),
                status="active",
                mfa_enabled=True,
            )
        )

    with TestClient(app) as client:
        admin_login = client.post(
            "/api/v1/admin/auth/login",
            json={"email": admin_email, "password": "SuperAdmin!2026"},
        )
        assert admin_login.status_code == 200
        admin_hdr = {"Authorization": f"Bearer {admin_login.json()['data']['accessToken']}"}

        owner_email = f"owner-{tag}@phototest.example"
        owner_phone = f"+9197{int(tag, 16) % 100_000_000:08d}"
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "studioName": f"Lens Craft {tag}",
                "ownerName": f"Rohit {tag}",
                "email": owner_email,
                "phoneE164": owner_phone,
                "city": "Pune",
                "password": "OwnerPassword!2026",
            },
        )
        assert reg.status_code == 202, reg.text
        req_id = reg.json()["data"]["requestId"]
        req_ids.append(req_id)

        approve = client.post(
            f"/api/v1/admin/requests/{req_id}/approve",
            headers=admin_hdr,
            json={},
        )
        assert approve.status_code == 200, approve.text
        tid = approve.json()["data"]["tenantId"]
        tenant_ids.append(tid)

        login = client.post(
            "/api/v1/auth/login",
            json={"email": owner_email, "password": "OwnerPassword!2026"},
        )
        assert login.status_code == 200, login.text
        studio_data = login.json()["data"]
        studio_hdr = {"Authorization": f"Bearer {studio_data['accessToken']}"}

        try:
            yield {
                "client": client,
                "admin_hdr": admin_hdr,
                "studio_hdr": studio_hdr,
                "studio_email": studio_data["user"]["email"],
                "tenant_id": tid,
                "admin_id": admin_id,
                "tenant_ids": tenant_ids,
                "plan_ids": plan_ids,
                "req_ids": req_ids,
            }
        finally:
            _cleanup(tenant_ids, admin_ids, plan_ids, req_ids)


def test_super_admin_vs_studio_owner_isolation_and_no_pii_dump(env_ctx) -> None:
    client = env_ctx["client"]
    admin_hdr = env_ctx["admin_hdr"]
    studio_hdr = env_ctx["studio_hdr"]
    tid = env_ctx["tenant_id"]

    # Studio owner CANNOT hit any /api/v1/admin/* endpoint (audience mismatch -> 401).
    for path in (
        "/api/v1/admin/tenants",
        "/api/v1/admin/plans",
        "/api/v1/admin/kpis",
        "/api/v1/admin/requests",
    ):
        assert client.get(path, headers=studio_hdr).status_code == 401

    # Super admin CANNOT hit studio endpoints (audience mismatch -> 401).
    for path in ("/api/v1/settings", "/api/v1/subscriptions/current", "/api/v1/subscriptions/plans"):
        assert client.get(path, headers=admin_hdr).status_code == 401

    # Admin tenant list & inspect expose metadata ONLY (zero email/phone/password_hash dump!).
    t_list = client.get("/api/v1/admin/tenants", headers=admin_hdr)
    assert t_list.status_code == 200
    assert env_ctx["studio_email"] not in t_list.text
    assert "passwordHash" not in t_list.text

    t_detail = client.get(f"/api/v1/admin/tenants/{tid}", headers=admin_hdr)
    assert t_detail.status_code == 200
    assert env_ctx["studio_email"] not in t_detail.text
    assert "passwordHash" not in t_detail.text
    assert "ownerPosture" in t_detail.json()["data"]

    # Admin KPIs respond cleanly.
    kpis = client.get("/api/v1/admin/kpis", headers=admin_hdr)
    assert kpis.status_code == 200
    assert kpis.json()["data"]["tenants"]["total"] >= 1


def test_approval_gated_signup_pending_approve_and_reject(env_ctx) -> None:
    client = env_ctx["client"]
    admin_hdr = env_ctx["admin_hdr"]
    tenant_ids = env_ctx["tenant_ids"]
    req_ids = env_ctx["req_ids"]

    tag_ok = new_uuid()[:8]
    tag_rej = new_uuid()[:8]
    email_ok = f"pending-ok-{tag_ok}@phototest.example"
    email_rej = f"pending-rej-{tag_rej}@phototest.example"
    phone_ok = f"+9196{int(tag_ok, 16) % 100_000_000:08d}"

    # 1. Public registration creates pending request (202, NO tokens, NO cookies).
    sub_ok = client.post(
        "/api/v1/auth/register",
        json={
            "studioName": f"Approved Studio {tag_ok}",
            "ownerName": "Aarav Patel",
            "email": email_ok,
            "phoneE164": phone_ok,
            "city": "Mumbai",
            "password": "StudioPassword!123",
            "requestedPlanCode": "advanced",
            "billingCycle": "yearly",
            "notes": "Wedding studio pilot",
        },
    )
    assert sub_ok.status_code == 202, sub_ok.text
    ok_data = sub_ok.json()["data"]
    assert ok_data["status"] == "pending"
    assert "accessToken" not in ok_data
    assert "ps_rt" not in sub_ok.cookies
    req_ok_id = ok_data["requestId"]
    req_ids.append(req_ok_id)

    # 2. Duplicate email or phone while pending returns 409.
    dup_email = client.post(
        "/api/v1/auth/register",
        json={
            "studioName": "Dup Studio",
            "ownerName": "Dup",
            "email": email_ok,
            "password": "StudioPassword!123",
        },
    )
    assert dup_email.status_code == 409
    dup_phone = client.post(
        "/api/v1/auth/register",
        json={
            "studioName": "Dup Phone",
            "ownerName": "Dup",
            "email": f"other-{tag_ok}@phototest.example",
            "phoneE164": phone_ok,
            "password": "StudioPassword!123",
        },
    )
    assert dup_phone.status_code == 409

    # 3. Login before approval returns 403 REGISTRATION_PENDING.
    login_pending = client.post(
        "/api/v1/auth/login",
        json={"email": email_ok, "password": "StudioPassword!123"},
    )
    assert login_pending.status_code == 403
    assert login_pending.json()["error"]["code"] == "REGISTRATION_PENDING"

    # 4. Super Admin KPIs and request queue expose pending count without passwordHash.
    kpis = client.get("/api/v1/admin/kpis", headers=admin_hdr)
    assert kpis.status_code == 200
    assert kpis.json()["data"]["pendingSignupRequests"] >= 1

    queue = client.get("/api/v1/admin/requests?status=pending", headers=admin_hdr)
    assert queue.status_code == 200
    matched = [r for r in queue.json()["data"]["items"] if r["id"] == req_ok_id]
    assert len(matched) == 1
    assert "passwordHash" not in matched[0]
    assert "password_hash" not in matched[0]

    # 5. Approve -> tenant provisioned atomically -> Studio Owner login succeeds!
    app_resp = client.post(
        f"/api/v1/admin/requests/{req_ok_id}/approve",
        headers=admin_hdr,
        json={},
    )
    assert app_resp.status_code == 200, app_resp.text
    tenant_ids.append(app_resp.json()["data"]["tenantId"])

    login_ok = client.post(
        "/api/v1/auth/login",
        json={"email": email_ok, "password": "StudioPassword!123"},
    )
    assert login_ok.status_code == 200, login_ok.text
    assert login_ok.json()["data"]["accessToken"]

    # 6. Rejected signup -> login stays blocked with 403 REGISTRATION_REJECTED.
    sub_rej = client.post(
        "/api/v1/auth/register",
        json={
            "studioName": f"Spam Studio {tag_rej}",
            "ownerName": "Test User",
            "email": email_rej,
            "password": "StudioPassword!123",
        },
    )
    assert sub_rej.status_code == 202
    req_rej_id = sub_rej.json()["data"]["requestId"]
    req_ids.append(req_rej_id)

    rej_resp = client.post(
        f"/api/v1/admin/requests/{req_rej_id}/reject",
        headers=admin_hdr,
        json={"reason": "Unverified studio details"},
    )
    assert rej_resp.status_code == 200, rej_resp.text
    assert rej_resp.json()["data"]["status"] == "rejected"

    login_rej = client.post(
        "/api/v1/auth/login",
        json={"email": email_rej, "password": "StudioPassword!123"},
    )
    assert login_rej.status_code == 403
    assert login_rej.json()["error"]["code"] == "REGISTRATION_REJECTED"
    assert "Unverified studio details" in login_rej.json()["error"]["message"]


def test_manual_saas_activation_idempotency_and_cache_invalidation(env_ctx) -> None:
    client = env_ctx["client"]
    admin_hdr = env_ctx["admin_hdr"]
    studio_hdr = env_ctx["studio_hdr"]
    tid = env_ctx["tenant_id"]

    # Studio owner reads current (Basic trial) -> populates entitlement cache!
    curr_before = client.get("/api/v1/subscriptions/current", headers=studio_hdr)
    assert curr_before.status_code == 200
    assert curr_before.json()["data"]["plan"]["code"] == "basic"
    assert curr_before.json()["data"]["entitlements"]["custom_branding"] is False
    for metric in ("bookings_monthly", "orders_monthly", "invoices_monthly"):
        assert metric in curr_before.json()["data"]["quotaUsage"]
    assert is_entitlement_cached(tid) is True

    # Basic plan blocks custom logo upload metadata with 403 ENTITLEMENT_NOT_IN_PLAN.
    logo_basic = client.post(
        "/api/v1/settings/logo",
        headers=studio_hdr,
        json={"filename": "logo.png", "mimeType": "image/png", "sizeBytes": 12000},
    )
    assert logo_basic.status_code == 403
    assert logo_basic.json()["error"]["code"] == "ENTITLEMENT_NOT_IN_PLAN"

    # Studio owner lists public plans and requests Advanced upgrade (unpaid SaaS invoice).
    plans = client.get("/api/v1/subscriptions/plans", headers=studio_hdr).json()["data"]
    assert len(plans) == 6
    adv_plan = next(p for p in plans if p["code"] == "advanced" and p["billingInterval"] == "monthly")

    req_res = client.post(
        "/api/v1/subscriptions/requests",
        headers={**studio_hdr, "Idempotency-Key": f"sub-req-{tid[:8]}"},
        json={"planId": adv_plan["id"], "requestType": "upgrade", "notes": "Will pay via NEFT"},
    )
    assert req_res.status_code == 201
    req_data = req_res.json()["data"]
    assert req_data["invoiceNumber"].startswith("SAAS/")
    assert req_data["checkoutMode"] == "manual_instructions"
    assert req_data["grandTotalMinor"] == 117882  # ₹999 + 18% GST = ₹1,178.82

    # Replay request with identical Idempotency-Key returns same invoice (no duplicate!).
    req_replay = client.post(
        "/api/v1/subscriptions/requests",
        headers={**studio_hdr, "Idempotency-Key": f"sub-req-{tid[:8]}"},
        json={"planId": adv_plan["id"], "requestType": "upgrade", "notes": "Will pay via NEFT"},
    )
    assert req_replay.status_code == 201
    assert req_replay.json()["data"]["invoiceNumber"] == req_data["invoiceNumber"]

    # Super Admin manually activates Advanced subscription after bank UTR confirmation.
    act_payload = {
        "tenantId": tid,
        "planId": adv_plan["id"],
        "existingInvoiceId": req_data["subscriptionInvoiceId"],
        "paymentMode": "neft",
        "referenceNumber": f"UTR{tid[:10].upper()}",
        "notes": "Verified in bank statement",
    }
    act_1 = client.post(
        "/api/v1/admin/subscriptions/activate",
        headers={**admin_hdr, "Idempotency-Key": f"act-{tid[:8]}"},
        json=act_payload,
    )
    assert act_1.status_code == 200, act_1.text
    assert act_1.json()["data"]["status"] == "active"
    assert act_1.json()["data"]["planCode"] == "advanced"
    assert is_entitlement_cached(tid) is False  # Cache evicted synchronously!

    # Replaying activation with same Idempotency-Key does NOT double-extend period or payment!
    act_2 = client.post(
        "/api/v1/admin/subscriptions/activate",
        headers={**admin_hdr, "Idempotency-Key": f"act-{tid[:8]}"},
        json=act_payload,
    )
    assert act_2.status_code == 200
    assert act_2.json()["data"]["currentPeriodEnd"] == act_1.json()["data"]["currentPeriodEnd"]
    assert act_2.json()["meta"]["idempotencyReplay"] is True

    # Very next STUDIO_OWNER call sees Advanced immediately (zero stale 60s cache!).
    curr_after = client.get("/api/v1/subscriptions/current", headers=studio_hdr)
    assert curr_after.status_code == 200
    assert curr_after.json()["data"]["plan"]["code"] == "advanced"
    assert curr_after.json()["data"]["status"] == "active"
    assert curr_after.json()["data"]["entitlements"]["custom_branding"] is True

    # SaaS billing history shows the settled SaaS invoice & payment.
    hist = client.get("/api/v1/subscriptions/billing-history", headers=studio_hdr).json()["data"]
    assert len(hist["invoices"]) == 1
    assert hist["invoices"][0]["status"] == "paid"
    assert len(hist["payments"]) == 1
    assert hist["payments"][0]["paymentProvider"] == "manual"

    # Admin plan edit invalidates cache immediately; verify Razorpay HMAC adapter contract too.
    rzp = get_saas_billing_provider("razorpay")
    raw_body = b'{"event":"payment.captured","event_id":"evt_123"}'
    sig = hmac.new(b"test_secret", raw_body, hashlib.sha256).hexdigest()
    assert rzp.verify_webhook_signature(raw_body=raw_body, signature_header=sig, webhook_secret="test_secret")
    assert not rzp.verify_webhook_signature(raw_body=raw_body, signature_header="bad", webhook_secret="test_secret")

    # Create a custom plan version and clean it up in fixture teardown.
    created_plan = client.post(
        "/api/v1/admin/plans",
        headers=admin_hdr,
        json={
            "code": "basic",
            "name": "Basic v99 Test",
            "billingInterval": "monthly",
            "planVersion": 99,
            "priceMinor": 59900,
            "isPublic": False,
            "entitlements": [
                {"featureKey": "print_thermal", "valueType": "boolean", "boolValue": True}
            ],
        },
    )
    assert created_plan.status_code == 201
    env_ctx["plan_ids"].append(created_plan.json()["data"]["id"])
    upd_plan = client.patch(
        f"/api/v1/admin/plans/{created_plan.json()['data']['id']}",
        headers=admin_hdr,
        json={"priceMinor": 64900},
    )
    assert upd_plan.status_code == 200
    assert is_entitlement_cached(tid) is False


def test_suspend_revokes_session_and_reactivate_restores(env_ctx) -> None:
    client = env_ctx["client"]
    admin_hdr = env_ctx["admin_hdr"]
    studio_hdr = env_ctx["studio_hdr"]
    tid = env_ctx["tenant_id"]

    # Suspend atomically revokes tokens (token_version++ + refresh families revoked).
    susp = client.post(
        f"/api/v1/admin/tenants/{tid}/suspend",
        headers=admin_hdr,
        json={"reason": "Policy review pending verification"},
    )
    assert susp.status_code == 200
    assert susp.json()["data"]["status"] == "suspended"

    # Existing JWT immediately fails with 401 TOKEN_REVOKED.
    after_susp = client.get("/api/v1/settings", headers=studio_hdr)
    assert after_susp.status_code == 401
    assert after_susp.json()["error"]["code"] == "TOKEN_REVOKED"

    # Reactivate restores access cleanly.
    react = client.post(
        f"/api/v1/admin/tenants/{tid}/reactivate",
        headers=admin_hdr,
        json={"reason": "Verification cleared", "restoreSubscriptionStatus": "active"},
    )
    assert react.status_code == 200
    assert react.json()["data"]["status"] == "active"

    # Re-login succeeds cleanly.
    relogin = client.post(
        "/api/v1/auth/login",
        json={"email": env_ctx["studio_email"], "password": "OwnerPassword!2026"},
    )
    assert relogin.status_code == 200
    new_hdr = {"Authorization": f"Bearer {relogin.json()['data']['accessToken']}"}
    assert client.get("/api/v1/settings", headers=new_hdr).status_code == 200


def test_settings_updates_validation_logo_no_svg_and_grace_read_only(env_ctx) -> None:
    client = env_ctx["client"]
    admin_hdr = env_ctx["admin_hdr"]
    studio_hdr = env_ctx["studio_hdr"]
    tid = env_ctx["tenant_id"]

    # Upgrade to Advanced so `custom_branding` is enabled.
    plans = client.get("/api/v1/subscriptions/plans", headers=studio_hdr).json()["data"]
    adv_plan = next(p for p in plans if p["code"] == "advanced" and p["billingInterval"] == "monthly")
    assert (
        client.post(
            "/api/v1/admin/subscriptions/activate",
            headers=admin_hdr,
            json={
                "tenantId": tid,
                "planId": adv_plan["id"],
                "paymentMode": "upi",
                "referenceNumber": f"UPI{tid[:10].upper()}",
            },
        ).status_code
        == 200
    )

    # Valid GST/FY/UPI settings update succeeds and increments optimistic lock version.
    initial = client.get("/api/v1/settings", headers=studio_hdr).json()["data"]
    assert "paymentMethodLabels" in initial
    upd = client.patch(
        "/api/v1/settings",
        headers=studio_hdr,
        json={
            "expectedVersion": initial["version"],
            "studioLegalName": "Lens Craft Studios Pvt Ltd",
            "gstEnabled": True,
            "gstin": "27AAPFU0939F1ZV",
            "stateCode": "27",
            "invoicePrefix": "LCS",
            "fyStartMonth": 4,
            "defaultPrintFormat": "thermal80",
            "upiId": "lenscraft@okicici",
        },
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["data"]["version"] == initial["version"] + 1
    assert upd.json()["data"]["invoicePrefix"] == "LCS"

    # Stale expectedVersion returns 409 STALE_VERSION.
    stale = client.patch(
        "/api/v1/settings",
        headers=studio_hdr,
        json={"expectedVersion": initial["version"], "city": "Pune"},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "STALE_VERSION"

    # Invalid GSTIN rejected (400).
    bad_gst = client.patch(
        "/api/v1/settings",
        headers=studio_hdr,
        json={"gstin": "NOT-A-GSTIN"},
    )
    assert bad_gst.status_code == 400

    # SVG logo strictly rejected (400), path traversal rejected (400), MIME mismatch rejected (400).
    for bad_logo in (
        {"filename": "logo.svg", "mimeType": "image/svg+xml", "sizeBytes": 1024},
        {"filename": "../evil.png", "mimeType": "image/png", "sizeBytes": 1024},
        {"filename": "logo.png", "mimeType": "image/jpeg", "sizeBytes": 1024},
        {"filename": "huge.png", "mimeType": "image/png", "sizeBytes": 5 * 1024 * 1024},
    ):
        r = client.post("/api/v1/settings/logo", headers=studio_hdr, json=bad_logo)
        assert r.status_code in (400, 422), (bad_logo, r.text)

    # Valid PNG logo metadata accepted and saved under isolated random tenant prefix.
    good_logo = client.post(
        "/api/v1/settings/logo",
        headers=studio_hdr,
        json={"filename": "studio-logo.png", "mimeType": "image/png", "sizeBytes": 42000},
    )
    assert good_logo.status_code == 200, good_logo.text
    obj_key = good_logo.json()["data"]["objectKey"]
    assert obj_key.startswith(f"tenants/{tid}/branding/logo/")
    assert "studio-logo" not in obj_key  # Original user filename never embedded!

    # Put tenant into `grace_period` via Super Admin extend endpoint -> cache invalidated!
    ext = client.post(
        f"/api/v1/admin/subscriptions/{tid}/extend",
        headers=admin_hdr,
        json={"days": 7, "targetStatus": "grace_period", "reason": "Awaiting renewal transfer"},
    )
    assert ext.status_code == 200

    # In `grace_period`: GET settings succeeds, PATCH settings & POST logo return 403 SUBSCRIPTION_READ_ONLY!
    assert client.get("/api/v1/settings", headers=studio_hdr).status_code == 200
    grace_patch = client.patch("/api/v1/settings", headers=studio_hdr, json={"city": "Mumbai"})
    assert grace_patch.status_code == 403
    assert grace_patch.json()["error"]["code"] == "SUBSCRIPTION_READ_ONLY"
    grace_logo = client.post(
        "/api/v1/settings/logo",
        headers=studio_hdr,
        json={"filename": "new.png", "mimeType": "image/png", "sizeBytes": 5000},
    )
    assert grace_logo.status_code == 403
    assert grace_logo.json()["error"]["code"] == "SUBSCRIPTION_READ_ONLY"
