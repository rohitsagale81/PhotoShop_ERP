"""Control-plane SQLAlchemy 2.0 models (11 tables — MySQL 8.0+ InnoDB).

Covers tenant registry, physically separated STUDIO_OWNER (`users`) and SUPER_ADMIN
(`super_admins`) identities, SaaS Billing (completely isolated from Studio Billing),
append-only audit logs, refresh-token rotation families, and idempotency keys.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    UTC_DATETIME,
    UUID_TYPE,
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    VersionMixin,
    mysql_table_args,
    new_uuid,
    utcnow,
)

_ASCII_KEY_36 = mysql.VARCHAR(36, charset="ascii", collation="ascii_bin")


class Tenant(Base, TimestampMixin, SoftDeleteMixin, VersionMixin):
    """SaaS studio tenant registry."""

    __tablename__ = "tenants"
    __table_args__ = mysql_table_args(
        UniqueConstraint("slug", name="uq_tenants_slug"),
        CheckConstraint(
            "status IN ('active', 'suspended', 'archived')",
            name="status_valid",
        ),
        Index("ix_tenants_status", "status"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    suspension_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    suspended_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False, default="IN")
    default_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)


class User(Base, TimestampMixin, SoftDeleteMixin, VersionMixin):
    """STUDIO_OWNER login accounts ONLY (physically separated from super_admins).

    MySQL lacks partial unique indexes, so `active_owner_tenant_id` (STORED generated)
    enforces at most ONE non-archived STUDIO_OWNER per tenant at the InnoDB level.
    """

    __tablename__ = "users"
    __table_args__ = mysql_table_args(
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("tenant_id", "id", name="uq_users_tenant_id_id"),
        UniqueConstraint("active_owner_tenant_id", name="uq_users_single_active_owner"),
        CheckConstraint("role = 'STUDIO_OWNER'", name="role_mvp_owner"),
        CheckConstraint(
            "status IN ('pending_verification', 'active', 'locked', 'archived')",
            name="status_valid",
        ),
        CheckConstraint("token_version >= 1", name="token_ver_pos"),
        CheckConstraint("failed_login_attempts >= 0", name="failed_attempts_nn"),
        Index("ix_users_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="STUDIO_OWNER")
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending_verification",
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    mfa_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    mfa_secret_encrypted: Mapped[str | None] = mapped_column(String(512), nullable=True)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    active_owner_tenant_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        Computed(
            "CASE WHEN role = 'STUDIO_OWNER' AND status <> 'archived' "
            "THEN tenant_id ELSE NULL END",
            persisted=True,
        ),
        nullable=True,
    )


class SuperAdmin(Base, TimestampMixin):
    """Platform operator accounts (zero tenant_id; separate JWT audience)."""

    __tablename__ = "super_admins"
    __table_args__ = mysql_table_args(
        UniqueConstraint("email", name="uq_super_admins_email"),
        CheckConstraint("status IN ('active', 'disabled')", name="status_valid"),
        CheckConstraint("token_version >= 1", name="token_ver_pos"),
        CheckConstraint("failed_login_attempts >= 0", name="failed_attempts_nn"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    mfa_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    mfa_secret_encrypted: Mapped[str | None] = mapped_column(String(512), nullable=True)
    mfa_recovery_codes_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)


class SubscriptionPlan(Base, TimestampMixin):
    """Versioned SaaS subscription plans (Basic / Advanced / Premium)."""

    __tablename__ = "subscription_plans"
    __table_args__ = mysql_table_args(
        UniqueConstraint(
            "code",
            "billing_interval",
            "plan_version",
            name="uq_sub_plans_code_int_ver",
        ),
        CheckConstraint("code IN ('basic', 'advanced', 'premium')", name="code_valid"),
        CheckConstraint("billing_interval IN ('monthly', 'yearly')", name="interval_valid"),
        CheckConstraint("plan_version >= 1", name="plan_ver_pos"),
        CheckConstraint("price_minor >= 0", name="price_nn"),
        CheckConstraint("tax_rate_bps >= 0 AND tax_rate_bps <= 10000", name="tax_bps_range"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    billing_interval: Mapped[str] = mapped_column(String(20), nullable=False)
    plan_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tax_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=1800)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    is_public: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class PlanEntitlement(Base, TimestampMixin):
    """Backend-enforced boolean feature flags & numeric quota limits per plan."""

    __tablename__ = "plan_entitlements"
    __table_args__ = mysql_table_args(
        UniqueConstraint("plan_id", "feature_key", name="uq_plan_ent_plan_feature"),
        CheckConstraint(
            "value_type IN ('boolean', 'integer_limit', 'text')",
            name="value_type_valid",
        ),
        CheckConstraint(
            "(value_type = 'boolean' AND bool_value IS NOT NULL) OR "
            "(value_type = 'integer_limit' AND int_value IS NOT NULL) OR "
            "(value_type = 'text' AND text_value IS NOT NULL)",
            name="value_matches_type",
        ),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    plan_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("subscription_plans.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    feature_key: Mapped[str] = mapped_column(String(80), nullable=False)
    value_type: Mapped[str] = mapped_column(String(20), nullable=False)
    bool_value: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    int_value: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    text_value: Mapped[str | None] = mapped_column(String(200), nullable=True)


class TenantSubscription(Base, TimestampMixin, VersionMixin):
    """Tenant SaaS subscription lifecycle & optional time-bound admin overrides."""

    __tablename__ = "tenant_subscriptions"
    __table_args__ = mysql_table_args(
        UniqueConstraint("current_tenant_id", name="uq_tenant_subs_one_current"),
        UniqueConstraint("external_subscription_id", name="uq_tenant_subs_ext_sub"),
        CheckConstraint(
            "status IN ('trialing', 'active', 'past_due', 'grace_period', "
            "'expired', 'suspended', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint("billing_provider IN ('manual', 'razorpay')", name="provider_valid"),
        CheckConstraint("plan_version >= 1", name="plan_ver_pos"),
        CheckConstraint(
            "(entitlement_overrides_json IS NULL) OR "
            "(override_reason IS NOT NULL AND override_expires_at IS NOT NULL)",
            name="override_audited",
        ),
        Index("ix_tenant_subs_status_period_end", "status", "current_period_end"),
        Index("ix_tenant_subs_tenant_id", "tenant_id"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    plan_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("subscription_plans.id", ondelete="RESTRICT"),
        nullable=False,
    )
    plan_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="trialing")
    trial_starts_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    trial_ends_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    current_period_start: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    current_period_end: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    grace_ends_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    read_only_ends_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    cancel_at_period_end: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    billing_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    external_customer_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    external_subscription_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    entitlement_overrides_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    override_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    override_expires_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    override_by_admin_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("super_admins.id", ondelete="RESTRICT"),
        nullable=True,
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    current_tenant_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        Computed("CASE WHEN is_current = 1 THEN tenant_id ELSE NULL END", persisted=True),
        nullable=True,
    )


class SubscriptionInvoice(Base, TimestampMixin):
    """SaaS Billing invoice (Platform -> Studio Owner). Strictly separate from `invoices`."""

    __tablename__ = "subscription_invoices"
    __table_args__ = mysql_table_args(
        UniqueConstraint("invoice_number", name="uq_sub_invoices_number"),
        CheckConstraint(
            "status IN ('draft', 'issued', 'paid', 'void', 'refunded')",
            name="status_valid",
        ),
        CheckConstraint(
            "subtotal_minor >= 0 AND discount_minor >= 0 AND taxable_minor >= 0 AND "
            "cgst_minor >= 0 AND sgst_minor >= 0 AND igst_minor >= 0 AND tax_minor >= 0 AND "
            "grand_total_minor >= 0 AND paid_minor >= 0",
            name="amounts_nn",
        ),
        CheckConstraint("discount_minor <= subtotal_minor", name="discount_le_sub"),
        Index("ix_sub_invoices_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    subscription_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenant_subscriptions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    invoice_number: Mapped[str] = mapped_column(String(50), nullable=False)
    fiscal_year: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    taxable_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    cgst_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sgst_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    igst_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    grand_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    paid_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    billing_snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_admin_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("super_admins.id", ondelete="RESTRICT"),
        nullable=True,
    )


class SubscriptionPayment(Base, TimestampMixin):
    """SaaS Billing payment ledger (manual bank transfer & Razorpay-ready webhooks)."""

    __tablename__ = "subscription_payments"
    __table_args__ = mysql_table_args(
        UniqueConstraint("provider_event_id", name="uq_sub_payments_event_id"),
        CheckConstraint("payment_provider IN ('manual', 'razorpay')", name="provider_valid"),
        CheckConstraint(
            "payment_mode IN ('bank_transfer', 'neft', 'imps', 'upi', 'card', "
            "'netbanking', 'refund')",
            name="mode_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'captured', 'failed', 'refunded')",
            name="status_valid",
        ),
        CheckConstraint("amount_minor > 0", name="amount_pos"),
        Index("ix_sub_payments_tenant_status", "tenant_id", "status"),
        Index("ix_sub_payments_sub_invoice", "subscription_invoice_id"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    subscription_invoice_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("subscription_invoices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    subscription_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenant_subscriptions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    payment_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    payment_mode: Mapped[str] = mapped_column(String(30), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    reference_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provider_order_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provider_event_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provider_event_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    recorded_by_admin_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("super_admins.id", ondelete="RESTRICT"),
        nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditLog(Base):
    """Append-only immutable audit log (no updated_at; UPDATE/DELETE revoked in prod)."""

    __tablename__ = "audit_logs"
    __table_args__ = mysql_table_args(
        CheckConstraint(
            "actor_type IN ('STUDIO_OWNER', 'SUPER_ADMIN', 'SYSTEM', 'WEBHOOK')",
            name="actor_type_valid",
        ),
        CheckConstraint("outcome IN ('SUCCESS', 'FAILURE', 'DENIED')", name="outcome_valid"),
        Index("ix_audit_logs_tenant_occurred", "tenant_id", "occurred_at"),
        Index("ix_audit_logs_action_occurred", "action", "occurred_at"),
        Index("ix_audit_logs_resource", "resource_type", "resource_id"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    occurred_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    tenant_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(60), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    before_redacted_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    after_redacted_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)


class RefreshTokenFamily(Base):
    """Single-use rotated HttpOnly refresh token family with reuse breach detection."""

    __tablename__ = "refresh_token_families"
    __table_args__ = mysql_table_args(
        UniqueConstraint("current_token_hash", name="uq_rt_fam_curr_hash"),
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_rt_fam_tenant_user",
        ),
        CheckConstraint(
            "(subject_type = 'STUDIO_OWNER' AND user_id IS NOT NULL "
            "AND tenant_id IS NOT NULL AND super_admin_id IS NULL) OR "
            "(subject_type = 'SUPER_ADMIN' AND super_admin_id IS NOT NULL "
            "AND user_id IS NULL AND tenant_id IS NULL)",
            name="subject_xor",
        ),
        Index("ix_rt_fam_family_id", "family_id"),
        Index("ix_rt_fam_prev_hash", "previous_token_hash"),
        Index("ix_rt_fam_tenant_revoked", "tenant_id", "revoked_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    subject_type: Mapped[str] = mapped_column(String(20), nullable=False)
    user_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    super_admin_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("super_admins.id", ondelete="RESTRICT"),
        nullable=True,
    )
    tenant_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
    )
    family_id: Mapped[str] = mapped_column(UUID_TYPE, nullable=False)
    current_token_hash: Mapped[str] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=False,
    )
    previous_token_hash: Mapped[str | None] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=True,
    )
    rotated_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False)
    absolute_expires_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)


class IdempotencyKey(Base):
    """24-hour idempotency replay ledger for financial & webhook mutations."""

    __tablename__ = "idempotency_keys"
    __table_args__ = mysql_table_args(
        UniqueConstraint(
            "scope",
            "tenant_scope_key",
            "idempotency_key",
            name="uq_idem_scope_tenant_key",
        ),
        Index("ix_idem_expires_at", "expires_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    tenant_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
    )
    tenant_scope_key: Mapped[str] = mapped_column(
        _ASCII_KEY_36,
        Computed("COALESCE(tenant_id, 'PLATFORM')", persisted=True),
        nullable=False,
    )
    scope: Mapped[str] = mapped_column(String(60), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=False,
    )
    response_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_body_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False)


class StudioSignupRequest(Base, TimestampMixin):
    """Approval-gated Studio Owner signup queue (isolated from active tenants/users)."""

    __tablename__ = "studio_signup_requests"
    __table_args__ = mysql_table_args(
        UniqueConstraint("active_email", name="uq_signup_req_active_email"),
        CheckConstraint(
            "requested_plan_code IN ('basic', 'advanced', 'premium')",
            name="plan_valid",
        ),
        CheckConstraint(
            "billing_cycle IN ('monthly', 'yearly')",
            name="billing_cycle_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="status_valid",
        ),
        Index("ix_signup_req_status_created", "status", "created_at"),
        Index("ix_signup_req_email", "email"),
        Index("ix_signup_req_phone", "phone_e164"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    studio_name: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    requested_plan_code: Mapped[str] = mapped_column(String(30), nullable=False, default="basic")
    billing_cycle: Mapped[str] = mapped_column(String(20), nullable=False, default="monthly")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reviewed_by_admin_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("super_admins.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    created_tenant_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
    )
    active_email: Mapped[str | None] = mapped_column(
        String(255),
        Computed(
            "CASE WHEN status IN ('pending', 'approved') THEN email ELSE NULL END",
            persisted=True,
        ),
        nullable=True,
    )


class SupportTicket(Base, TimestampMixin):
    """Studio Owner ↔ Super Admin support desk tickets (control-plane, tenant-indexed)."""

    __tablename__ = "support_tickets"
    __table_args__ = mysql_table_args(
        UniqueConstraint("ticket_number", name="uq_support_tickets_number"),
        CheckConstraint(
            "module_area IN ('dashboard', 'bookings', 'orders', 'invoices', "
            "'payments', 'expenses', 'subscriptions', 'settings', 'other')",
            name="module_area_valid",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="priority_valid",
        ),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'waiting_owner', 'resolved', 'closed')",
            name="status_valid",
        ),
        CheckConstraint(
            "last_reply_by IN ('STUDIO_OWNER', 'SUPER_ADMIN')",
            name="last_reply_by_valid",
        ),
        Index("ix_support_tickets_tenant_status", "tenant_id", "status"),
        Index("ix_support_tickets_status_priority", "status", "priority"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    ticket_number: Mapped[str] = mapped_column(String(40), nullable=False)
    tenant_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assigned_admin_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("super_admins.id", ondelete="SET NULL"),
        nullable=True,
    )
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    module_area: Mapped[str] = mapped_column(String(40), nullable=False, default="other")
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    last_reply_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)
    last_reply_by: Mapped[str] = mapped_column(String(20), nullable=False, default="STUDIO_OWNER")
    closed_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)


class SupportTicketMessage(Base):
    """Append-only message thread for a SupportTicket."""

    __tablename__ = "support_ticket_messages"
    __table_args__ = mysql_table_args(
        CheckConstraint(
            "sender_type IN ('STUDIO_OWNER', 'SUPER_ADMIN')",
            name="sender_type_valid",
        ),
        Index("ix_support_ticket_msgs_ticket_created", "ticket_id", "created_at"),
        Index("ix_support_ticket_msgs_tenant", "tenant_id"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    ticket_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("support_tickets.id", ondelete="CASCADE"),
        nullable=False,
    )
    tenant_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sender_type: Mapped[str] = mapped_column(String(20), nullable=False)
    sender_id: Mapped[str] = mapped_column(UUID_TYPE, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)


# ------------------------------------------------------------------------------
# Public Landing Page RAG Chatbot (Control-Plane — Zero Tenant Data)
# ------------------------------------------------------------------------------


class ChatbotKnowledgeDoc(Base, TimestampMixin):
    """Curated & approved public product knowledge documents for RAG retrieval."""

    __tablename__ = "chatbot_knowledge_docs"
    __table_args__ = mysql_table_args(
        UniqueConstraint("content_hash", name="uq_chatbot_docs_content_hash"),
        CheckConstraint(
            "category IN ('product', 'pricing', 'gst_fy', 'onboarding', 'security', 'faq')",
            name="category_valid",
        ),
        CheckConstraint(
            "source_type IN ('docs', 'manual', 'learned_qa')",
            name="source_type_valid",
        ),
        CheckConstraint("version >= 1", name="version_pos"),
        Index("ix_chatbot_docs_cat_active", "category", "is_active"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="docs")
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class ChatbotChunk(Base):
    """Indexed text chunk & vector embedding belonging to a ChatbotKnowledgeDoc."""

    __tablename__ = "chatbot_chunks"
    __table_args__ = mysql_table_args(
        UniqueConstraint("doc_id", "chunk_index", name="uq_chatbot_chunks_doc_idx"),
        CheckConstraint("chunk_index >= 0", name="chunk_index_nn"),
        CheckConstraint("token_count >= 0", name="token_count_nn"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    doc_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("chatbot_knowledge_docs.id", ondelete="CASCADE"),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedding_json: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)


class ChatbotSession(Base):
    """Anonymous public landing page visitor chat session (hashed token only)."""

    __tablename__ = "chatbot_sessions"
    __table_args__ = mysql_table_args(
        CheckConstraint(
            "opened_via IN ('auto_15s_popup', 'icon_click')",
            name="opened_via_valid",
        ),
        CheckConstraint(
            "locale IN ('en', 'hi', 'mr')",
            name="locale_valid",
        ),
        Index("ix_chatbot_sessions_visitor_hash", "visitor_token_hash"),
        Index("ix_chatbot_sessions_last_seen", "last_seen_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    visitor_token_hash: Mapped[str] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=False,
    )
    started_page: Mapped[str] = mapped_column(String(120), nullable=False, default="/")
    opened_via: Mapped[str] = mapped_column(String(30), nullable=False, default="icon_click")
    locale: Mapped[str] = mapped_column(String(10), nullable=False, default="en")
    created_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)


class ChatbotMessage(Base):
    """Chat message history for an anonymous public visitor session."""

    __tablename__ = "chatbot_messages"
    __table_args__ = mysql_table_args(
        CheckConstraint("role IN ('user', 'assistant')", name="role_valid"),
        CheckConstraint(
            "(confidence_score IS NULL) OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="confidence_range",
        ),
        CheckConstraint(
            "(helpful_vote IS NULL) OR (helpful_vote IN ('up', 'down'))",
            name="helpful_vote_valid",
        ),
        Index("ix_chatbot_msgs_session_created", "session_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        UUID_TYPE,
        ForeignKey("chatbot_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    citations_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    helpful_vote: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)


class ChatbotLearningQueue(Base):
    """Deduplicated queue of novel/low-confidence or positively-voted Q&As pending review."""

    __tablename__ = "chatbot_learning_queue"
    __table_args__ = mysql_table_args(
        UniqueConstraint("normalized_hash", name="uq_chatbot_learning_norm_hash"),
        CheckConstraint(
            "status IN ('pending_review', 'approved', 'rejected')",
            name="status_valid",
        ),
        CheckConstraint("asked_count >= 1", name="asked_count_pos"),
        Index("ix_chatbot_learning_status_count", "status", "asked_count"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    question_text: Mapped[str] = mapped_column(String(600), nullable=False)
    normalized_hash: Mapped[str] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=False,
    )
    draft_answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    asked_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_review")
    promoted_doc_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("chatbot_knowledge_docs.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_by_admin_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("super_admins.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)


# ------------------------------------------------------------------------------
# Security Hardening: 3-Strike Lockout & Admin Security Alerts
# ------------------------------------------------------------------------------


class LoginLockout(Base, TimestampMixin):
    """Atomic per-(audience, principal_hash, ip_hash) brute-force lockout ledger."""

    __tablename__ = "login_lockouts"
    __table_args__ = mysql_table_args(
        UniqueConstraint(
            "audience",
            "principal_hash",
            "ip_hash",
            name="uq_login_lockouts_key",
        ),
        CheckConstraint(
            "audience IN ('STUDIO_OWNER', 'SUPER_ADMIN')",
            name="audience_valid",
        ),
        CheckConstraint("failed_attempts >= 0", name="failed_attempts_nn"),
        CheckConstraint("lockout_count >= 0", name="lockout_count_nn"),
        Index("ix_login_lockouts_locked_until", "locked_until"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    audience: Mapped[str] = mapped_column(String(20), nullable=False)
    principal_hash: Mapped[str] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=False,
    )
    ip_hash: Mapped[str] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=False,
    )
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lockout_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    last_failed_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)


class SecurityAlert(Base, TimestampMixin):
    """Admin Panel security notifications (lockouts, token reuse, spoofing, rate spikes)."""

    __tablename__ = "security_alerts"
    __table_args__ = mysql_table_args(
        CheckConstraint(
            "alert_type IN ('login_lockout', 'token_reuse', 'spoofing_attempt', 'rate_limit_spike')",
            name="alert_type_valid",
        ),
        CheckConstraint(
            "severity IN ('medium', 'high', 'critical')",
            name="severity_valid",
        ),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved')",
            name="status_valid",
        ),
        CheckConstraint(
            "(audience IS NULL) OR (audience IN ('STUDIO_OWNER', 'SUPER_ADMIN', 'PUBLIC'))",
            name="audience_valid",
        ),
        Index("ix_security_alerts_status_created", "status", "created_at"),
        Index("ix_security_alerts_type_status", "alert_type", "status"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    alert_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="high")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    audience: Mapped[str | None] = mapped_column(String(20), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    tenant_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
    )
    principal_hash: Mapped[str | None] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=True,
    )
    ip_hash: Mapped[str | None] = mapped_column(
        mysql.CHAR(64, charset="ascii", collation="ascii_bin"),
        nullable=True,
    )
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    details_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    acknowledged_by_admin_id: Mapped[str | None] = mapped_column(
        UUID_TYPE,
        ForeignKey("super_admins.id", ondelete="SET NULL"),
        nullable=True,
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
