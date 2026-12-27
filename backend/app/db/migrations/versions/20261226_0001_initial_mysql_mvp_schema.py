"""Initial MySQL 8.0+ InnoDB MVP schema (23 tables) and plan seeds.

Revision ID: 20261226_0001
Revises:
Create Date: 2026-12-26 00:00:00+00:00
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "20261226_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = mysql.CHAR(36, charset="ascii", collation="ascii_bin")
_HASH64 = mysql.CHAR(64, charset="ascii", collation="ascii_bin")
_ASCII36 = mysql.VARCHAR(36, charset="ascii", collation="ascii_bin")
_OPTS: dict[str, str] = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}

# Deterministic UUIDs for Basic, Advanced, Premium seed rows (v1).
_PLAN_SEEDS: list[dict[str, Any]] = [
    {
        "id": "00000000-0000-4000-8000-000000000101",
        "code": "basic",
        "name": "Basic (Starter)",
        "description": "Essential studio management for solo photographers.",
        "billing_interval": "monthly",
        "plan_version": 1,
        "price_minor": 49900,
        "tax_rate_bps": 1800,
        "currency": "INR",
        "is_public": True,
        "is_active": True,
        "sort_order": 1,
    },
    {
        "id": "00000000-0000-4000-8000-000000000102",
        "code": "basic",
        "name": "Basic (Starter)",
        "description": "Essential studio management (annual — 2 months free).",
        "billing_interval": "yearly",
        "plan_version": 1,
        "price_minor": 499000,
        "tax_rate_bps": 1800,
        "currency": "INR",
        "is_public": True,
        "is_active": True,
        "sort_order": 2,
    },
    {
        "id": "00000000-0000-4000-8000-000000000201",
        "code": "advanced",
        "name": "Advanced (Growth)",
        "description": "Thermal POS receipts, PDF downloads, branding, and CSV exports.",
        "billing_interval": "monthly",
        "plan_version": 1,
        "price_minor": 99900,
        "tax_rate_bps": 1800,
        "currency": "INR",
        "is_public": True,
        "is_active": True,
        "sort_order": 3,
    },
    {
        "id": "00000000-0000-4000-8000-000000000202",
        "code": "advanced",
        "name": "Advanced (Growth)",
        "description": "Growth studio plan (annual — 2 months free).",
        "billing_interval": "yearly",
        "plan_version": 1,
        "price_minor": 999000,
        "tax_rate_bps": 1800,
        "currency": "INR",
        "is_public": True,
        "is_active": True,
        "sort_order": 4,
    },
    {
        "id": "00000000-0000-4000-8000-000000000301",
        "code": "premium",
        "name": "Premium (Pro Studio)",
        "description": "Unlimited monthly volume, advanced analytics, and self audit logs.",
        "billing_interval": "monthly",
        "plan_version": 1,
        "price_minor": 199900,
        "tax_rate_bps": 1800,
        "currency": "INR",
        "is_public": True,
        "is_active": True,
        "sort_order": 5,
    },
    {
        "id": "00000000-0000-4000-8000-000000000302",
        "code": "premium",
        "name": "Premium (Pro Studio)",
        "description": "Pro studio plan (annual — 2 months free).",
        "billing_interval": "yearly",
        "plan_version": 1,
        "price_minor": 1999000,
        "tax_rate_bps": 1800,
        "currency": "INR",
        "is_public": True,
        "is_active": True,
        "sort_order": 6,
    },
]

# 22 MVP entitlement keys per plan tier (aligned with docs/03-subscription-entitlements.md).
_TIER_ENTITLEMENTS: dict[str, dict[str, tuple[str, Any]]] = {
    "basic": {
        "dashboard_basic": ("boolean", True),
        "customers": ("boolean", True),
        "max_customers": ("integer_limit", 300),
        "services_catalog": ("boolean", True),
        "max_catalog_items": ("integer_limit", 50),
        "bookings": ("boolean", True),
        "max_monthly_bookings": ("integer_limit", 50),
        "orders": ("boolean", True),
        "max_monthly_orders": ("integer_limit", 75),
        "invoices": ("boolean", True),
        "max_monthly_invoices": ("integer_limit", 75),
        "payments": ("boolean", True),
        "print_a4": ("boolean", True),
        "print_thermal": ("boolean", False),
        "pdf_download": ("boolean", False),
        "custom_branding": ("boolean", False),
        "reports_basic": ("boolean", True),
        "reports_advanced": ("boolean", False),
        "export_csv": ("boolean", False),
        "audit_view_self": ("boolean", False),
        "max_storage_mb": ("integer_limit", 100),
        "priority_support": ("boolean", False),
    },
    "advanced": {
        "dashboard_basic": ("boolean", True),
        "customers": ("boolean", True),
        "max_customers": ("integer_limit", 2500),
        "services_catalog": ("boolean", True),
        "max_catalog_items": ("integer_limit", 250),
        "bookings": ("boolean", True),
        "max_monthly_bookings": ("integer_limit", 300),
        "orders": ("boolean", True),
        "max_monthly_orders": ("integer_limit", 500),
        "invoices": ("boolean", True),
        "max_monthly_invoices": ("integer_limit", 500),
        "payments": ("boolean", True),
        "print_a4": ("boolean", True),
        "print_thermal": ("boolean", True),
        "pdf_download": ("boolean", True),
        "custom_branding": ("boolean", True),
        "reports_basic": ("boolean", True),
        "reports_advanced": ("boolean", True),
        "export_csv": ("boolean", True),
        "audit_view_self": ("boolean", False),
        "max_storage_mb": ("integer_limit", 500),
        "priority_support": ("boolean", False),
    },
    "premium": {
        "dashboard_basic": ("boolean", True),
        "customers": ("boolean", True),
        "max_customers": ("integer_limit", 25000),
        "services_catalog": ("boolean", True),
        "max_catalog_items": ("integer_limit", 1000),
        "bookings": ("boolean", True),
        "max_monthly_bookings": ("integer_limit", -1),
        "orders": ("boolean", True),
        "max_monthly_orders": ("integer_limit", -1),
        "invoices": ("boolean", True),
        "max_monthly_invoices": ("integer_limit", -1),
        "payments": ("boolean", True),
        "print_a4": ("boolean", True),
        "print_thermal": ("boolean", True),
        "pdf_download": ("boolean", True),
        "custom_branding": ("boolean", True),
        "reports_basic": ("boolean", True),
        "reports_advanced": ("boolean", True),
        "export_csv": ("boolean", True),
        "audit_view_self": ("boolean", True),
        "max_storage_mb": ("integer_limit", 2048),
        "priority_support": ("boolean", True),
    },
}


def upgrade() -> None:
    # ------------------------------------------------------------------
    # Control-Plane Tables (11)
    # ------------------------------------------------------------------
    op.create_table(
        "tenants",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("suspension_reason", sa.String(500), nullable=True),
        sa.Column("suspended_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("default_currency", sa.String(3), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("onboarding_completed_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("archived_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tenants"),
        sa.UniqueConstraint("slug", name="uq_tenants_slug"),
        sa.CheckConstraint(
            "status IN ('active', 'suspended', 'archived')",
            name="ck_tenants_status_valid",
        ),
        **_OPTS,
    )
    op.create_index("ix_tenants_status", "tenants", ["status"])

    op.create_table(
        "users",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("full_name", sa.String(150), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone_e164", sa.String(20), nullable=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(30), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("email_verified_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("mfa_secret_encrypted", sa.String(512), nullable=True),
        sa.Column("token_version", sa.Integer(), nullable=False),
        sa.Column("failed_login_attempts", sa.Integer(), nullable=False),
        sa.Column("locked_until", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("last_login_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column(
            "active_owner_tenant_id",
            _UUID,
            sa.Computed(
                "CASE WHEN role = 'STUDIO_OWNER' AND status <> 'archived' "
                "THEN tenant_id ELSE NULL END",
                persisted=True,
            ),
            nullable=True,
        ),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("archived_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], ondelete="RESTRICT", name="fk_users_tenant_id_tenants"
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_users_tenant_id_id"),
        sa.UniqueConstraint("active_owner_tenant_id", name="uq_users_single_active_owner"),
        sa.CheckConstraint("role = 'STUDIO_OWNER'", name="ck_users_role_mvp_owner"),
        sa.CheckConstraint(
            "status IN ('pending_verification', 'active', 'locked', 'archived')",
            name="ck_users_status_valid",
        ),
        sa.CheckConstraint("token_version >= 1", name="ck_users_token_ver_pos"),
        sa.CheckConstraint("failed_login_attempts >= 0", name="ck_users_failed_attempts_nn"),
        **_OPTS,
    )
    op.create_index("ix_users_tenant_status", "users", ["tenant_id", "status"])

    op.create_table(
        "super_admins",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("full_name", sa.String(150), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("mfa_secret_encrypted", sa.String(512), nullable=True),
        sa.Column("mfa_recovery_codes_json", sa.JSON(), nullable=True),
        sa.Column("token_version", sa.Integer(), nullable=False),
        sa.Column("failed_login_attempts", sa.Integer(), nullable=False),
        sa.Column("locked_until", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("last_login_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_super_admins"),
        sa.UniqueConstraint("email", name="uq_super_admins_email"),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="ck_super_admins_status_valid"),
        sa.CheckConstraint("token_version >= 1", name="ck_super_admins_token_ver_pos"),
        sa.CheckConstraint("failed_login_attempts >= 0", name="ck_super_admins_failed_attempts_nn"),
        **_OPTS,
    )

    op.create_table(
        "subscription_plans",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("billing_interval", sa.String(20), nullable=False),
        sa.Column("plan_version", sa.Integer(), nullable=False),
        sa.Column("price_minor", sa.BigInteger(), nullable=False),
        sa.Column("tax_rate_bps", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_subscription_plans"),
        sa.UniqueConstraint(
            "code", "billing_interval", "plan_version", name="uq_sub_plans_code_int_ver"
        ),
        sa.CheckConstraint(
            "code IN ('basic', 'advanced', 'premium')", name="ck_subscription_plans_code_valid"
        ),
        sa.CheckConstraint(
            "billing_interval IN ('monthly', 'yearly')",
            name="ck_subscription_plans_interval_valid",
        ),
        sa.CheckConstraint("plan_version >= 1", name="ck_subscription_plans_plan_ver_pos"),
        sa.CheckConstraint("price_minor >= 0", name="ck_subscription_plans_price_nn"),
        sa.CheckConstraint(
            "tax_rate_bps >= 0 AND tax_rate_bps <= 10000",
            name="ck_subscription_plans_tax_bps_range",
        ),
        **_OPTS,
    )

    op.create_table(
        "plan_entitlements",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("plan_id", _UUID, nullable=False),
        sa.Column("feature_key", sa.String(80), nullable=False),
        sa.Column("value_type", sa.String(20), nullable=False),
        sa.Column("bool_value", sa.Boolean(), nullable=True),
        sa.Column("int_value", sa.BigInteger(), nullable=True),
        sa.Column("text_value", sa.String(200), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_plan_entitlements"),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["subscription_plans.id"],
            ondelete="RESTRICT",
            name="fk_plan_entitlements_plan_id_subscription_plans",
        ),
        sa.UniqueConstraint("plan_id", "feature_key", name="uq_plan_ent_plan_feature"),
        sa.CheckConstraint(
            "value_type IN ('boolean', 'integer_limit', 'text')",
            name="ck_plan_entitlements_value_type_valid",
        ),
        sa.CheckConstraint(
            "(value_type = 'boolean' AND bool_value IS NOT NULL) OR "
            "(value_type = 'integer_limit' AND int_value IS NOT NULL) OR "
            "(value_type = 'text' AND text_value IS NOT NULL)",
            name="ck_plan_entitlements_value_matches_type",
        ),
        **_OPTS,
    )
    op.create_index("ix_plan_entitlements_plan_id", "plan_entitlements", ["plan_id"])

    op.create_table(
        "tenant_subscriptions",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("plan_id", _UUID, nullable=False),
        sa.Column("plan_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("trial_starts_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("trial_ends_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("current_period_start", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("current_period_end", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("grace_ends_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("read_only_ends_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column(
            "cancel_at_period_end", sa.Boolean(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("cancelled_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("billing_provider", sa.String(20), nullable=False),
        sa.Column("external_customer_id", sa.String(120), nullable=True),
        sa.Column("external_subscription_id", sa.String(120), nullable=True),
        sa.Column("entitlement_overrides_json", sa.JSON(), nullable=True),
        sa.Column("override_reason", sa.String(500), nullable=True),
        sa.Column("override_expires_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("override_by_admin_id", _UUID, nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column(
            "current_tenant_id",
            _UUID,
            sa.Computed("CASE WHEN is_current = 1 THEN tenant_id ELSE NULL END", persisted=True),
            nullable=True,
        ),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_subscriptions"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_tenant_subscriptions_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["subscription_plans.id"],
            ondelete="RESTRICT",
            name="fk_tenant_subscriptions_plan_id_subscription_plans",
        ),
        sa.ForeignKeyConstraint(
            ["override_by_admin_id"],
            ["super_admins.id"],
            ondelete="RESTRICT",
            name="fk_tenant_subscriptions_override_by_admin_id_super_admins",
        ),
        sa.UniqueConstraint("current_tenant_id", name="uq_tenant_subs_one_current"),
        sa.UniqueConstraint("external_subscription_id", name="uq_tenant_subs_ext_sub"),
        sa.CheckConstraint(
            "status IN ('trialing', 'active', 'past_due', 'grace_period', "
            "'expired', 'suspended', 'cancelled')",
            name="ck_tenant_subscriptions_status_valid",
        ),
        sa.CheckConstraint(
            "billing_provider IN ('manual', 'razorpay')",
            name="ck_tenant_subscriptions_provider_valid",
        ),
        sa.CheckConstraint("plan_version >= 1", name="ck_tenant_subscriptions_plan_ver_pos"),
        sa.CheckConstraint(
            "(entitlement_overrides_json IS NULL) OR "
            "(override_reason IS NOT NULL AND override_expires_at IS NOT NULL)",
            name="ck_tenant_subscriptions_override_audited",
        ),
        **_OPTS,
    )
    op.create_index(
        "ix_tenant_subs_status_period_end",
        "tenant_subscriptions",
        ["status", "current_period_end"],
    )
    op.create_index("ix_tenant_subs_tenant_id", "tenant_subscriptions", ["tenant_id"])

    op.create_table(
        "subscription_invoices",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("subscription_id", _UUID, nullable=False),
        sa.Column("invoice_number", sa.String(50), nullable=False),
        sa.Column("fiscal_year", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("subtotal_minor", sa.BigInteger(), nullable=False),
        sa.Column("discount_minor", sa.BigInteger(), nullable=False),
        sa.Column("taxable_minor", sa.BigInteger(), nullable=False),
        sa.Column("cgst_minor", sa.BigInteger(), nullable=False),
        sa.Column("sgst_minor", sa.BigInteger(), nullable=False),
        sa.Column("igst_minor", sa.BigInteger(), nullable=False),
        sa.Column("tax_minor", sa.BigInteger(), nullable=False),
        sa.Column("grand_total_minor", sa.BigInteger(), nullable=False),
        sa.Column("paid_minor", sa.BigInteger(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("issued_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("paid_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("billing_snapshot_json", sa.JSON(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_admin_id", _UUID, nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_subscription_invoices"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_subscription_invoices_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["tenant_subscriptions.id"],
            ondelete="RESTRICT",
            name="fk_subscription_invoices_subscription_id_tenant_subscriptions",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_admin_id"],
            ["super_admins.id"],
            ondelete="RESTRICT",
            name="fk_subscription_invoices_created_by_admin_id_super_admins",
        ),
        sa.UniqueConstraint("invoice_number", name="uq_sub_invoices_number"),
        sa.CheckConstraint(
            "status IN ('draft', 'issued', 'paid', 'void', 'refunded')",
            name="ck_subscription_invoices_status_valid",
        ),
        sa.CheckConstraint(
            "subtotal_minor >= 0 AND discount_minor >= 0 AND taxable_minor >= 0 AND "
            "cgst_minor >= 0 AND sgst_minor >= 0 AND igst_minor >= 0 AND tax_minor >= 0 AND "
            "grand_total_minor >= 0 AND paid_minor >= 0",
            name="ck_subscription_invoices_amounts_nn",
        ),
        sa.CheckConstraint(
            "discount_minor <= subtotal_minor", name="ck_subscription_invoices_discount_le_sub"
        ),
        **_OPTS,
    )
    op.create_index(
        "ix_sub_invoices_tenant_status", "subscription_invoices", ["tenant_id", "status"]
    )

    op.create_table(
        "subscription_payments",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("subscription_invoice_id", _UUID, nullable=False),
        sa.Column("subscription_id", _UUID, nullable=False),
        sa.Column("payment_provider", sa.String(20), nullable=False),
        sa.Column("payment_mode", sa.String(30), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("reference_number", sa.String(120), nullable=True),
        sa.Column("provider_payment_id", sa.String(120), nullable=True),
        sa.Column("provider_order_id", sa.String(120), nullable=True),
        sa.Column("provider_event_id", sa.String(120), nullable=True),
        sa.Column("provider_event_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("paid_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("recorded_by_admin_id", _UUID, nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_subscription_payments"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_subscription_payments_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_invoice_id"],
            ["subscription_invoices.id"],
            ondelete="RESTRICT",
            name="fk_subscription_payments_sub_inv_id",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["tenant_subscriptions.id"],
            ondelete="RESTRICT",
            name="fk_subscription_payments_subscription_id_tenant_subscriptions",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_admin_id"],
            ["super_admins.id"],
            ondelete="RESTRICT",
            name="fk_subscription_payments_recorded_by_admin_id_super_admins",
        ),
        sa.UniqueConstraint("provider_event_id", name="uq_sub_payments_event_id"),
        sa.CheckConstraint(
            "payment_provider IN ('manual', 'razorpay')",
            name="ck_subscription_payments_provider_valid",
        ),
        sa.CheckConstraint(
            "payment_mode IN ('bank_transfer', 'neft', 'imps', 'upi', 'card', "
            "'netbanking', 'refund')",
            name="ck_subscription_payments_mode_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'captured', 'failed', 'refunded')",
            name="ck_subscription_payments_status_valid",
        ),
        sa.CheckConstraint("amount_minor > 0", name="ck_subscription_payments_amount_pos"),
        **_OPTS,
    )
    op.create_index(
        "ix_sub_payments_tenant_status", "subscription_payments", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_sub_payments_sub_invoice", "subscription_payments", ["subscription_invoice_id"]
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("occurred_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("actor_type", sa.String(20), nullable=False),
        sa.Column("actor_id", _UUID, nullable=True),
        sa.Column("tenant_id", _UUID, nullable=True),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("resource_type", sa.String(60), nullable=False),
        sa.Column("resource_id", sa.String(64), nullable=True),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("before_redacted_json", sa.JSON(), nullable=True),
        sa.Column("after_redacted_json", sa.JSON(), nullable=True),
        sa.Column("request_id", sa.String(80), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(512), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_audit_logs_tenant_id_tenants",
        ),
        sa.CheckConstraint(
            "actor_type IN ('STUDIO_OWNER', 'SUPER_ADMIN', 'SYSTEM', 'WEBHOOK')",
            name="ck_audit_logs_actor_type_valid",
        ),
        sa.CheckConstraint(
            "outcome IN ('SUCCESS', 'FAILURE', 'DENIED')",
            name="ck_audit_logs_outcome_valid",
        ),
        **_OPTS,
    )
    op.create_index("ix_audit_logs_tenant_occurred", "audit_logs", ["tenant_id", "occurred_at"])
    op.create_index("ix_audit_logs_action_occurred", "audit_logs", ["action", "occurred_at"])
    op.create_index("ix_audit_logs_resource", "audit_logs", ["resource_type", "resource_id"])

    op.create_table(
        "refresh_token_families",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("subject_type", sa.String(20), nullable=False),
        sa.Column("user_id", _UUID, nullable=True),
        sa.Column("super_admin_id", _UUID, nullable=True),
        sa.Column("tenant_id", _UUID, nullable=True),
        sa.Column("family_id", _UUID, nullable=False),
        sa.Column("current_token_hash", _HASH64, nullable=False),
        sa.Column("previous_token_hash", _HASH64, nullable=True),
        sa.Column("rotated_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("absolute_expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("revoked_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("revoked_reason", sa.String(100), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(512), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_refresh_token_families"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_rt_fam_tenant_user",
        ),
        sa.ForeignKeyConstraint(
            ["super_admin_id"],
            ["super_admins.id"],
            ondelete="RESTRICT",
            name="fk_refresh_token_families_super_admin_id_super_admins",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_refresh_token_families_tenant_id_tenants",
        ),
        sa.UniqueConstraint("current_token_hash", name="uq_rt_fam_curr_hash"),
        sa.CheckConstraint(
            "(subject_type = 'STUDIO_OWNER' AND user_id IS NOT NULL "
            "AND tenant_id IS NOT NULL AND super_admin_id IS NULL) OR "
            "(subject_type = 'SUPER_ADMIN' AND super_admin_id IS NOT NULL "
            "AND user_id IS NULL AND tenant_id IS NULL)",
            name="ck_refresh_token_families_subject_xor",
        ),
        **_OPTS,
    )
    op.create_index("ix_rt_fam_family_id", "refresh_token_families", ["family_id"])
    op.create_index("ix_rt_fam_prev_hash", "refresh_token_families", ["previous_token_hash"])
    op.create_index(
        "ix_rt_fam_tenant_revoked", "refresh_token_families", ["tenant_id", "revoked_at"]
    )

    op.create_table(
        "idempotency_keys",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=True),
        sa.Column(
            "tenant_scope_key",
            _ASCII36,
            sa.Computed("COALESCE(tenant_id, 'PLATFORM')", persisted=True),
            nullable=False,
        ),
        sa.Column("scope", sa.String(60), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", _HASH64, nullable=False),
        sa.Column("response_status_code", sa.Integer(), nullable=True),
        sa.Column("response_body_json", sa.JSON(), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_idempotency_keys"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_idempotency_keys_tenant_id_tenants",
        ),
        sa.UniqueConstraint(
            "scope", "tenant_scope_key", "idempotency_key", name="uq_idem_scope_tenant_key"
        ),
        **_OPTS,
    )
    op.create_index("ix_idem_expires_at", "idempotency_keys", ["expires_at"])

    # ------------------------------------------------------------------
    # Tenant-Plane Tables (12) — composite (tenant_id, id) FKs everywhere
    # ------------------------------------------------------------------
    op.create_table(
        "tenant_settings",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("studio_legal_name", sa.String(200), nullable=False),
        sa.Column("studio_display_name", sa.String(200), nullable=False),
        sa.Column("phone_e164", sa.String(20), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("address_line1", sa.String(255), nullable=True),
        sa.Column("address_line2", sa.String(255), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("state_name", sa.String(100), nullable=True),
        sa.Column("state_code", sa.String(4), nullable=True),
        sa.Column("postal_code", sa.String(20), nullable=True),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("gst_enabled", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("gstin", sa.String(20), nullable=True),
        sa.Column("tax_label", sa.String(20), nullable=False),
        sa.Column(
            "tax_inclusive_default", sa.Boolean(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("fy_start_month", sa.Integer(), nullable=False),
        sa.Column("invoice_prefix", sa.String(20), nullable=False),
        sa.Column("credit_note_prefix", sa.String(20), nullable=False),
        sa.Column("receipt_prefix", sa.String(20), nullable=False),
        sa.Column("booking_prefix", sa.String(20), nullable=False),
        sa.Column("order_prefix", sa.String(20), nullable=False),
        sa.Column("default_print_format", sa.String(20), nullable=False),
        sa.Column("invoice_terms", sa.Text(), nullable=True),
        sa.Column("invoice_footer_note", sa.String(500), nullable=True),
        sa.Column("thermal_footer_note", sa.String(255), nullable=True),
        sa.Column("bank_name", sa.String(150), nullable=True),
        sa.Column("bank_account_name", sa.String(150), nullable=True),
        sa.Column("bank_account_masked", sa.String(40), nullable=True),
        sa.Column("bank_ifsc", sa.String(20), nullable=True),
        sa.Column("upi_id", sa.String(120), nullable=True),
        sa.Column("logo_object_key", sa.String(500), nullable=True),
        sa.Column("logo_mime_type", sa.String(50), nullable=True),
        sa.Column("logo_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("upi_qr_object_key", sa.String(500), nullable=True),
        sa.Column("upi_qr_mime_type", sa.String(50), nullable=True),
        sa.Column("upi_qr_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_settings"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_tenant_settings_tenant_id_tenants",
        ),
        sa.UniqueConstraint("tenant_id", name="uq_tenant_settings_tenant"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_tenant_settings_tenant_id_id"),
        sa.CheckConstraint("fy_start_month BETWEEN 1 AND 12", name="ck_tenant_settings_fy_month"),
        sa.CheckConstraint(
            "default_print_format IN ('a4', 'thermal80', 'thermal58')",
            name="ck_tenant_settings_print_fmt_valid",
        ),
        sa.CheckConstraint(
            "(logo_size_bytes IS NULL) OR (logo_size_bytes >= 0)",
            name="ck_tenant_settings_logo_size_nn",
        ),
        sa.CheckConstraint(
            "(upi_qr_size_bytes IS NULL) OR (upi_qr_size_bytes >= 0)",
            name="ck_tenant_settings_qr_size_nn",
        ),
        **_OPTS,
    )
    op.create_index("ix_tenant_settings_tenant_id", "tenant_settings", ["tenant_id"])

    op.create_table(
        "document_sequences",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("doc_type", sa.String(20), nullable=False),
        sa.Column("series_prefix", sa.String(20), nullable=False),
        sa.Column("fiscal_year", sa.String(10), nullable=False),
        sa.Column("next_value", sa.BigInteger(), nullable=False),
        sa.Column("padding_width", sa.Integer(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_document_sequences"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_document_sequences_tenant_id_tenants",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_document_sequences_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id", "doc_type", "fiscal_year", name="uq_doc_seq_tenant_type_fy"
        ),
        sa.CheckConstraint(
            "doc_type IN ('invoice', 'credit_note', 'receipt', 'booking', 'order')",
            name="ck_document_sequences_doc_type_valid",
        ),
        sa.CheckConstraint("next_value >= 1", name="ck_document_sequences_next_val_pos"),
        sa.CheckConstraint(
            "padding_width BETWEEN 1 AND 8", name="ck_document_sequences_pad_width_range"
        ),
        **_OPTS,
    )
    op.create_index("ix_document_sequences_tenant_id", "document_sequences", ["tenant_id"])

    op.create_table(
        "usage_counters",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("metric_key", sa.String(60), nullable=False),
        sa.Column("period_key", sa.String(16), nullable=False),
        sa.Column("current_value", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_usage_counters"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_usage_counters_tenant_id_tenants",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_usage_counters_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id", "metric_key", "period_key", name="uq_usage_tenant_metric_period"
        ),
        sa.CheckConstraint("current_value >= 0", name="ck_usage_counters_value_nn"),
        **_OPTS,
    )
    op.create_index("ix_usage_counters_tenant_id", "usage_counters", ["tenant_id"])

    op.create_table(
        "customers",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("phone_e164", sa.String(20), nullable=True),
        sa.Column("alt_phone_e164", sa.String(20), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("address_line1", sa.String(255), nullable=True),
        sa.Column("address_line2", sa.String(255), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("state_name", sa.String(100), nullable=True),
        sa.Column("state_code", sa.String(4), nullable=True),
        sa.Column("postal_code", sa.String(20), nullable=True),
        sa.Column("gstin", sa.String(20), nullable=True),
        sa.Column("source_note", sa.String(100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("archived_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_customers"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_customers_tenant_id_tenants",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id_id"),
        **_OPTS,
    )
    op.create_index("ix_customers_tenant_id", "customers", ["tenant_id"])
    op.create_index("ix_customers_tenant_name", "customers", ["tenant_id", "full_name"])
    op.create_index("ix_customers_tenant_phone", "customers", ["tenant_id", "phone_e164"])
    op.create_index("ix_customers_tenant_email", "customers", ["tenant_id", "email"])

    op.create_table(
        "services",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("item_type", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(50), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("default_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("unit_label", sa.String(30), nullable=False),
        sa.Column("hsn_sac_code", sa.String(20), nullable=True),
        sa.Column("tax_rate_bps", sa.Integer(), nullable=False),
        sa.Column("default_duration_min", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("archived_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_services"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_services_tenant_id_tenants",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_services_tenant_id_id"),
        sa.CheckConstraint(
            "item_type IN ('service', 'package', 'product')", name="ck_services_item_type_valid"
        ),
        sa.CheckConstraint("default_price_minor >= 0", name="ck_services_price_nn"),
        sa.CheckConstraint(
            "tax_rate_bps >= 0 AND tax_rate_bps <= 10000", name="ck_services_tax_bps_range"
        ),
        sa.CheckConstraint(
            "default_duration_min IS NULL OR default_duration_min > 0",
            name="ck_services_duration_pos",
        ),
        **_OPTS,
    )
    op.create_index("ix_services_tenant_id", "services", ["tenant_id"])
    op.create_index(
        "ix_services_tenant_type_active", "services", ["tenant_id", "item_type", "is_active"]
    )
    op.create_index("ix_services_tenant_name", "services", ["tenant_id", "name"])

    op.create_table(
        "bookings",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("booking_number", sa.String(50), nullable=False),
        sa.Column("customer_id", _UUID, nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("event_start_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("event_end_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("venue", sa.String(300), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("estimated_total_minor", sa.BigInteger(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("reschedule_history_json", sa.JSON(), nullable=True),
        sa.Column("cancellation_reason", sa.String(500), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("archived_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_bookings"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_bookings_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_bookings_tenant_customer",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_bookings_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "booking_number", name="uq_bookings_tenant_num"),
        sa.CheckConstraint(
            "status IN ('inquiry', 'confirmed', 'completed', 'cancelled', 'no_show')",
            name="ck_bookings_status_valid",
        ),
        sa.CheckConstraint("event_end_at > event_start_at", name="ck_bookings_event_window_valid"),
        sa.CheckConstraint("estimated_total_minor >= 0", name="ck_bookings_est_total_nn"),
        **_OPTS,
    )
    op.create_index("ix_bookings_tenant_id", "bookings", ["tenant_id"])
    op.create_index("ix_bookings_tenant_start", "bookings", ["tenant_id", "event_start_at"])
    op.create_index("ix_bookings_tenant_status", "bookings", ["tenant_id", "status"])

    op.create_table(
        "booking_items",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("booking_id", _UUID, nullable=False),
        sa.Column("service_id", _UUID, nullable=True),
        sa.Column("item_name_snapshot", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("hsn_sac_code", sa.String(20), nullable=True),
        sa.Column("quantity", sa.DECIMAL(12, 3), nullable=False),
        sa.Column("unit_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("discount_minor", sa.BigInteger(), nullable=False),
        sa.Column("tax_rate_bps", sa.Integer(), nullable=False),
        sa.Column("line_total_minor", sa.BigInteger(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_booking_items"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_booking_items_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["bookings.tenant_id", "bookings.id"],
            ondelete="RESTRICT",
            name="fk_booking_items_tenant_bkg",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "service_id"],
            ["services.tenant_id", "services.id"],
            ondelete="RESTRICT",
            name="fk_booking_items_tenant_svc",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_booking_items_tenant_id_id"),
        sa.CheckConstraint("quantity > 0", name="ck_booking_items_qty_pos"),
        sa.CheckConstraint(
            "unit_price_minor >= 0 AND discount_minor >= 0", name="ck_booking_items_price_nn"
        ),
        sa.CheckConstraint("line_total_minor >= 0", name="ck_booking_items_line_total_nn"),
        sa.CheckConstraint(
            "tax_rate_bps >= 0 AND tax_rate_bps <= 10000", name="ck_booking_items_tax_bps_range"
        ),
        **_OPTS,
    )
    op.create_index("ix_booking_items_tenant_id", "booking_items", ["tenant_id"])
    op.create_index("ix_booking_items_tenant_bkg", "booking_items", ["tenant_id", "booking_id"])

    op.create_table(
        "orders",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("order_number", sa.String(50), nullable=False),
        sa.Column("customer_id", _UUID, nullable=False),
        sa.Column("booking_id", _UUID, nullable=True),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("delivered_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("estimated_total_minor", sa.BigInteger(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cancellation_reason", sa.String(500), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("archived_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_orders"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_orders_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_orders_tenant_customer",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["bookings.tenant_id", "bookings.id"],
            ondelete="RESTRICT",
            name="fk_orders_tenant_booking",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_orders_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "order_number", name="uq_orders_tenant_num"),
        sa.CheckConstraint(
            "status IN ('pending', 'in_progress', 'ready', 'delivered', 'cancelled')",
            name="ck_orders_status_valid",
        ),
        sa.CheckConstraint("estimated_total_minor >= 0", name="ck_orders_est_total_nn"),
        **_OPTS,
    )
    op.create_index("ix_orders_tenant_id", "orders", ["tenant_id"])
    op.create_index(
        "ix_orders_tenant_status_due", "orders", ["tenant_id", "status", "due_date"]
    )
    op.create_index("ix_orders_tenant_booking", "orders", ["tenant_id", "booking_id"])

    op.create_table(
        "order_items",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("order_id", _UUID, nullable=False),
        sa.Column("service_id", _UUID, nullable=True),
        sa.Column("item_name_snapshot", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("hsn_sac_code", sa.String(20), nullable=True),
        sa.Column("quantity", sa.DECIMAL(12, 3), nullable=False),
        sa.Column("unit_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("discount_minor", sa.BigInteger(), nullable=False),
        sa.Column("tax_rate_bps", sa.Integer(), nullable=False),
        sa.Column("line_total_minor", sa.BigInteger(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_order_items"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_order_items_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            ondelete="RESTRICT",
            name="fk_order_items_tenant_order",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "service_id"],
            ["services.tenant_id", "services.id"],
            ondelete="RESTRICT",
            name="fk_order_items_tenant_svc",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_order_items_tenant_id_id"),
        sa.CheckConstraint("quantity > 0", name="ck_order_items_qty_pos"),
        sa.CheckConstraint(
            "unit_price_minor >= 0 AND discount_minor >= 0", name="ck_order_items_price_nn"
        ),
        sa.CheckConstraint("line_total_minor >= 0", name="ck_order_items_line_total_nn"),
        sa.CheckConstraint(
            "tax_rate_bps >= 0 AND tax_rate_bps <= 10000", name="ck_order_items_tax_bps_range"
        ),
        **_OPTS,
    )
    op.create_index("ix_order_items_tenant_id", "order_items", ["tenant_id"])
    op.create_index("ix_order_items_tenant_order", "order_items", ["tenant_id", "order_id"])

    op.create_table(
        "invoices",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("invoice_type", sa.String(25), nullable=False),
        sa.Column("original_invoice_id", _UUID, nullable=True),
        sa.Column("invoice_number", sa.String(50), nullable=True),
        sa.Column("fiscal_year", sa.String(10), nullable=True),
        sa.Column("customer_id", _UUID, nullable=False),
        sa.Column("booking_id", _UUID, nullable=True),
        sa.Column("order_id", _UUID, nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("tax_inclusive", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("place_of_supply_state_code", sa.String(4), nullable=True),
        sa.Column("is_inter_state", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("subtotal_minor", sa.BigInteger(), nullable=False),
        sa.Column("line_discount_minor", sa.BigInteger(), nullable=False),
        sa.Column("invoice_discount_minor", sa.BigInteger(), nullable=False),
        sa.Column("taxable_minor", sa.BigInteger(), nullable=False),
        sa.Column("cgst_minor", sa.BigInteger(), nullable=False),
        sa.Column("sgst_minor", sa.BigInteger(), nullable=False),
        sa.Column("igst_minor", sa.BigInteger(), nullable=False),
        sa.Column("tax_minor", sa.BigInteger(), nullable=False),
        sa.Column("round_off_minor", sa.BigInteger(), nullable=False),
        sa.Column("grand_total_minor", sa.BigInteger(), nullable=False),
        sa.Column("paid_minor", sa.BigInteger(), nullable=False),
        sa.Column("credited_minor", sa.BigInteger(), nullable=False),
        sa.Column("balance_due_minor", sa.BigInteger(), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("issued_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("voided_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("void_reason", sa.String(500), nullable=True),
        sa.Column("print_count", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("terms_snapshot", sa.Text(), nullable=True),
        sa.Column("print_snapshot_json", sa.JSON(), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_invoices"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_invoices_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_invoices_tenant_customer",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["bookings.tenant_id", "bookings.id"],
            ondelete="RESTRICT",
            name="fk_invoices_tenant_booking",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            ondelete="RESTRICT",
            name="fk_invoices_tenant_order",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "original_invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_invoices_tenant_orig_inv",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_invoices_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "invoice_number", name="uq_invoices_tenant_num"),
        sa.CheckConstraint(
            "invoice_type IN ('tax_invoice', 'bill_of_supply', 'receipt', 'credit_note')",
            name="ck_invoices_type_valid",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'issued', 'partially_paid', 'paid', 'void')",
            name="ck_invoices_status_valid",
        ),
        sa.CheckConstraint(
            "subtotal_minor >= 0 AND line_discount_minor >= 0 AND "
            "invoice_discount_minor >= 0 AND taxable_minor >= 0 AND "
            "cgst_minor >= 0 AND sgst_minor >= 0 AND igst_minor >= 0 AND tax_minor >= 0 AND "
            "grand_total_minor >= 0 AND paid_minor >= 0 AND credited_minor >= 0 AND "
            "balance_due_minor >= 0 AND print_count >= 0",
            name="ck_invoices_amounts_nn",
        ),
        sa.CheckConstraint(
            "round_off_minor >= -99 AND round_off_minor <= 99",
            name="ck_invoices_round_off_bounds",
        ),
        sa.CheckConstraint(
            "(status = 'draft') OR (invoice_number IS NOT NULL AND issued_at IS NOT NULL)",
            name="ck_invoices_issued_requires_num",
        ),
        **_OPTS,
    )
    op.create_index("ix_invoices_tenant_id", "invoices", ["tenant_id"])
    op.create_index("ix_invoices_tenant_status_due", "invoices", ["tenant_id", "status", "due_date"])
    op.create_index("ix_invoices_tenant_customer", "invoices", ["tenant_id", "customer_id"])

    op.create_table(
        "invoice_items",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("invoice_id", _UUID, nullable=False),
        sa.Column("service_id", _UUID, nullable=True),
        sa.Column("item_name_snapshot", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("unit_label", sa.String(30), nullable=False),
        sa.Column("hsn_sac_code", sa.String(20), nullable=True),
        sa.Column("quantity", sa.DECIMAL(12, 3), nullable=False),
        sa.Column("unit_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("subtotal_minor", sa.BigInteger(), nullable=False),
        sa.Column("discount_minor", sa.BigInteger(), nullable=False),
        sa.Column("taxable_minor", sa.BigInteger(), nullable=False),
        sa.Column("tax_rate_bps", sa.Integer(), nullable=False),
        sa.Column("cgst_minor", sa.BigInteger(), nullable=False),
        sa.Column("sgst_minor", sa.BigInteger(), nullable=False),
        sa.Column("igst_minor", sa.BigInteger(), nullable=False),
        sa.Column("tax_minor", sa.BigInteger(), nullable=False),
        sa.Column("line_total_minor", sa.BigInteger(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_invoice_items"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_invoice_items_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_inv_items_tenant_inv",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "service_id"],
            ["services.tenant_id", "services.id"],
            ondelete="RESTRICT",
            name="fk_inv_items_tenant_svc",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_invoice_items_tenant_id_id"),
        sa.CheckConstraint("quantity > 0", name="ck_invoice_items_qty_pos"),
        sa.CheckConstraint(
            "unit_price_minor >= 0 AND subtotal_minor >= 0 AND discount_minor >= 0 AND "
            "taxable_minor >= 0 AND cgst_minor >= 0 AND sgst_minor >= 0 AND "
            "igst_minor >= 0 AND tax_minor >= 0 AND line_total_minor >= 0",
            name="ck_invoice_items_amounts_nn",
        ),
        sa.CheckConstraint(
            "tax_rate_bps >= 0 AND tax_rate_bps <= 10000", name="ck_invoice_items_tax_bps_range"
        ),
        **_OPTS,
    )
    op.create_index("ix_invoice_items_tenant_id", "invoice_items", ["tenant_id"])
    op.create_index("ix_inv_items_tenant_inv", "invoice_items", ["tenant_id", "invoice_id"])

    op.create_table(
        "payments",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("receipt_number", sa.String(50), nullable=False),
        sa.Column("customer_id", _UUID, nullable=False),
        sa.Column("invoice_id", _UUID, nullable=True),
        sa.Column("booking_id", _UUID, nullable=True),
        sa.Column("order_id", _UUID, nullable=True),
        sa.Column("reverses_payment_id", _UUID, nullable=True),
        sa.Column("payment_type", sa.String(20), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("reference_number", sa.String(120), nullable=True),
        sa.Column("received_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_payments"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_customer",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_invoice",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["bookings.tenant_id", "bookings.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_booking",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_order",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reverses_payment_id"],
            ["payments.tenant_id", "payments.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_reversal",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_payments_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "receipt_number", name="uq_payments_tenant_rcpt"),
        sa.CheckConstraint(
            "payment_type IN ('payment', 'advance', 'refund', 'reversal')",
            name="ck_payments_type_valid",
        ),
        sa.CheckConstraint(
            "mode IN ('cash', 'upi', 'card', 'bank_transfer', 'cheque', 'other')",
            name="ck_payments_mode_valid",
        ),
        sa.CheckConstraint("amount_minor > 0", name="ck_payments_amount_pos"),
        sa.CheckConstraint(
            "(payment_type NOT IN ('refund', 'reversal')) OR (reason IS NOT NULL)",
            name="ck_payments_refund_requires_reason",
        ),
        **_OPTS,
    )
    op.create_index("ix_payments_tenant_id", "payments", ["tenant_id"])
    op.create_index("ix_payments_tenant_received", "payments", ["tenant_id", "received_at"])
    op.create_index("ix_payments_tenant_invoice", "payments", ["tenant_id", "invoice_id"])
    op.create_index("ix_payments_tenant_customer", "payments", ["tenant_id", "customer_id"])

    # ------------------------------------------------------------------
    # Seed Basic, Advanced, Premium Plans (6 rows) & Entitlements (132 rows)
    # ------------------------------------------------------------------
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    plans_table = sa.table(
        "subscription_plans",
        sa.column("id", _UUID),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.String),
        sa.column("billing_interval", sa.String),
        sa.column("plan_version", sa.Integer),
        sa.column("price_minor", sa.BigInteger),
        sa.column("tax_rate_bps", sa.Integer),
        sa.column("currency", sa.String),
        sa.column("is_public", sa.Boolean),
        sa.column("is_active", sa.Boolean),
        sa.column("sort_order", sa.Integer),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )
    op.bulk_insert(
        plans_table,
        [{**row, "created_at": now, "updated_at": now} for row in _PLAN_SEEDS],
    )

    entitlements_table = sa.table(
        "plan_entitlements",
        sa.column("id", _UUID),
        sa.column("plan_id", _UUID),
        sa.column("feature_key", sa.String),
        sa.column("value_type", sa.String),
        sa.column("bool_value", sa.Boolean),
        sa.column("int_value", sa.BigInteger),
        sa.column("text_value", sa.String),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )
    ent_rows: list[dict[str, Any]] = []
    for plan_idx, plan in enumerate(_PLAN_SEEDS, start=1):
        features = _TIER_ENTITLEMENTS[plan["code"]]
        for feat_idx, (feature_key, (value_type, val)) in enumerate(features.items(), start=1):
            ent_rows.append(
                {
                    "id": f"00000000-0000-4000-9000-{plan_idx:04d}{feat_idx:08d}",
                    "plan_id": plan["id"],
                    "feature_key": feature_key,
                    "value_type": value_type,
                    "bool_value": bool(val) if value_type == "boolean" else None,
                    "int_value": int(val) if value_type == "integer_limit" else None,
                    "text_value": str(val) if value_type == "text" else None,
                    "created_at": now,
                    "updated_at": now,
                }
            )
    op.bulk_insert(entitlements_table, ent_rows)


def downgrade() -> None:
    # Drop in strict reverse FK dependency order.
    op.drop_table("payments")
    op.drop_table("invoice_items")
    op.drop_table("invoices")
    op.drop_table("order_items")
    op.drop_table("orders")
    op.drop_table("booking_items")
    op.drop_table("bookings")
    op.drop_table("services")
    op.drop_table("customers")
    op.drop_table("usage_counters")
    op.drop_table("document_sequences")
    op.drop_table("tenant_settings")
    op.drop_table("idempotency_keys")
    op.drop_table("refresh_token_families")
    op.drop_table("audit_logs")
    op.drop_table("subscription_payments")
    op.drop_table("subscription_invoices")
    op.drop_table("tenant_subscriptions")
    op.drop_table("plan_entitlements")
    op.drop_table("subscription_plans")
    op.drop_table("super_admins")
    op.drop_table("users")
    op.drop_table("tenants")
