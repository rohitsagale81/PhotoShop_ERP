"""Integration & security tests for expenses, cashbook, profit reports, and support tickets."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.security import hash_password
from app.db.base import new_uuid, utcnow
from app.db.models import (
    AuditLog,
    DocumentSequence,
    Expense,
    IdempotencyKey,
    Payment,
    PlanEntitlement,
    RefreshTokenFamily,
    StudioSignupRequest,
    SubscriptionPlan,
    SuperAdmin,
    SupportTicket,
    SupportTicketMessage,
    Tenant,
    TenantSetting,
    TenantSubscription,
    UsageCounter,
    User,
)
from app.db.session import control_plane_session
from app.main import create_app
from app.modules.auth.service import provision_tenant_from_signup_request
from app.modules.subscriptions.guards import invalidate_entitlement_cache


def _cleanup(tenant_ids: list[str], admin_ids: list[str]) -> None:
    with control_plane_session(reason="pytest_cleanup_exp_sup", auto_commit=True) as s:
        if tenant_ids:
            s.execute(
                delete(SupportTicketMessage).where(SupportTicketMessage.tenant_id.in_(tenant_ids))
            )
            s.execute(delete(SupportTicket).where(SupportTicket.tenant_id.in_(tenant_ids)))
            s.execute(delete(Expense).where(Expense.tenant_id.in_(tenant_ids)))
            s.execute(delete(Payment).where(Payment.tenant_id.in_(tenant_ids)))
            s.execute(
                delete(StudioSignupRequest).where(
                    StudioSignupRequest.created_tenant_id.in_(tenant_ids)
                )
            )
            s.execute(delete(IdempotencyKey).where(IdempotencyKey.tenant_id.in_(tenant_ids)))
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


def _provision_studio(client: TestClient, tag: str) -> dict:
    email = f"exp-{tag}@phototest.example"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "studioName": f"Studio {tag}",
            "ownerName": f"Owner {tag}",
            "email": email,
            "password": "StrongPassword!123",
        },
    )
    assert reg.status_code == 202, reg.text
    req_id = reg.json()["data"]["requestId"]
    with control_plane_session(reason="pytest_approve_exp_sup", auto_commit=True) as s:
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


@pytest.fixture()
def ctx():
    app = create_app()
    tenant_ids: list[str] = []
    admin_ids: list[str] = []
    tag_a = new_uuid()[:8]
    tag_b = new_uuid()[:8]
    admin_id = new_uuid()
    admin_email = f"sup-adm-{tag_a}@phototest.example"
    admin_ids.append(admin_id)
    with control_plane_session(reason="pytest_seed_admin_sup", auto_commit=True) as s:
        s.add(
            SuperAdmin(
                id=admin_id,
                full_name="Support Admin",
                email=admin_email,
                password_hash=hash_password("AdminPass!2026"),
                status="active",
            )
        )

    with TestClient(app) as client:
        adm_login = client.post(
            "/api/v1/admin/auth/login",
            json={"email": admin_email, "password": "AdminPass!2026"},
        )
        assert adm_login.status_code == 200
        adm_hdr = {"Authorization": f"Bearer {adm_login.json()['data']['accessToken']}"}

        da = _provision_studio(client, tag_a)
        db = _provision_studio(client, tag_b)
        tenant_ids.extend([da["tenant"]["id"], db["tenant"]["id"]])
        try:
            yield {
                "client": client,
                "adm_hdr": adm_hdr,
                "tid_a": da["tenant"]["id"],
                "tid_b": db["tenant"]["id"],
                "hdr_a": {"Authorization": f"Bearer {da['accessToken']}"},
                "hdr_b": {"Authorization": f"Bearer {db['accessToken']}"},
            }
        finally:
            _cleanup(tenant_ids, admin_ids)


def test_expenses_crud_isolation_receipt_svg_block_grace_and_profit_cashbook(ctx) -> None:
    client = ctx["client"]
    hdr_a = ctx["hdr_a"]
    hdr_b = ctx["hdr_b"]
    tid_a = ctx["tid_a"]
    today_str = date.today().isoformat()

    # Reject SVG receipt metadata strictly.
    bad_svg = client.post(
        "/api/v1/expenses",
        headers=hdr_a,
        json={
            "category": "equipment_purchase",
            "title": "Tripod",
            "amountPaise": 500000,
            "paymentMode": "upi",
            "expenseDate": today_str,
            "receipt": {"filename": "evil.svg", "mimeType": "image/svg+xml", "sizeBytes": 1200},
        },
    )
    assert bad_svg.status_code == 400

    # Idempotent create with valid PNG receipt metadata.
    create_payload = {
        "category": "equipment_purchase",
        "title": "Godox Flash",
        "vendorName": "FotoMart",
        "amountPaise": 1000000,
        "taxPaise": 180000,
        "paymentMode": "cash",
        "expenseDate": today_str,
        "receipt": {"filename": "bill.png", "mimeType": "image/png", "sizeBytes": 42000},
    }
    r1 = client.post(
        "/api/v1/expenses",
        headers={**hdr_a, "Idempotency-Key": "exp-key-1"},
        json=create_payload,
    )
    r2 = client.post(
        "/api/v1/expenses",
        headers={**hdr_a, "Idempotency-Key": "exp-key-1"},
        json=create_payload,
    )
    assert r1.status_code == 201, r1.text
    assert r2.status_code == 201
    exp_a = r1.json()["data"]
    assert exp_a["id"] == r2.json()["data"]["id"]
    assert exp_a["totalPaise"] == 1180000
    assert exp_a["receipt"]["objectKey"].startswith(f"tenants/{tid_a}/expenses/receipts/")

    # Cross-tenant isolation: Studio B cannot read or modify Studio A's expense.
    assert client.get(f"/api/v1/expenses/{exp_a['id']}", headers=hdr_b).status_code == 404
    assert (
        client.patch(
            f"/api/v1/expenses/{exp_a['id']}",
            headers=hdr_b,
            json={"expectedVersion": 1, "title": "Tampered"},
        ).status_code
        == 404
    )

    # Optimistic lock conflict -> 409 STALE_VERSION.
    upd_ok = client.patch(
        f"/api/v1/expenses/{exp_a['id']}",
        headers=hdr_a,
        json={"expectedVersion": 1, "title": "Godox Flash AD200"},
    )
    assert upd_ok.status_code == 200
    stale = client.patch(
        f"/api/v1/expenses/{exp_a['id']}",
        headers=hdr_a,
        json={"expectedVersion": 1, "title": "Stale"},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "STALE_VERSION"

    # Dashboard & Revenue report include expensesPaise and netProfitEstimatePaise.
    dash = client.get("/api/v1/reports/dashboard", headers=hdr_a).json()["data"]
    assert dash["monthlyExpensesPaise"] == 1180000
    assert dash["netProfitEstimatePaise"] == dash["monthlyRevenueMinor"] - 1180000

    cashbook = client.get(
        f"/api/v1/reports/cashbook?targetDate={today_str}", headers=hdr_a
    ).json()["data"]
    assert cashbook["summary"]["totalExpensesPaise"] == 1180000
    assert cashbook["summary"]["netCashInHandPaise"] == -1180000

    # Grace period read-only blocks expense mutations with 403 SUBSCRIPTION_READ_ONLY.
    with control_plane_session(reason="pytest_set_grace_exp", auto_commit=True) as s:
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == tid_a)
        ).scalar_one()
        sub.status = "grace_period"
        sub.grace_ends_at = utcnow() + timedelta(days=5)
    invalidate_entitlement_cache(tid_a)

    assert client.get("/api/v1/expenses", headers=hdr_a).status_code == 200
    blocked = client.post(
        "/api/v1/expenses",
        headers=hdr_a,
        json={
            "category": "rent",
            "title": "Studio Rent",
            "amountPaise": 1500000,
            "paymentMode": "bank_transfer",
            "expenseDate": today_str,
        },
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "SUBSCRIPTION_READ_ONLY"


def test_support_tickets_owner_isolation_and_super_admin_queue(ctx) -> None:
    client = ctx["client"]
    hdr_a = ctx["hdr_a"]
    hdr_b = ctx["hdr_b"]
    adm_hdr = ctx["adm_hdr"]

    # Studio A creates ticket.
    created = client.post(
        "/api/v1/support/tickets",
        headers=hdr_a,
        json={
            "subject": "80mm thermal slip width",
            "moduleArea": "invoices",
            "priority": "high",
            "message": "Margins look slightly tight on my Epson printer.",
        },
    )
    assert created.status_code == 201, created.text
    t_id = created.json()["data"]["id"]
    assert created.json()["data"]["status"] == "open"

    # Studio B CANNOT view or reply to Studio A's ticket.
    assert client.get(f"/api/v1/support/tickets/{t_id}", headers=hdr_b).status_code == 404
    assert (
        client.post(
            f"/api/v1/support/tickets/{t_id}/messages",
            headers=hdr_b,
            json={"body": "Snooping"},
        ).status_code
        == 404
    )
    # Studio Owner CANNOT hit Super Admin queue.
    assert client.get("/api/v1/admin/tickets", headers=hdr_a).status_code == 401

    # Super Admin lists, assigns, and replies.
    queue = client.get("/api/v1/admin/tickets?status=open&priority=high", headers=adm_hdr)
    assert queue.status_code == 200
    assert any(t["id"] == t_id for t in queue.json()["data"]["items"])

    upd = client.patch(
        f"/api/v1/admin/tickets/{t_id}",
        headers=adm_hdr,
        json={"assignToMe": True, "status": "in_progress"},
    )
    assert upd.status_code == 200
    assert upd.json()["data"]["status"] == "in_progress"

    reply = client.post(
        f"/api/v1/admin/tickets/{t_id}/messages",
        headers=adm_hdr,
        json={"body": "Adjusted thermal template guidance — please test again.", "nextStatus": "waiting_owner"},
    )
    assert reply.status_code == 201
    assert reply.json()["data"]["status"] == "waiting_owner"
    assert len(reply.json()["data"]["messages"]) == 2

    # Studio A follows up (auto-reopens waiting_owner -> open), then closes.
    owner_reply = client.post(
        f"/api/v1/support/tickets/{t_id}/messages",
        headers=hdr_a,
        json={"body": "Works cleanly now, thanks!"},
    )
    assert owner_reply.status_code == 201
    assert owner_reply.json()["data"]["status"] == "open"

    closed = client.post(
        f"/api/v1/support/tickets/{t_id}/status",
        headers=hdr_a,
        json={"status": "closed"},
    )
    assert closed.status_code == 200
    assert closed.json()["data"]["status"] == "closed"


def test_audit_logs_tenant_scoped_filters_and_redaction(ctx) -> None:
    client = ctx["client"]
    hdr_a = ctx["hdr_a"]
    hdr_b = ctx["hdr_b"]
    adm_hdr = ctx["adm_hdr"]

    # Generate distinct actions for Studio A only.
    exp = client.post(
        "/api/v1/expenses",
        headers=hdr_a,
        json={
            "category": "rent",
            "title": "Rent Audit Check",
            "amountPaise": 500000,
            "paymentMode": "bank_transfer",
            "expenseDate": date.today().isoformat(),
        },
    )
    assert exp.status_code == 201
    exp_id = exp.json()["data"]["id"]

    tkt = client.post(
        "/api/v1/support/tickets",
        headers=hdr_a,
        json={
            "subject": "Audit ticket visibility",
            "moduleArea": "settings",
            "priority": "low",
            "message": "Checking redacted super admin actorId.",
        },
    )
    assert tkt.status_code == 201
    t_id = tkt.json()["data"]["id"]
    client.post(
        f"/api/v1/admin/tickets/{t_id}/messages",
        headers=adm_hdr,
        json={"body": "Admin reply"},
    )

    # Studio A sees all own logs including expense + super admin reply (with actorId redacted).
    logs_a = client.get("/api/v1/audit-logs?category=all", headers=hdr_a)
    assert logs_a.status_code == 200, logs_a.text
    items_a = logs_a.json()["data"]["items"]
    assert any(r["entityId"] == exp_id and r["action"] == "expense.created" for r in items_a)
    admin_rows = [r for r in items_a if r["actorType"] == "SUPER_ADMIN"]
    assert admin_rows, "Expected SUPER_ADMIN event scoped to tenant A"
    assert all(r["actorId"] is None for r in admin_rows)
    assert "passwordHash" not in logs_a.text

    # Category filter returns strictly matching entity types.
    exp_only = client.get("/api/v1/audit-logs?category=expenses", headers=hdr_a)
    assert exp_only.status_code == 200
    assert all(r["entityType"] == "expense" for r in exp_only.json()["data"]["items"])

    # Studio B CANNOT see any of Studio A's activity.
    logs_b = client.get("/api/v1/audit-logs?category=all", headers=hdr_b)
    assert logs_b.status_code == 200
    assert exp_id not in logs_b.text
    assert t_id not in logs_b.text

    # Super Admin token rejected on studio audit-logs route (audience mismatch).
    assert client.get("/api/v1/audit-logs", headers=adm_hdr).status_code == 401


def test_dashboard_sales_periods_trend_and_notifications(ctx) -> None:
    client = ctx["client"]
    hdr_a = ctx["hdr_a"]
    hdr_b = ctx["hdr_b"]

    for period in ("today", "yesterday", "last_7d"):
        resp = client.get(f"/api/v1/reports/dashboard?salesPeriod={period}", headers=hdr_a)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["salesPeriod"] == period
        assert data["selectedSale"]["period"] == period
        assert len(data["salesTrend"]) == 7
        assert set(data["bookingsByStatus"].keys()) == {
            "pending",
            "confirmed",
            "rescheduled",
            "completed",
            "cancelled",
        }

    # Invalid salesPeriod rejected with 400 VALIDATION_ERROR.
    assert client.get("/api/v1/reports/dashboard?salesPeriod=invalid", headers=hdr_a).status_code == 400

    # Create a grace-period state alert for Studio A only & verify notifications isolation.
    with control_plane_session(reason="pytest_grace_notif", auto_commit=True) as s:
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == ctx["tid_a"])
        ).scalar_one()
        sub.status = "grace_period"
        sub.grace_ends_at = utcnow() + timedelta(days=3)
    invalidate_entitlement_cache(ctx["tid_a"])

    notif_a = client.get("/api/v1/reports/notifications", headers=hdr_a)
    assert notif_a.status_code == 200, notif_a.text
    nd = notif_a.json()["data"]
    assert nd["counts"]["states"] >= 1
    assert any(i["id"] == "state-sub-grace_period" for i in nd["items"])

    notif_b = client.get("/api/v1/reports/notifications", headers=hdr_b)
    assert notif_b.status_code == 200
    assert not any(i["id"] == "state-sub-grace_period" for i in notif_b.json()["data"]["items"])
