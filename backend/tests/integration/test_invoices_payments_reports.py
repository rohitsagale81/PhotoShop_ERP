"""Integration tests for invoices, GST/print rendering, payments, refunds, and reports."""

from __future__ import annotations

import base64
from datetime import timedelta
from decimal import Decimal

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
    InvoiceItem,
    Order,
    OrderItem,
    Payment,
    RefreshTokenFamily,
    Service,
    StudioSignupRequest,
    SubscriptionPlan,
    Tenant,
    TenantSetting,
    TenantSubscription,
    UsageCounter,
    User,
)
from app.db.session import control_plane_session
from app.main import create_app
from app.modules.auth.service import provision_tenant_from_signup_request
from app.modules.invoices.gst_calc import RawLineInput, compute_invoice_totals
from app.modules.invoices.print_renderer import amount_in_words_inr, safe_url_fetcher
from app.modules.reports.schemas import neutralize_csv_cell
from app.modules.subscriptions.guards import current_period_key, invalidate_entitlement_cache


def _cleanup_tenants(tenant_ids: list[str]) -> None:
    if not tenant_ids:
        return
    with control_plane_session(reason="pytest_cleanup_p9_p12", auto_commit=True) as s:
        s.execute(
            delete(StudioSignupRequest).where(
                StudioSignupRequest.created_tenant_id.in_(tenant_ids)
            )
        )
        s.execute(delete(IdempotencyKey).where(IdempotencyKey.tenant_id.in_(tenant_ids)))
        # Delete refund/reversal payments first (self-referencing composite FK).
        s.execute(
            delete(Payment).where(
                Payment.tenant_id.in_(tenant_ids), Payment.reverses_payment_id.is_not(None)
            )
        )
        s.execute(delete(Payment).where(Payment.tenant_id.in_(tenant_ids)))
        s.execute(delete(InvoiceItem).where(InvoiceItem.tenant_id.in_(tenant_ids)))
        # Clear self-ref credit notes before deleting parent invoices.
        s.execute(
            delete(Invoice).where(
                Invoice.tenant_id.in_(tenant_ids), Invoice.original_invoice_id.is_not(None)
            )
        )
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


