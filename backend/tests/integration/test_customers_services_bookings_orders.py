"""Integration tests for customers, services, bookings, and orders MVP modules.

Covers cross-tenant isolation, grace_period read-only 403 blocking, quota enforcement
(QUOTA_EXCEEDED), idempotency, soft booking overlap warnings, booking-to-order linkage,
counter accuracy (customers_total, catalog_total, bookings_monthly, orders_monthly),
and optimistic lock 409 STALE_VERSION.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db.base import new_uuid, utcnow
from app.db.models import (
    AuditLog,
    Booking,
    BookingItem,
    Customer,
    DocumentSequence,
    IdempotencyKey,
    Invoice,
    Order,
    OrderItem,
    Payment,
    RefreshTokenFamily,
    Service,
    StudioSignupRequest,
    Tenant,
    TenantSetting,
    TenantSubscription,
    UsageCounter,
    User,
)
from app.db.session import control_plane_session
from app.main import create_app
from app.modules.auth.service import provision_tenant_from_signup_request
from app.modules.subscriptions.guards import current_period_key, invalidate_entitlement_cache


def _cleanup_tenants(tenant_ids: list[str]) -> None:
    if not tenant_ids:
        return
    with control_plane_session(reason="pytest_cleanup_p5_p8", auto_commit=True) as s:
        s.execute(
            delete(StudioSignupRequest).where(
                StudioSignupRequest.created_tenant_id.in_(tenant_ids)
            )
        )
        s.execute(delete(IdempotencyKey).where(IdempotencyKey.tenant_id.in_(tenant_ids)))
        s.execute(delete(Payment).where(Payment.tenant_id.in_(tenant_ids)))
        s.execute(delete(Invoice).where(Invoice.tenant_id.in_(tenant_ids)))
        s.execute(delete(OrderItem).where(OrderItem.tenant_id.in_(tenant_ids)))
        s.execute(delete(Order).where(Order.tenant_id.in_(tenant_ids)))
        s.execute(delete(BookingItem).where(BookingItem.tenant_id.in_(tenant_ids)))
        s.execute(delete(Booking).where(Booking.tenant_id.in_(tenant_ids)))
        s.execute(delete(Service).where(Service.tenant_id.in_(tenant_ids)))
        s.execute(delete(Customer).where(Customer.tenant_id.in_(tenant_ids)))
        s.execute(delete(AuditLog).where(AuditLog.tenant_id.in_(tenant_ids)))
        s.execute(delete(RefreshTokenFamily).where(RefreshTokenFamily.tenant_id.in_(tenant_ids)))
        s.execute(delete(UsageCounter).where(UsageCounter.tenant_id.in_(tenant_ids)))
        s.execute(delete(DocumentSequence).where(DocumentSequence.tenant_id.in_(tenant_ids)))
        s.execute(delete(TenantSetting).where(TenantSetting.tenant_id.in_(tenant_ids)))
        s.execute(delete(TenantSubscription).where(TenantSubscription.tenant_id.in_(tenant_ids)))
        s.execute(delete(User).where(User.tenant_id.in_(tenant_ids)))
        s.execute(delete(Tenant).where(Tenant.id.in_(tenant_ids)))


def _create_approved_studio(client: TestClient, name: str, owner: str, email: str) -> dict:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "studioName": name,
            "ownerName": owner,
            "email": email,
            "password": "StrongPassword!123",
        },
    )
    assert reg.status_code == 202, reg.text
    req_id = reg.json()["data"]["requestId"]
    with control_plane_session(reason="pytest_approve_p5_p8", auto_commit=True) as s:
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
def two_studios():
    app = create_app()
    tenant_ids: list[str] = []
    with TestClient(app) as client:
        tag_a = new_uuid()[:8]
        tag_b = new_uuid()[:8]
        da = _create_approved_studio(
            client, f"Alpha Studio {tag_a}", f"Alpha {tag_a}", f"alpha-{tag_a}@phototest.example"
        )
        db = _create_approved_studio(
            client, f"Beta Studio {tag_b}", f"Beta {tag_b}", f"beta-{tag_b}@phototest.example"
        )
        tenant_ids.extend([da["tenant"]["id"], db["tenant"]["id"]])
        try:
            yield {
                "client": client,
                "tid_a": da["tenant"]["id"],
                "tid_b": db["tenant"]["id"],
                "hdr_a": {"Authorization": f"Bearer {da['accessToken']}"},
                "hdr_b": {"Authorization": f"Bearer {db['accessToken']}"},
            }
        finally:
            _cleanup_tenants(tenant_ids)


def _get_counter(tid: str, metric: str, period: str) -> int:
    with control_plane_session(reason="pytest_read_counter", auto_commit=False) as s:
        row = s.execute(
            select(UsageCounter).where(
                UsageCounter.tenant_id == tid,
                UsageCounter.metric_key == metric,
                UsageCounter.period_key == period,
            )
        ).scalar_one_or_none()
        return int(row.current_value) if row else 0


def _set_counter(tid: str, metric: str, period: str, value: int) -> None:
    with control_plane_session(reason="pytest_set_counter", auto_commit=True) as s:
        row = s.execute(
            select(UsageCounter).where(
                UsageCounter.tenant_id == tid,
                UsageCounter.metric_key == metric,
                UsageCounter.period_key == period,
            )
        ).scalar_one_or_none()
        if row is None:
            s.add(
                UsageCounter(
                    id=new_uuid(),
                    tenant_id=tid,
                    metric_key=metric,
                    period_key=period,
                    current_value=value,
                )
            )
        else:
            row.current_value = value


def test_customers_services_bookings_orders_full_flow_and_isolation(two_studios) -> None:
    client = two_studios["client"]
    tid_a = two_studios["tid_a"]
    hdr_a = two_studios["hdr_a"]
    hdr_b = two_studios["hdr_b"]

    # 1. Customers CRUD + duplicate warning + counters + optimistic locking.
    c1 = client.post(
        "/api/v1/customers",
        headers=hdr_a,
        json={"fullName": "Aarav Mehta", "phoneE164": "+919820001111", "email": "aarav@example.in"},
    )
    assert c1.status_code == 201, c1.text
    cust_a = c1.json()["data"]
    assert cust_a["duplicateWarning"]["exists"] is False
    assert _get_counter(tid_a, "customers_total", "total") == 1

    # Duplicate phone triggers non-blocking soft warning.
    c2 = client.post(
        "/api/v1/customers",
        headers=hdr_a,
        json={"fullName": "Aarav Duplicate", "phoneE164": "+919820001111"},
    )
    assert c2.status_code == 201
    assert c2.json()["data"]["duplicateWarning"]["exists"] is True
    assert _get_counter(tid_a, "customers_total", "total") == 2

    # Archive decrements customers_total once (double archive is idempotent!).
    assert client.delete(f"/api/v1/customers/{c2.json()['data']['id']}", headers=hdr_a).status_code == 200
    assert client.delete(f"/api/v1/customers/{c2.json()['data']['id']}", headers=hdr_a).status_code == 200
    assert _get_counter(tid_a, "customers_total", "total") == 1

    # Optimistic locking on customer update.
    upd_c = client.patch(
        f"/api/v1/customers/{cust_a['id']}",
        headers=hdr_a,
        json={"expectedVersion": cust_a["version"], "city": "Mumbai"},
    )
    assert upd_c.status_code == 200
    stale_c = client.patch(
        f"/api/v1/customers/{cust_a['id']}",
        headers=hdr_a,
        json={"expectedVersion": cust_a["version"], "city": "Nashik"},
    )
    assert stale_c.status_code == 409
    assert stale_c.json()["error"]["code"] == "STALE_VERSION"

    # Search works.
    search_c = client.get("/api/v1/customers?q=Aarav", headers=hdr_a)
    assert search_c.status_code == 200
    assert len(search_c.json()["data"]["items"]) == 1

    # 2. Services CRUD + category + toggle active + counters + optimistic locking.
    s1 = client.post(
        "/api/v1/services",
        headers=hdr_a,
        json={
            "itemType": "package",
            "name": "Wedding Full Day",
            "category": "Wedding",
            "defaultPriceMinor": 5000000,  # ₹50,000.00
            "hsnSacCode": "998386",
            "taxRateBps": 1800,
        },
    )
    assert s1.status_code == 201, s1.text
    svc_wedding = s1.json()["data"]
    assert _get_counter(tid_a, "catalog_total", "total") == 1

    s2 = client.post(
        "/api/v1/services",
        headers=hdr_a,
        json={
            "itemType": "product",
            "name": "Photo Frame 12x18",
            "category": "Frames",
            "defaultPriceMinor": 120000,
            "taxRateBps": 1200,
        },
    )
    assert s2.status_code == 201
    svc_frame = s2.json()["data"]
    assert _get_counter(tid_a, "catalog_total", "total") == 2

    # Toggle inactive + stale version check.
    tog = client.post(
        f"/api/v1/services/{svc_frame['id']}/toggle-active",
        headers=hdr_a,
        json={"expectedVersion": svc_frame["version"], "isActive": False},
    )
    assert tog.status_code == 200 and tog.json()["data"]["isActive"] is False
    assert (
        client.post(
            f"/api/v1/services/{svc_frame['id']}/toggle-active",
            headers=hdr_a,
            json={"expectedVersion": svc_frame["version"], "isActive": True},
        ).json()["error"]["code"]
        == "STALE_VERSION"
    )
    # Re-enable frame so orders can reference it.
    assert (
        client.post(
            f"/api/v1/services/{svc_frame['id']}/toggle-active",
            headers=hdr_a,
            json={"expectedVersion": tog.json()["data"]["version"], "isActive": True},
        ).status_code
        == 200
    )

    # Archive + restore keeps catalog_total exact.
    assert client.delete(f"/api/v1/services/{svc_frame['id']}", headers=hdr_a).status_code == 200
    assert _get_counter(tid_a, "catalog_total", "total") == 1
    assert client.post(f"/api/v1/services/{svc_frame['id']}/restore", headers=hdr_a).status_code == 200
    assert _get_counter(tid_a, "catalog_total", "total") == 2

    # 3. Bookings create + idempotency + soft overlap warning + reschedule + status flow.
    start_1 = (utcnow() + timedelta(days=10)).isoformat() + "Z"
    end_1 = (utcnow() + timedelta(days=10, hours=5)).isoformat() + "Z"
    b1_payload = {
        "customerId": cust_a["id"],
        "title": "Aarav Wedding Shoot",
        "eventStartAt": start_1,
        "eventEndAt": end_1,
        "venue": "Grand Lawn, Pune",
        "items": [{"serviceId": svc_wedding["id"], "quantity": "1"}],
    }
    b1 = client.post(
        "/api/v1/bookings",
        headers={**hdr_a, "Idempotency-Key": "bkg-key-1"},
        json=b1_payload,
    )
    assert b1.status_code == 201, b1.text
    bkg = b1.json()["data"]
    assert bkg["status"] == "pending"
    assert bkg["estimatedTotalMinor"] == 5900000  # ₹50,000 + 18% GST = ₹59,000
    assert bkg["remainingAmountMinor"] == 5900000
    assert bkg["conflictWarning"]["hasConflict"] is False
    assert _get_counter(tid_a, "bookings_monthly", current_period_key("bookings_monthly")) == 1

    # Idempotent replay returns same booking & does NOT consume another quota unit!
    b1_rep = client.post(
        "/api/v1/bookings",
        headers={**hdr_a, "Idempotency-Key": "bkg-key-1"},
        json=b1_payload,
    )
    assert b1_rep.status_code == 201
    assert b1_rep.json()["data"]["id"] == bkg["id"]
    assert b1_rep.json()["meta"]["idempotencyReplay"] is True
    assert _get_counter(tid_a, "bookings_monthly", current_period_key("bookings_monthly")) == 1

    # Overlapping booking succeeds with NON-BLOCKING conflict warning.
    b2 = client.post(
        "/api/v1/bookings",
        headers=hdr_a,
        json={
            "customerId": cust_a["id"],
            "title": "Overlap Pre-Wedding",
            "eventStartAt": (utcnow() + timedelta(days=10, hours=2)).isoformat() + "Z",
            "eventEndAt": (utcnow() + timedelta(days=10, hours=6)).isoformat() + "Z",
            "status": "confirmed",
        },
    )
    assert b2.status_code == 201
    assert b2.json()["data"]["conflictWarning"]["hasConflict"] is True
    assert b2.json()["data"]["conflictWarning"]["conflicts"][0]["id"] == bkg["id"]

    # Calendar range filter returns bookings cleanly.
    cal = client.get(
        f"/api/v1/bookings?dateFrom={(utcnow() + timedelta(days=9)).isoformat()}Z"
        f"&dateTo={(utcnow() + timedelta(days=11)).isoformat()}Z",
        headers=hdr_a,
    )
    assert cal.status_code == 200 and len(cal.json()["data"]["items"]) == 2

    # Reschedule preserves history + transitions to rescheduled; cancel works.
    rs = client.post(
        f"/api/v1/bookings/{bkg['id']}/reschedule",
        headers=hdr_a,
        json={
            "expectedVersion": bkg["version"],
            "eventStartAt": (utcnow() + timedelta(days=15)).isoformat() + "Z",
            "eventEndAt": (utcnow() + timedelta(days=15, hours=5)).isoformat() + "Z",
            "reason": "Venue shifted",
        },
    )
    assert rs.status_code == 200
    assert rs.json()["data"]["status"] == "rescheduled"
    assert len(rs.json()["data"]["rescheduleHistory"]) == 1

    # Booking status -> confirmed -> completed; completed is terminal.
    b_conf = client.post(
        f"/api/v1/bookings/{bkg['id']}/status",
        headers=hdr_a,
        json={"expectedVersion": rs.json()["data"]["version"], "status": "confirmed"},
    )
    assert b_conf.status_code == 200
    b_comp = client.post(
        f"/api/v1/bookings/{bkg['id']}/status",
        headers=hdr_a,
        json={"expectedVersion": b_conf.json()["data"]["version"], "status": "completed"},
    )
    assert b_comp.status_code == 200
    assert (
        client.post(
            f"/api/v1/bookings/{bkg['id']}/cancel",
            headers=hdr_a,
            json={"expectedVersion": b_comp.json()["data"]["version"], "reason": "Too late"},
        ).status_code
        == 422
    )

    # 4. Orders: Booking-linked order inherits customer & items; standalone walk-in order too.
    o_linked = client.post(
        "/api/v1/orders",
        headers={**hdr_a, "Idempotency-Key": "ord-key-1"},
        json={"bookingId": bkg["id"], "notes": "Album + shoot deliverables"},
    )
    assert o_linked.status_code == 201, o_linked.text
    ord_1 = o_linked.json()["data"]
    assert ord_1["customerId"] == cust_a["id"]
    assert ord_1["bookingId"] == bkg["id"]
    assert ord_1["status"] == "new"
    assert len(ord_1["items"]) == 1
    assert _get_counter(tid_a, "orders_monthly", current_period_key("orders_monthly")) == 1

    # Standalone walk-in order: 20 Passport Photos + 1 Frame.
    o_walk = client.post(
        "/api/v1/orders",
        headers=hdr_a,
        json={
            "customerId": cust_a["id"],
            "items": [
                {"itemName": "Passport Photo Set", "quantity": "20", "unitPriceMinor": 1000},
                {"serviceId": svc_frame["id"], "quantity": "1"},
            ],
        },
    )
    assert o_walk.status_code == 201
    ord_2 = o_walk.json()["data"]

    # Order status flow: new -> in_progress -> ready -> delivered; check statusCounts.
    o_ip = client.post(
        f"/api/v1/orders/{ord_2['id']}/status",
        headers=hdr_a,
        json={"expectedVersion": ord_2["version"], "status": "in_progress"},
    )
    o_rdy = client.post(
        f"/api/v1/orders/{ord_2['id']}/status",
        headers=hdr_a,
        json={"expectedVersion": o_ip.json()["data"]["version"], "status": "ready"},
    )
    o_del = client.post(
        f"/api/v1/orders/{ord_2['id']}/status",
        headers=hdr_a,
        json={"expectedVersion": o_rdy.json()["data"]["version"], "status": "delivered"},
    )
    assert o_del.status_code == 200 and o_del.json()["data"]["deliveredAt"] is not None

    o_list = client.get("/api/v1/orders", headers=hdr_a).json()["data"]
    assert o_list["statusCounts"]["new"] == 1
    assert o_list["statusCounts"]["delivered"] == 1

    # Customer summary ledger returns linked bookings, orders, invoices & payments totals.
    summary = client.get(f"/api/v1/customers/{cust_a['id']}/summary", headers=hdr_a)
    assert summary.status_code == 200
    sdata = summary.json()["data"]
    assert sdata["bookings"]["count"] == 2
    assert sdata["orders"]["count"] == 2
    assert "invoices" in sdata and "payments" in sdata

    # 5. Cross-Tenant Isolation: Tenant B CANNOT access or link Tenant A's rows!
    assert client.get(f"/api/v1/customers/{cust_a['id']}", headers=hdr_b).status_code == 404
    assert client.get(f"/api/v1/services/{svc_wedding['id']}", headers=hdr_b).status_code == 404
    assert client.get(f"/api/v1/bookings/{bkg['id']}", headers=hdr_b).status_code == 404
    assert client.get(f"/api/v1/orders/{ord_1['id']}", headers=hdr_b).status_code == 404
    assert (
        client.post(
            "/api/v1/bookings",
            headers=hdr_b,
            json={
                "customerId": cust_a["id"],
                "title": "Cross-Tenant Hack",
                "eventStartAt": start_1,
                "eventEndAt": end_1,
            },
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/orders",
            headers=hdr_b,
            json={"bookingId": bkg["id"]},
        ).status_code
        == 404
    )


def test_quota_exceeded_and_grace_period_read_only(two_studios) -> None:
    client = two_studios["client"]
    tid = two_studios["tid_a"]
    hdr = two_studios["hdr_a"]

    # Create one customer first for booking/order quota tests.
    cust_id = client.post(
        "/api/v1/customers", headers=hdr, json={"fullName": "Quota Client"}
    ).json()["data"]["id"]

    # Set Basic caps directly at limit -> next create MUST return 403 QUOTA_EXCEEDED!
    _set_counter(tid, "customers_total", "total", 300)
    r_cust = client.post("/api/v1/customers", headers=hdr, json={"fullName": "Over Cap"})
    assert r_cust.status_code == 403 and r_cust.json()["error"]["code"] == "QUOTA_EXCEEDED"

    _set_counter(tid, "catalog_total", "total", 50)
    r_svc = client.post(
        "/api/v1/services",
        headers=hdr,
        json={"itemType": "service", "name": "Over Cap Svc", "defaultPriceMinor": 1000},
    )
    assert r_svc.status_code == 403 and r_svc.json()["error"]["code"] == "QUOTA_EXCEEDED"

    _set_counter(tid, "bookings_monthly", current_period_key("bookings_monthly"), 50)
    r_bkg = client.post(
        "/api/v1/bookings",
        headers=hdr,
        json={
            "customerId": cust_id,
            "title": "Over Cap Shoot",
            "eventStartAt": (utcnow() + timedelta(days=5)).isoformat() + "Z",
            "eventEndAt": (utcnow() + timedelta(days=5, hours=2)).isoformat() + "Z",
        },
    )
    assert r_bkg.status_code == 403 and r_bkg.json()["error"]["code"] == "QUOTA_EXCEEDED"

    _set_counter(tid, "orders_monthly", current_period_key("orders_monthly"), 75)
    r_ord = client.post("/api/v1/orders", headers=hdr, json={"customerId": cust_id})
    assert r_ord.status_code == 403 and r_ord.json()["error"]["code"] == "QUOTA_EXCEEDED"

    # Put tenant into `grace_period`: GET works, POST/PATCH/DELETE return 403 SUBSCRIPTION_READ_ONLY!
    with control_plane_session(reason="pytest_grace_p5_p8", auto_commit=True) as s:
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == tid)
        ).scalar_one()
        sub.status = "grace_period"
        sub.grace_ends_at = utcnow() + timedelta(days=5)
    invalidate_entitlement_cache(tid)

    for read_path in ("/api/v1/customers", "/api/v1/services", "/api/v1/bookings", "/api/v1/orders"):
        assert client.get(read_path, headers=hdr).status_code == 200

    for write_call in (
        lambda: client.post("/api/v1/customers", headers=hdr, json={"fullName": "Blocked"}),
        lambda: client.post(
            "/api/v1/services",
            headers=hdr,
            json={"itemType": "service", "name": "Blocked", "defaultPriceMinor": 100},
        ),
        lambda: client.post(
            "/api/v1/bookings",
            headers=hdr,
            json={
                "customerId": cust_id,
                "title": "Blocked",
                "eventStartAt": (utcnow() + timedelta(days=3)).isoformat() + "Z",
                "eventEndAt": (utcnow() + timedelta(days=3, hours=1)).isoformat() + "Z",
            },
        ),
        lambda: client.post("/api/v1/orders", headers=hdr, json={"customerId": cust_id}),
    ):
        resp = write_call()
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "SUBSCRIPTION_READ_ONLY"
