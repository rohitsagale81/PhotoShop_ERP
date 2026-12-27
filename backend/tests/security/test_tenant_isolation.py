"""Security tests verifying MySQL 8.0+ 6-layer multi-tenant isolation & DB constraints.

Runs against the real MySQL database configured in `backend/.env` (InnoDB composite FKs,
CHECK constraints, generated unique columns, and SQLAlchemy do_orm_execute/before_flush guards).
All synthetic tenant records created by tests are deleted in teardown.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, inspect, insert, select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app.db.base import new_uuid, utcnow
from app.db.models import (
    Booking,
    Customer,
    Invoice,
    Order,
    Payment,
    PlanEntitlement,
    RefreshTokenFamily,
    Service,
    SubscriptionPlan,
    Tenant,
    User,
)
from app.db.session import (
    CrossTenantViolationError,
    TenantContextMissingError,
    control_plane_session,
    get_engine,
    get_session_factory,
    tenant_session,
)

EXPECTED_CONTROL_PLANE_TABLES = {
    "tenants",
    "users",
    "super_admins",
    "subscription_plans",
    "plan_entitlements",
    "tenant_subscriptions",
    "subscription_invoices",
    "subscription_payments",
    "audit_logs",
    "refresh_token_families",
    "idempotency_keys",
    "studio_signup_requests",
    "support_tickets",
    "support_ticket_messages",
    "chatbot_knowledge_docs",
    "chatbot_chunks",
    "chatbot_sessions",
    "chatbot_messages",
    "chatbot_learning_queue",
    "login_lockouts",
    "security_alerts",
}

EXPECTED_TENANT_PLANE_TABLES = {
    "tenant_settings",
    "document_sequences",
    "usage_counters",
    "customers",
    "services",
    "bookings",
    "booking_items",
    "orders",
    "order_items",
    "invoices",
    "invoice_items",
    "payments",
    "expenses",
}

FORBIDDEN_PHASE2_TOKENS = (
    "project",
    "quotation",
    "employee",
    "inventory",
    "branch",
    "lead",
    "marketing",
    "shopify",
)


def _cleanup_tenants(tenant_ids: list[str]) -> None:
    if not tenant_ids:
        return
    with control_plane_session(reason="pytest_cleanup_isolation", auto_commit=True) as session:
        session.execute(delete(Payment).where(Payment.tenant_id.in_(tenant_ids)))
        session.execute(delete(Invoice).where(Invoice.tenant_id.in_(tenant_ids)))
        session.execute(delete(Order).where(Order.tenant_id.in_(tenant_ids)))
        session.execute(delete(Booking).where(Booking.tenant_id.in_(tenant_ids)))
        session.execute(delete(Service).where(Service.tenant_id.in_(tenant_ids)))
        session.execute(delete(Customer).where(Customer.tenant_id.in_(tenant_ids)))
        session.execute(
            delete(RefreshTokenFamily).where(RefreshTokenFamily.tenant_id.in_(tenant_ids))
        )
        session.execute(delete(User).where(User.tenant_id.in_(tenant_ids)))
        session.execute(delete(Tenant).where(Tenant.id.in_(tenant_ids)))


@pytest.fixture()
def two_tenants() -> tuple[str, str]:
    tid_a = new_uuid()
    tid_b = new_uuid()
    tag = tid_a[:8]
    with control_plane_session(reason="pytest_seed_two_tenants", auto_commit=True) as session:
        session.add_all(
            [
                Tenant(id=tid_a, name="Studio Alpha", slug=f"iso-alpha-{tag}", status="active"),
                Tenant(id=tid_b, name="Studio Beta", slug=f"iso-beta-{tag}", status="active"),
            ]
        )
    try:
        yield tid_a, tid_b
    finally:
        _cleanup_tenants([tid_a, tid_b])


def test_schema_has_exact_27_mvp_tables_and_plan_seeds() -> None:
    inspector = inspect(get_engine())
    tables = set(inspector.get_table_names()) - {"alembic_version"}
    assert tables == (EXPECTED_CONTROL_PLANE_TABLES | EXPECTED_TENANT_PLANE_TABLES)
    for name in tables:
        for forbidden in FORBIDDEN_PHASE2_TOKENS:
            assert forbidden not in name, f"Unexpected Phase 2+ table: {name}"

    with control_plane_session(reason="pytest_verify_plan_seeds", auto_commit=False) as session:
        plan_count = session.execute(select(func.count()).select_from(SubscriptionPlan)).scalar_one()
        ent_count = session.execute(select(func.count()).select_from(PlanEntitlement)).scalar_one()
        assert plan_count == 6
        assert ent_count == 138


def test_invalid_or_missing_tenant_id_fails_closed(two_tenants: tuple[str, str]) -> None:
    tid_a, _ = two_tenants

    # Invalid UUID strings rejected upfront.
    with pytest.raises(ValueError):
        with tenant_session(""):
            pass
    with pytest.raises(ValueError):
        with tenant_session("not-a-valid-uuid"):
            pass

    # Bare SessionLocal() without tenant_session or control_plane_session MUST fail closed.
    bare = get_session_factory()()
    try:
        with pytest.raises(TenantContextMissingError):
            bare.execute(select(Customer)).scalars().all()

        with pytest.raises(TenantContextMissingError):
            bare.execute(update(Customer).values(full_name="Oops"))

        with pytest.raises(TenantContextMissingError):
            bare.execute(delete(Customer))

        bare.add(Customer(id=new_uuid(), tenant_id=tid_a, full_name="No Context"))
        with pytest.raises(TenantContextMissingError):
            bare.flush()
    finally:
        bare.rollback()
        bare.close()


def test_raw_text_and_core_insert_blocked_inside_tenant_session(
    two_tenants: tuple[str, str],
) -> None:
    tid_a, _ = two_tenants
    with tenant_session(tid_a, auto_commit=False) as session:
        with pytest.raises(TenantContextMissingError):
            session.execute(text("SELECT * FROM customers"))
        with pytest.raises(CrossTenantViolationError):
            session.execute(
                insert(Customer).values(
                    id=new_uuid(),
                    tenant_id=tid_a,
                    full_name="Core Insert Blocked",
                )
            )


def test_cross_tenant_read_update_delete_and_mutation_guards(
    two_tenants: tuple[str, str],
) -> None:
    tid_a, tid_b = two_tenants
    cust_a_id = new_uuid()
    cust_b_id = new_uuid()

    with tenant_session(tid_a) as session:
        # Auto-stamps tenant_id when omitted.
        cust_a = Customer(id=cust_a_id, full_name="Alpha Client")
        session.add(cust_a)
        session.flush()
        assert cust_a.tenant_id == tid_a

    with tenant_session(tid_b) as session:
        session.add(Customer(id=cust_b_id, full_name="Beta Client"))

    # Tenant A attempting to insert a row claiming Tenant B's tenant_id MUST fail.
    with pytest.raises(CrossTenantViolationError):
        with tenant_session(tid_a) as session:
            session.add(Customer(id=new_uuid(), tenant_id=tid_b, full_name="Spoofed Row"))

    # Tenant A SELECT / get / bulk UPDATE / bulk DELETE cannot touch Tenant B.
    with tenant_session(tid_a) as session:
        visible_ids = {c.id for c in session.execute(select(Customer)).scalars().all()}
        assert cust_a_id in visible_ids
        assert cust_b_id not in visible_ids
        assert session.execute(select(Customer).where(Customer.id == cust_b_id)).first() is None

        upd_res = session.execute(
            update(Customer).where(Customer.id == cust_b_id).values(full_name="Hacked")
        )
        assert upd_res.rowcount == 0

        del_res = session.execute(delete(Customer).where(Customer.id == cust_b_id))
        assert del_res.rowcount == 0

        # Mutating tenant_id on an existing ORM object MUST fail.
        cust_a_obj = session.execute(
            select(Customer).where(Customer.id == cust_a_id)
        ).scalar_one()
        cust_a_obj.tenant_id = tid_b
        with pytest.raises(CrossTenantViolationError):
            session.flush()
        session.rollback()

    # Confirm Tenant B's row remained completely untouched.
    with tenant_session(tid_b, auto_commit=False) as session:
        cust_b_obj = session.execute(
            select(Customer).where(Customer.id == cust_b_id)
        ).scalar_one()
        assert cust_b_obj.full_name == "Beta Client"


def test_db_composite_fk_blocks_cross_tenant_link_even_in_raw_control_plane(
    two_tenants: tuple[str, str],
) -> None:
    tid_a, tid_b = two_tenants
    cust_b_id = new_uuid()
    with tenant_session(tid_b) as session:
        session.add(Customer(id=cust_b_id, full_name="Beta Only Customer"))

    # Even bypassing ORM tenant guards, MySQL InnoDB composite FK rejects cross-tenant linking!
    with pytest.raises(IntegrityError):
        with control_plane_session(reason="pytest_verify_composite_fk", auto_commit=True) as s:
            s.add(
                Booking(
                    id=new_uuid(),
                    tenant_id=tid_a,
                    booking_number="BKG/2026-27/0001",
                    customer_id=cust_b_id,  # Belongs to Tenant B!
                    title="Illegal Cross-Tenant Shoot",
                    event_start_at=utcnow() + timedelta(days=1),
                    event_end_at=utcnow() + timedelta(days=1, hours=3),
                    status="inquiry",
                )
            )


def test_db_single_active_owner_and_check_constraints(two_tenants: tuple[str, str]) -> None:
    tid_a, _ = two_tenants
    tag = tid_a[:8]
    first_owner_id = new_uuid()

    with control_plane_session(reason="pytest_seed_owner_1", auto_commit=True) as s:
        s.add(
            User(
                id=first_owner_id,
                tenant_id=tid_a,
                full_name="Owner One",
                email=f"owner1-{tag}@example.test",
                password_hash="argon2id-test-placeholder",
                role="STUDIO_OWNER",
                status="active",
            )
        )

    # Second active STUDIO_OWNER on same tenant MUST be rejected by generated UNIQUE index.
    with pytest.raises(IntegrityError):
        with control_plane_session(reason="pytest_verify_single_owner", auto_commit=True) as s:
            s.add(
                User(
                    id=new_uuid(),
                    tenant_id=tid_a,
                    full_name="Owner Two",
                    email=f"owner2-{tag}@example.test",
                    password_hash="argon2id-test-placeholder",
                    role="STUDIO_OWNER",
                    status="active",
                )
            )

    # Archiving the first owner frees the generated unique slot cleanly.
    with control_plane_session(reason="pytest_archive_owner_1", auto_commit=True) as s:
        u1 = s.get(User, first_owner_id)
        assert u1 is not None
        u1.status = "archived"
        u1.archived_at = utcnow()

    with control_plane_session(reason="pytest_replacement_owner", auto_commit=True) as s:
        s.add(
            User(
                id=new_uuid(),
                tenant_id=tid_a,
                full_name="Owner Replacement",
                email=f"owner3-{tag}@example.test",
                password_hash="argon2id-test-placeholder",
                role="STUDIO_OWNER",
                status="active",
            )
        )

    # Negative service price blocked by InnoDB CHECK constraint (MySQL errno 3819).
    with pytest.raises((IntegrityError, OperationalError)) as exc_price:
        with tenant_session(tid_a) as s:
            s.add(
                Service(
                    id=new_uuid(),
                    item_type="service",
                    name="Invalid Negative Price",
                    default_price_minor=-100,
                )
            )
    assert "3819" in str(exc_price.value) or "Check constraint" in str(exc_price.value)

    # Booking event_end_at <= event_start_at blocked by InnoDB CHECK constraint (errno 3819).
    cust_id = new_uuid()
    with tenant_session(tid_a) as s:
        s.add(Customer(id=cust_id, full_name="Window Check Client"))
    bad_time = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=2)
    with pytest.raises((IntegrityError, OperationalError)) as exc_win:
        with tenant_session(tid_a) as s:
            s.add(
                Booking(
                    id=new_uuid(),
                    booking_number="BKG/2026-27/BAD",
                    customer_id=cust_id,
                    title="Invalid Window",
                    event_start_at=bad_time,
                    event_end_at=bad_time,
                    status="inquiry",
                )
            )
    assert "3819" in str(exc_win.value) or "Check constraint" in str(exc_win.value)
