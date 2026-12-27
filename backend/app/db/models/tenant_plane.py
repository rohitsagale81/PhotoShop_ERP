"""Tenant-plane SQLAlchemy 2.0 models (12 tables — MySQL 8.0+ InnoDB).

Every model inherits `TenantScopedMixin`, declares `UNIQUE(tenant_id, id)`, and uses
composite `(tenant_id, <ref>_id)` InnoDB foreign keys (`ON DELETE RESTRICT`) so cross-tenant
linking is physically impossible even in raw SQL.

MVP-only: zero Projects, Quotations, Expenses, Employees, Inventory, Multi-Branch,
Marketing/Leads, AI, Shopify, or Customer-portal login columns.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    DECIMAL,
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    UTC_DATETIME,
    UUID_TYPE,
    Base,
    SoftDeleteMixin,
    TenantScopedMixin,
    TimestampMixin,
    VersionMixin,
    mysql_table_args,
    new_uuid,
    utcnow,
)


class TenantSetting(Base, TenantScopedMixin, TimestampMixin, VersionMixin):
    """Per-studio profile, India GST/FY tax defaults, prefixes, UPI QR, & print prefs."""

    __tablename__ = "tenant_settings"
    __table_args__ = mysql_table_args(
        UniqueConstraint("tenant_id", name="uq_tenant_settings_tenant"),
        TenantScopedMixin.composite_pk_unique("tenant_settings"),
        CheckConstraint("fy_start_month BETWEEN 1 AND 12", name="fy_month_range"),
        CheckConstraint(
            "default_print_format IN ('a4', 'thermal80', 'thermal58')",
            name="print_fmt_valid",
        ),
        CheckConstraint(
            "(logo_size_bytes IS NULL) OR (logo_size_bytes >= 0)",
            name="logo_size_nn",
        ),
        CheckConstraint(
            "(upi_qr_size_bytes IS NULL) OR (upi_qr_size_bytes >= 0)",
            name="qr_size_nn",
        ),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    studio_legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    studio_display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line1: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line2: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state_code: Mapped[str | None] = mapped_column(String(4), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False, default="IN")
    gst_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tax_label: Mapped[str] = mapped_column(String(20), nullable=False, default="GST")
    tax_inclusive_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    fy_start_month: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    invoice_prefix: Mapped[str] = mapped_column(String(20), nullable=False, default="INV")
    credit_note_prefix: Mapped[str] = mapped_column(String(20), nullable=False, default="CN")
    receipt_prefix: Mapped[str] = mapped_column(String(20), nullable=False, default="RCPT")
    booking_prefix: Mapped[str] = mapped_column(String(20), nullable=False, default="BKG")
    order_prefix: Mapped[str] = mapped_column(String(20), nullable=False, default="ORD")
    default_print_format: Mapped[str] = mapped_column(String(20), nullable=False, default="a4")
    invoice_terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    invoice_footer_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    thermal_footer_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    bank_account_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    bank_account_masked: Mapped[str | None] = mapped_column(String(40), nullable=True)
    bank_ifsc: Mapped[str | None] = mapped_column(String(20), nullable=True)
    upi_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    logo_object_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    logo_mime_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    logo_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    upi_qr_object_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    upi_qr_mime_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    upi_qr_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class DocumentSequence(Base, TenantScopedMixin, TimestampMixin):
    """Per-tenant April-March FY sequence row locked via `SELECT ... FOR UPDATE`."""

    __tablename__ = "document_sequences"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("document_sequences"),
        UniqueConstraint(
            "tenant_id",
            "doc_type",
            "fiscal_year",
            name="uq_doc_seq_tenant_type_fy",
        ),
        CheckConstraint(
            "doc_type IN ('invoice', 'credit_note', 'receipt', 'booking', 'order')",
            name="doc_type_valid",
        ),
        CheckConstraint("next_value >= 1", name="next_val_pos"),
        CheckConstraint("padding_width BETWEEN 1 AND 8", name="pad_width_range"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    doc_type: Mapped[str] = mapped_column(String(20), nullable=False)
    series_prefix: Mapped[str] = mapped_column(String(20), nullable=False)
    fiscal_year: Mapped[str] = mapped_column(String(10), nullable=False)
    next_value: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)
    padding_width: Mapped[int] = mapped_column(Integer, nullable=False, default=4)


class UsageCounter(Base, TenantScopedMixin):
    """Atomic per-tenant usage meter locked via `SELECT ... FOR UPDATE` on quota writes."""

    __tablename__ = "usage_counters"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("usage_counters"),
        UniqueConstraint(
            "tenant_id",
            "metric_key",
            "period_key",
            name="uq_usage_tenant_metric_period",
        ),
        CheckConstraint("current_value >= 0", name="value_nn"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    metric_key: Mapped[str] = mapped_column(String(60), nullable=False)
    period_key: Mapped[str] = mapped_column(String(16), nullable=False)
    current_value: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        UTC_DATETIME, nullable=False, default=utcnow, onupdate=utcnow
    )


class Customer(Base, TenantScopedMixin, TimestampMixin, SoftDeleteMixin, VersionMixin):
    """CRM-lite customer directory (strictly NO customer login credentials in MVP)."""

    __tablename__ = "customers"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("customers"),
        Index("ix_customers_tenant_name", "tenant_id", "full_name"),
        Index("ix_customers_tenant_phone", "tenant_id", "phone_e164"),
        Index("ix_customers_tenant_email", "tenant_id", "email"),
        Index("ix_customers_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True)
    alt_phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line1: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line2: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state_code: Mapped[str | None] = mapped_column(String(4), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_note: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Service(Base, TenantScopedMixin, TimestampMixin, SoftDeleteMixin, VersionMixin):
    """Photography services, shoot packages, and print products (NO inventory stock)."""

    __tablename__ = "services"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("services"),
        CheckConstraint("item_type IN ('service', 'package', 'product')", name="item_type_valid"),
        CheckConstraint("default_price_minor >= 0", name="price_nn"),
        CheckConstraint("tax_rate_bps >= 0 AND tax_rate_bps <= 10000", name="tax_bps_range"),
        CheckConstraint(
            "default_duration_min IS NULL OR default_duration_min > 0",
            name="duration_pos",
        ),
        Index("ix_services_tenant_type_active", "tenant_id", "item_type", "is_active"),
        Index("ix_services_tenant_category", "tenant_id", "category"),
        Index("ix_services_tenant_name", "tenant_id", "name"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    item_type: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    unit_label: Mapped[str] = mapped_column(String(30), nullable=False, default="unit")
    hsn_sac_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tax_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    default_duration_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )


class Booking(Base, TenantScopedMixin, TimestampMixin, SoftDeleteMixin, VersionMixin):
    """Scheduled shoot / event reservations."""

    __tablename__ = "bookings"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("bookings"),
        UniqueConstraint("tenant_id", "booking_number", name="uq_bookings_tenant_num"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_bookings_tenant_customer",
        ),
        CheckConstraint(
            "status IN ('inquiry', 'pending', 'confirmed', 'rescheduled', "
            "'completed', 'cancelled', 'no_show')",
            name="status_valid",
        ),
        CheckConstraint("event_end_at > event_start_at", name="event_window_valid"),
        CheckConstraint("estimated_total_minor >= 0", name="est_total_nn"),
        Index("ix_bookings_tenant_start", "tenant_id", "event_start_at"),
        Index("ix_bookings_tenant_status", "tenant_id", "status"),
        Index("ix_bookings_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    booking_number: Mapped[str] = mapped_column(String(50), nullable=False)
    customer_id: Mapped[str] = mapped_column(UUID_TYPE, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    event_start_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False)
    event_end_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False)
    venue: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="inquiry")
    estimated_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reschedule_history_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, nullable=True
    )
    cancellation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class BookingItem(Base, TenantScopedMixin, TimestampMixin):
    """Service / package line items attached to a booking."""

    __tablename__ = "booking_items"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("booking_items"),
        ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["bookings.tenant_id", "bookings.id"],
            ondelete="RESTRICT",
            name="fk_booking_items_tenant_bkg",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "service_id"],
            ["services.tenant_id", "services.id"],
            ondelete="RESTRICT",
            name="fk_booking_items_tenant_svc",
        ),
        CheckConstraint("quantity > 0", name="qty_pos"),
        CheckConstraint("unit_price_minor >= 0 AND discount_minor >= 0", name="price_nn"),
        CheckConstraint("line_total_minor >= 0", name="line_total_nn"),
        CheckConstraint("tax_rate_bps >= 0 AND tax_rate_bps <= 10000", name="tax_bps_range"),
        Index("ix_booking_items_tenant_bkg", "tenant_id", "booking_id"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    booking_id: Mapped[str] = mapped_column(UUID_TYPE, nullable=False)
    service_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    item_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    hsn_sac_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(DECIMAL(12, 3), nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tax_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    line_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Order(Base, TenantScopedMixin, TimestampMixin, SoftDeleteMixin, VersionMixin):
    """Post-shoot / print / album deliverable workflow (optional link to booking)."""

    __tablename__ = "orders"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("orders"),
        UniqueConstraint("tenant_id", "order_number", name="uq_orders_tenant_num"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_orders_tenant_customer",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["bookings.tenant_id", "bookings.id"],
            ondelete="RESTRICT",
            name="fk_orders_tenant_booking",
        ),
        CheckConstraint(
            "status IN ('new', 'pending', 'in_progress', 'ready', 'delivered', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint("estimated_total_minor >= 0", name="est_total_nn"),
        Index("ix_orders_tenant_status_due", "tenant_id", "status", "due_date"),
        Index("ix_orders_tenant_booking", "tenant_id", "booking_id"),
        Index("ix_orders_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    order_number: Mapped[str] = mapped_column(String(50), nullable=False)
    customer_id: Mapped[str] = mapped_column(UUID_TYPE, nullable=False)
    booking_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    estimated_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class OrderItem(Base, TenantScopedMixin, TimestampMixin):
    """Line items on a production/print order."""

    __tablename__ = "order_items"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("order_items"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            ondelete="RESTRICT",
            name="fk_order_items_tenant_order",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "service_id"],
            ["services.tenant_id", "services.id"],
            ondelete="RESTRICT",
            name="fk_order_items_tenant_svc",
        ),
        CheckConstraint("quantity > 0", name="qty_pos"),
        CheckConstraint("unit_price_minor >= 0 AND discount_minor >= 0", name="price_nn"),
        CheckConstraint("line_total_minor >= 0", name="line_total_nn"),
        CheckConstraint("tax_rate_bps >= 0 AND tax_rate_bps <= 10000", name="tax_bps_range"),
        Index("ix_order_items_tenant_order", "tenant_id", "order_id"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    order_id: Mapped[str] = mapped_column(UUID_TYPE, nullable=False)
    service_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    item_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    hsn_sac_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(DECIMAL(12, 3), nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tax_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    line_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Invoice(Base, TenantScopedMixin, TimestampMixin, VersionMixin):
    """Studio Billing invoice & credit note (Owner -> Customer). No soft-delete on issued rows."""

    __tablename__ = "invoices"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("invoices"),
        UniqueConstraint("tenant_id", "invoice_number", name="uq_invoices_tenant_num"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_invoices_tenant_customer",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["bookings.tenant_id", "bookings.id"],
            ondelete="RESTRICT",
            name="fk_invoices_tenant_booking",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            ondelete="RESTRICT",
            name="fk_invoices_tenant_order",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "original_invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_invoices_tenant_orig_inv",
        ),
        CheckConstraint(
            "invoice_type IN ('tax_invoice', 'bill_of_supply', 'receipt', 'credit_note')",
            name="type_valid",
        ),
        CheckConstraint(
            "status IN ('draft', 'issued', 'partially_paid', 'paid', 'void')",
            name="status_valid",
        ),
        CheckConstraint(
            "subtotal_minor >= 0 AND line_discount_minor >= 0 AND "
            "invoice_discount_minor >= 0 AND taxable_minor >= 0 AND "
            "cgst_minor >= 0 AND sgst_minor >= 0 AND igst_minor >= 0 AND tax_minor >= 0 AND "
            "grand_total_minor >= 0 AND paid_minor >= 0 AND credited_minor >= 0 AND "
            "balance_due_minor >= 0 AND print_count >= 0",
            name="amounts_nn",
        ),
        CheckConstraint(
            "round_off_minor >= -99 AND round_off_minor <= 99",
            name="round_off_bounds",
        ),
        CheckConstraint(
            "(status = 'draft') OR (invoice_number IS NOT NULL AND issued_at IS NOT NULL)",
            name="issued_requires_num",
        ),
        Index("ix_invoices_tenant_status_due", "tenant_id", "status", "due_date"),
        Index("ix_invoices_tenant_customer", "tenant_id", "customer_id"),
        Index("ix_invoices_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    invoice_type: Mapped[str] = mapped_column(String(25), nullable=False, default="tax_invoice")
    original_invoice_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    invoice_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    fiscal_year: Mapped[str | None] = mapped_column(String(10), nullable=True)
    customer_id: Mapped[str] = mapped_column(UUID_TYPE, nullable=False)
    booking_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    order_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    tax_inclusive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    place_of_supply_state_code: Mapped[str | None] = mapped_column(String(4), nullable=True)
    is_inter_state: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    line_discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    invoice_discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    taxable_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    cgst_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sgst_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    igst_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    round_off_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    grand_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    paid_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    credited_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    balance_due_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(UTC_DATETIME, nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    print_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    terms_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    print_snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class InvoiceItem(Base, TenantScopedMixin, TimestampMixin):
    """Frozen line items belonging to a studio invoice or credit note."""

    __tablename__ = "invoice_items"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("invoice_items"),
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_inv_items_tenant_inv",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "service_id"],
            ["services.tenant_id", "services.id"],
            ondelete="RESTRICT",
            name="fk_inv_items_tenant_svc",
        ),
        CheckConstraint("quantity > 0", name="qty_pos"),
        CheckConstraint(
            "unit_price_minor >= 0 AND subtotal_minor >= 0 AND discount_minor >= 0 AND "
            "taxable_minor >= 0 AND cgst_minor >= 0 AND sgst_minor >= 0 AND "
            "igst_minor >= 0 AND tax_minor >= 0 AND line_total_minor >= 0",
            name="amounts_nn",
        ),
        CheckConstraint("tax_rate_bps >= 0 AND tax_rate_bps <= 10000", name="tax_bps_range"),
        Index("ix_inv_items_tenant_inv", "tenant_id", "invoice_id"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    invoice_id: Mapped[str] = mapped_column(UUID_TYPE, nullable=False)
    service_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    item_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit_label: Mapped[str] = mapped_column(String(30), nullable=False, default="unit")
    hsn_sac_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(DECIMAL(12, 3), nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    taxable_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tax_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cgst_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sgst_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    igst_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    line_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Payment(Base, TenantScopedMixin, TimestampMixin):
    """Studio Billing customer payment ledger (strictly separate from SaaS payments)."""

    __tablename__ = "payments"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("payments"),
        UniqueConstraint("tenant_id", "receipt_number", name="uq_payments_tenant_rcpt"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_customer",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_invoice",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["bookings.tenant_id", "bookings.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_booking",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_order",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reverses_payment_id"],
            ["payments.tenant_id", "payments.id"],
            ondelete="RESTRICT",
            name="fk_payments_tenant_reversal",
        ),
        CheckConstraint(
            "payment_type IN ('payment', 'advance', 'refund', 'reversal')",
            name="type_valid",
        ),
        CheckConstraint(
            "mode IN ('cash', 'upi', 'card', 'bank_transfer', 'cheque', 'other')",
            name="mode_valid",
        ),
        CheckConstraint("amount_minor > 0", name="amount_pos"),
        CheckConstraint(
            "(payment_type NOT IN ('refund', 'reversal')) OR (reason IS NOT NULL)",
            name="refund_requires_reason",
        ),
        Index("ix_payments_tenant_received", "tenant_id", "received_at"),
        Index("ix_payments_tenant_invoice", "tenant_id", "invoice_id"),
        Index("ix_payments_tenant_customer", "tenant_id", "customer_id"),
        Index("ix_payments_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    receipt_number: Mapped[str] = mapped_column(String(50), nullable=False)
    customer_id: Mapped[str] = mapped_column(UUID_TYPE, nullable=False)
    invoice_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    booking_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    order_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    reverses_payment_id: Mapped[str | None] = mapped_column(UUID_TYPE, nullable=True)
    payment_type: Mapped[str] = mapped_column(String(20), nullable=False, default="payment")
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    reference_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    received_at: Mapped[datetime] = mapped_column(UTC_DATETIME, nullable=False, default=utcnow)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Expense(Base, TenantScopedMixin, TimestampMixin, SoftDeleteMixin, VersionMixin):
    """Studio operating & capital expenses (strictly tenant-scoped)."""

    __tablename__ = "expenses"
    __table_args__ = mysql_table_args(
        TenantScopedMixin.composite_pk_unique("expenses"),
        CheckConstraint(
            "category IN ('equipment_purchase', 'printing_material', 'frames_albums', "
            "'rent', 'electricity', 'travel', 'internet', 'marketing', 'maintenance', 'other')",
            name="category_valid",
        ),
        CheckConstraint(
            "payment_mode IN ('cash', 'upi', 'card', 'bank_transfer', 'cheque', 'other')",
            name="payment_mode_valid",
        ),
        CheckConstraint("amount_paise > 0", name="amount_pos"),
        CheckConstraint("tax_paise >= 0", name="tax_nn"),
        CheckConstraint(
            "(receipt_size_bytes IS NULL) OR (receipt_size_bytes >= 0)",
            name="receipt_size_nn",
        ),
        Index("ix_expenses_tenant_date", "tenant_id", "expense_date"),
        Index("ix_expenses_tenant_category", "tenant_id", "category"),
        Index("ix_expenses_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUID_TYPE, primary_key=True, default=new_uuid)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    vendor_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tax_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    payment_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    expense_date: Mapped[date] = mapped_column(Date, nullable=False)
    reference_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    receipt_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    receipt_mime_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    receipt_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