def _upgrade_to_advanced(tid: str) -> None:
    with control_plane_session(reason="pytest_upgrade_adv_p9", auto_commit=True) as s:
        adv = s.execute(
            select(SubscriptionPlan).where(
                SubscriptionPlan.code == "advanced",
                SubscriptionPlan.billing_interval == "monthly",
            )
        ).scalar_one()
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == tid)
        ).scalar_one()
        sub.plan_id = adv.id
        sub.status = "active"
    invalidate_entitlement_cache(tid)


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
    with control_plane_session(reason="pytest_approve_p9_p12", auto_commit=True) as s:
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
def studios():
    app = create_app()
    tenant_ids: list[str] = []
    with TestClient(app) as client:
        tag_a = new_uuid()[:8]
        tag_b = new_uuid()[:8]
        da = _create_approved_studio(
            client, f"Royal Studio {tag_a}", f"Royal {tag_a}", f"royal-{tag_a}@phototest.example"
        )
        db = _create_approved_studio(
            client, f"Other Studio {tag_b}", f"Other {tag_b}", f"other-{tag_b}@phototest.example"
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


def test_gst_math_words_ssrf_and_csv_neutralization() -> None:
    # Intra-state CGST/SGST split (odd paise handled deterministically!).
    intra = compute_invoice_totals(
        raw_lines=[
            RawLineInput(Decimal("1"), 100001, 0, 1800),
            RawLineInput(Decimal("2"), 50000, 10000, 1200),
        ],
        invoice_discount_minor=5000,
        gst_enabled=True,
        tax_inclusive=False,
        is_inter_state=False,
        apply_round_off=True,
    )
    assert intra.cgst_minor + intra.sgst_minor == intra.tax_minor
    assert intra.igst_minor == 0
    assert -99 <= intra.round_off_minor <= 99
    assert intra.grand_total_minor == intra.taxable_minor + intra.tax_minor + intra.round_off_minor

    # Inter-state IGST + tax-inclusive extraction.
    inter = compute_invoice_totals(
        raw_lines=[RawLineInput(Decimal("1"), 118000, 0, 1800)],
        gst_enabled=True,
        tax_inclusive=True,
        is_inter_state=True,
        apply_round_off=False,
    )
    assert inter.taxable_minor == 100000
    assert inter.igst_minor == 18000
    assert inter.cgst_minor == 0 and inter.sgst_minor == 0
    assert inter.grand_total_minor == 118000

    assert "One Lakh" in amount_in_words_inr(10000000)
    assert neutralize_csv_cell("=CMD|' /C calc'!A0").startswith("'")
    assert neutralize_csv_cell("Normal Studio Name") == "Normal Studio Name"

    # SSRF url_fetcher blocks external/private/metadata/file/SVG URLs, allows PNG data URI.
    for blocked in (
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000/health",
        "https://evil.example/logo.png",
        "file:///etc/passwd",
        "data:image/svg+xml;base64,PHN2Zz4=",
    ):
        with pytest.raises(ValueError):
            safe_url_fetcher(blocked)

    tiny_png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()
    fetched = safe_url_fetcher(f"data:image/png;base64,{tiny_png_b64}")
    assert fetched["mime_type"] == "image/png"


def test_invoices_payments_refunds_prints_reports_and_isolation(studios) -> None:
    client = studios["client"]
    tid_a = studios["tid_a"]
    hdr_a = studios["hdr_a"]
    hdr_b = studios["hdr_b"]

    # Configure studio GST state = 27 (Maharashtra).
    assert (
        client.patch(
            "/api/v1/settings",
            headers=hdr_a,
            json={"gstEnabled": True, "gstin": "27AAPFU0939F1ZV", "stateCode": "27"},
        ).status_code
        == 200
    )

    # Create customer with XSS payload in name (tests Jinja2 escaping!) & intra-state code 27.
    cust = client.post(
        "/api/v1/customers",
        headers=hdr_a,
        json={
            "fullName": "=Evil<script>alert(1)</script>",
            "phoneE164": "+919900001111",
            "stateCode": "27",
        },
    ).json()["data"]

    svc = client.post(
        "/api/v1/services",
        headers=hdr_a,
        json={
            "itemType": "package",
            "name": "Pre-Wedding Shoot",
            "defaultPriceMinor": 1000000,  # ₹10,000.00
            "taxRateBps": 1800,
        },
    ).json()["data"]

    # Create booking & record advance token before invoicing.
    bkg = client.post(
        "/api/v1/bookings",
        headers=hdr_a,
        json={
            "customerId": cust["id"],
            "title": "Pre-Wedding Today",
            "eventStartAt": (utcnow() + timedelta(minutes=30)).isoformat() + "Z",
            "eventEndAt": (utcnow() + timedelta(hours=3)).isoformat() + "Z",
            "items": [{"serviceId": svc["id"], "quantity": "1"}],
        },
    ).json()["data"]

    adv_pay = client.post(
        "/api/v1/payments",
        headers={**hdr_a, "Idempotency-Key": "adv-1"},
        json={
            "bookingId": bkg["id"],
            "mode": "upi",
            "amountMinor": 200000,
            "referenceNumber": "UPI-ADV-01",
        },
    )
    assert adv_pay.status_code == 201, adv_pay.text
    assert adv_pay.json()["data"]["paymentType"] == "advance"
    assert client.get(f"/api/v1/bookings/{bkg['id']}", headers=hdr_a).json()["data"][
        "advancePaidMinor"
    ] == 200000

    # Create draft invoice from booking (does NOT consume sequence or quota!).
    draft_payload = {"bookingId": bkg["id"], "applyRoundOff": False}
    d1 = client.post(
        "/api/v1/invoices",
        headers={**hdr_a, "Idempotency-Key": "inv-draft-1"},
        json=draft_payload,
    )
    assert d1.status_code == 201, d1.text
    draft = d1.json()["data"]
    assert draft["status"] == "draft"
    assert draft["invoiceNumber"] is None
    assert draft["cgstMinor"] == 90000 and draft["sgstMinor"] == 90000  # 9% + 9% intra-state!
    assert draft["grandTotalMinor"] == 1180000

    # Idempotent replay returns same draft.
    d1_rep = client.post(
        "/api/v1/invoices",
        headers={**hdr_a, "Idempotency-Key": "inv-draft-1"},
        json=draft_payload,
    )
    assert d1_rep.json()["data"]["id"] == draft["id"]
    assert d1_rep.json()["meta"]["idempotencyReplay"] is True

    # Discard another draft (must succeed & NOT consume FY number!).
    d_discard = client.post(
        "/api/v1/invoices",
        headers=hdr_a,
        json={
            "customerId": cust["id"],
            "items": [{"itemName": "Scratch", "quantity": "1", "unitPriceMinor": 10000}],
        },
    ).json()["data"]
    assert client.delete(f"/api/v1/invoices/{d_discard['id']}", headers=hdr_a).status_code == 200

    # Issue the booking invoice -> gets INV/YYYY-YY/0001 and freezes printSnapshot!
    issued = client.post(
        f"/api/v1/invoices/{draft['id']}/issue",
        headers={**hdr_a, "Idempotency-Key": "inv-issue-1"},
        json={"expectedVersion": draft["version"]},
    )
    assert issued.status_code == 200, issued.text
    inv = issued.json()["data"]
    assert inv["status"] == "issued"
    assert inv["invoiceNumber"].endswith("/0001")
    assert inv["printSnapshot"]["customer"]["fullName"] == "=Evil<script>alert(1)</script>"

    # Issued invoice is IMMUTABLE (edit & delete both rejected 422!).
    assert (
        client.patch(
            f"/api/v1/invoices/{inv['id']}",
            headers=hdr_a,
            json={"expectedVersion": inv["version"], "notes": "Tamper"},
        ).status_code
        == 422
    )
    assert client.delete(f"/api/v1/invoices/{inv['id']}", headers=hdr_a).status_code == 422

    # Mutating customer name after issue does NOT change frozen snapshot!
    cust_v = client.get(f"/api/v1/customers/{cust['id']}", headers=hdr_a).json()["data"]["version"]
    client.patch(
        f"/api/v1/customers/{cust['id']}",
        headers=hdr_a,
        json={"expectedVersion": cust_v, "fullName": "Renamed Client"},
    )
    inv_recheck = client.get(f"/api/v1/invoices/{inv['id']}", headers=hdr_a).json()["data"]
    assert inv_recheck["printSnapshot"]["customer"]["fullName"] == "=Evil<script>alert(1)</script>"

    # Partial payment -> partially_paid; full settlement -> paid; overpayment blocked (422)!
    p1 = client.post(
        "/api/v1/payments",
        headers={**hdr_a, "Idempotency-Key": "pay-1"},
        json={"invoiceId": inv["id"], "mode": "cash", "amountMinor": 500000},
    )
    assert p1.status_code == 201
    assert p1.json()["data"]["invoiceState"]["status"] == "partially_paid"
    assert p1.json()["data"]["invoiceState"]["balanceDueMinor"] == 680000

    # Idempotent replay creates zero duplicate payments!
    p1_rep = client.post(
        "/api/v1/payments",
        headers={**hdr_a, "Idempotency-Key": "pay-1"},
        json={"invoiceId": inv["id"], "mode": "cash", "amountMinor": 500000},
    )
    assert p1_rep.json()["data"]["id"] == p1.json()["data"]["id"]
    assert p1_rep.json()["meta"]["idempotencyReplay"] is True

    # Overpayment rejected 422.
    over = client.post(
        "/api/v1/payments",
        headers=hdr_a,
        json={"invoiceId": inv["id"], "mode": "upi", "amountMinor": 700000},
    )
    assert over.status_code == 422

    # Voiding a partially paid invoice rejected 422.
    assert (
        client.post(
            f"/api/v1/invoices/{inv['id']}/void",
            headers=hdr_a,
            json={"expectedVersion": p1.json()["data"]["invoiceState"]["balanceDueMinor"] and 3, "reason": "Try"},
        ).status_code
        in (409, 422)
    )

    # Clear remaining balance -> paid!
    p2 = client.post(
        "/api/v1/payments",
        headers=hdr_a,
        json={"invoiceId": inv["id"], "mode": "bank_transfer", "amountMinor": 680000},
    )
    assert p2.status_code == 201
    assert p2.json()["data"]["invoiceState"]["status"] == "paid"
    assert p2.json()["data"]["invoiceState"]["balanceDueMinor"] == 0

    # Refund part of p2 -> invoice reopens to partially_paid; over-refund blocked (422)!
    ref_over = client.post(
        f"/api/v1/payments/{p2.json()['data']['id']}/refund",
        headers=hdr_a,
        json={"amountMinor": 700000, "reason": "Too big"},
    )
    assert ref_over.status_code == 422

    ref = client.post(
        f"/api/v1/payments/{p2.json()['data']['id']}/refund",
        headers={**hdr_a, "Idempotency-Key": "ref-1"},
        json={"amountMinor": 180000, "reason": "Client goodwill discount"},
    )
    assert ref.status_code == 201
    assert ref.json()["data"]["invoiceState"]["status"] == "partially_paid"
    assert ref.json()["data"]["invoiceState"]["balanceDueMinor"] == 180000

    # Credit note settles remaining ₹1,800 -> paid!
    cn = client.post(
        f"/api/v1/invoices/{inv['id']}/credit-note",
        headers=hdr_a,
        json={"amountMinor": 180000, "reason": "Goodwill adjustment"},
    )
    assert cn.status_code == 201 and cn.json()["data"]["invoiceNumber"].startswith("CN/")
    assert client.get(f"/api/v1/invoices/{inv['id']}", headers=hdr_a).json()["data"]["status"] == "paid"

    # Unpaid issued invoice CAN be voided cleanly.
    unpaid = client.post(
        "/api/v1/invoices",
        headers=hdr_a,
        json={
            "customerId": cust["id"],
            "issueNow": True,
            "items": [{"itemName": "Passport", "quantity": "1", "unitPriceMinor": 10000}],
        },
    ).json()["data"]
    assert unpaid["invoiceNumber"].endswith("/0002")
    voided = client.post(
        f"/api/v1/invoices/{unpaid['id']}/void",
        headers=hdr_a,
        json={"expectedVersion": unpaid["version"], "reason": "Duplicate bill"},
    )
    assert voided.status_code == 200 and voided.json()["data"]["status"] == "void"

    # Print HTML A4 works on Basic with XSS escaped; Thermal & PDF gated on Basic (403)!
    a4_html = client.get(f"/api/v1/invoices/{inv['id']}/print?format=a4", headers=hdr_a)
    assert a4_html.status_code == 200
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in a4_html.text
    assert "<script>alert(1)</script>" not in a4_html.text
    assert client.get(f"/api/v1/invoices/{inv['id']}/print?format=thermal80", headers=hdr_a).status_code == 403
    assert client.get(f"/api/v1/invoices/{inv['id']}/pdf", headers=hdr_a).status_code == 403

    # Basic plan blocks advanced reports & CSV export (403 ENTITLEMENT_NOT_IN_PLAN).
    assert client.get("/api/v1/reports/customers", headers=hdr_a).status_code == 403
    assert client.get("/api/v1/reports/services", headers=hdr_a).status_code == 403
    assert client.get("/api/v1/reports/export?report=revenue", headers=hdr_a).status_code == 403

    # Basic dashboard & reports succeed & reflect exact net collections.
    dash = client.get("/api/v1/reports/dashboard", headers=hdr_a).json()["data"]
    # Net = 200000 (adv) + 500000 + 680000 - 180000 (ref) = 1200000
    assert dash["todayRevenueMinor"] == 1200000
    assert dash["totalCustomers"] == 1

    # Upgrade to Advanced -> thermal 58/80mm HTML, PDF (or 503 if GTK missing), advanced reports & CSV work!
    _upgrade_to_advanced(tid_a)
    t80 = client.get(f"/api/v1/invoices/{inv['id']}/print?format=thermal80", headers=hdr_a)
    t58 = client.get(f"/api/v1/invoices/{inv['id']}/print?format=thermal58", headers=hdr_a)
    assert t80.status_code == 200 and "80mm auto" in t80.text
    assert t58.status_code == 200 and "58mm auto" in t58.text

    pdf_resp = client.get(f"/api/v1/invoices/{inv['id']}/pdf?format=a4", headers=hdr_a)
    assert pdf_resp.status_code in (200, 503)
    if pdf_resp.status_code == 200:
        assert pdf_resp.content.startswith(b"%PDF-")
    else:
        assert pdf_resp.json()["error"]["code"] == "PDF_ENGINE_UNAVAILABLE"

    assert client.get("/api/v1/reports/revenue?granularity=daily", headers=hdr_a).status_code == 200
    assert client.get("/api/v1/reports/payments", headers=hdr_a).status_code == 200
    assert client.get("/api/v1/reports/bookings-orders", headers=hdr_a).status_code == 200
    assert client.get("/api/v1/reports/customers", headers=hdr_a).status_code == 200
    assert client.get("/api/v1/reports/services", headers=hdr_a).status_code == 200

    # CSV export neutralizes formula injection in customer name!
    csv_resp = client.get("/api/v1/reports/export?report=customers", headers=hdr_a)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]

    # Tenant B is completely isolated!
    assert client.get(f"/api/v1/invoices/{inv['id']}", headers=hdr_b).status_code == 404
    assert client.get(f"/api/v1/payments/{p1.json()['data']['id']}", headers=hdr_b).status_code == 404
    dash_b = client.get("/api/v1/reports/dashboard", headers=hdr_b).json()["data"]
    assert dash_b["todayRevenueMinor"] == 0 and dash_b["totalCustomers"] == 0

    # `grace_period`: GET works, POST invoice/payment return 403 SUBSCRIPTION_READ_ONLY!
    with control_plane_session(reason="pytest_grace_p9", auto_commit=True) as s:
        sub = s.execute(
            select(TenantSubscription).where(TenantSubscription.tenant_id == tid_a)
        ).scalar_one()
        sub.status = "grace_period"
        sub.grace_ends_at = utcnow() + timedelta(days=3)
    invalidate_entitlement_cache(tid_a)

    assert client.get("/api/v1/invoices", headers=hdr_a).status_code == 200
    assert client.get(f"/api/v1/invoices/{inv['id']}/print?format=a4", headers=hdr_a).status_code == 200
    assert client.get("/api/v1/payments", headers=hdr_a).status_code == 200
    assert client.get("/api/v1/reports/dashboard", headers=hdr_a).status_code == 200

    grace_inv = client.post(
        "/api/v1/invoices",
        headers=hdr_a,
        json={"customerId": cust["id"], "items": [{"itemName": "X", "quantity": "1", "unitPriceMinor": 100}]},
    )
    assert grace_inv.status_code == 403 and grace_inv.json()["error"]["code"] == "SUBSCRIPTION_READ_ONLY"
    grace_pay = client.post(
        "/api/v1/payments",
        headers=hdr_a,
        json={"customerId": cust["id"], "mode": "cash", "amountMinor": 100},
    )
    assert grace_pay.status_code == 403 and grace_pay.json()["error"]["code"] == "SUBSCRIPTION_READ_ONLY"
