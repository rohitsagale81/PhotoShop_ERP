"""Add expenses (tenant-plane), support_tickets/messages (control-plane), and expenses_module seed.

Revision ID: 20261226_0004
Revises: 20261226_0003
Create Date: 2026-12-26 18:25:00+00:00
"""

from __future__ import annotations

import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "20261226_0004"
down_revision: Union[str, None] = "20261226_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = mysql.CHAR(36, charset="ascii", collation="ascii_bin")
_UTC_DT = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    # --- Tenant-plane: expenses ---
    op.create_table(
        "expenses",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("vendor_name", sa.String(150), nullable=True),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("tax_paise", sa.BigInteger(), nullable=False),
        sa.Column("payment_mode", sa.String(20), nullable=False),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column("reference_no", sa.String(120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("receipt_key", sa.String(500), nullable=True),
        sa.Column("receipt_mime_type", sa.String(50), nullable=True),
        sa.Column("receipt_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.Column("updated_at", _UTC_DT, nullable=False),
        sa.Column("archived_at", _UTC_DT, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_expenses"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_expenses_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_expenses_tenant_id_id"),
        sa.CheckConstraint(
            "category IN ('equipment_purchase', 'printing_material', 'frames_albums', "
            "'rent', 'electricity', 'travel', 'internet', 'marketing', 'maintenance', 'other')",
            name="ck_expenses_category_valid",
        ),
        sa.CheckConstraint(
            "payment_mode IN ('cash', 'upi', 'card', 'bank_transfer', 'cheque', 'other')",
            name="ck_expenses_payment_mode_valid",
        ),
        sa.CheckConstraint("amount_paise > 0", name="ck_expenses_amount_pos"),
        sa.CheckConstraint("tax_paise >= 0", name="ck_expenses_tax_nn"),
        sa.CheckConstraint(
            "(receipt_size_bytes IS NULL) OR (receipt_size_bytes >= 0)",
            name="ck_expenses_receipt_size_nn",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index("ix_expenses_tenant_id", "expenses", ["tenant_id"])
    op.create_index("ix_expenses_tenant_date", "expenses", ["tenant_id", "expense_date"])
    op.create_index("ix_expenses_tenant_category", "expenses", ["tenant_id", "category"])

    # --- Control-plane: support_tickets ---
    op.create_table(
        "support_tickets",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("ticket_number", sa.String(40), nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("created_by_user_id", _UUID, nullable=True),
        sa.Column("assigned_admin_id", _UUID, nullable=True),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("module_area", sa.String(40), nullable=False),
        sa.Column("priority", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("last_reply_at", _UTC_DT, nullable=False),
        sa.Column("last_reply_by", sa.String(20), nullable=False),
        sa.Column("closed_at", _UTC_DT, nullable=True),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.Column("updated_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_support_tickets"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_support_tickets_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_support_tickets_created_by_user_id_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_admin_id"],
            ["super_admins.id"],
            name="fk_support_tickets_assigned_admin_id_super_admins",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("ticket_number", name="uq_support_tickets_number"),
        sa.CheckConstraint(
            "module_area IN ('dashboard', 'bookings', 'orders', 'invoices', "
            "'payments', 'expenses', 'subscriptions', 'settings', 'other')",
            name="ck_support_tickets_module_area_valid",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_support_tickets_priority_valid",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'waiting_owner', 'resolved', 'closed')",
            name="ck_support_tickets_status_valid",
        ),
        sa.CheckConstraint(
            "last_reply_by IN ('STUDIO_OWNER', 'SUPER_ADMIN')",
            name="ck_support_tickets_last_reply_by_valid",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index(
        "ix_support_tickets_tenant_status", "support_tickets", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_support_tickets_status_priority", "support_tickets", ["status", "priority"]
    )

    # --- Control-plane: support_ticket_messages ---
    op.create_table(
        "support_ticket_messages",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("ticket_id", _UUID, nullable=False),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("sender_type", sa.String(20), nullable=False),
        sa.Column("sender_id", _UUID, nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_support_ticket_messages"),
        sa.ForeignKeyConstraint(
            ["ticket_id"],
            ["support_tickets.id"],
            name="fk_support_ticket_messages_ticket_id_support_tickets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_support_ticket_messages_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "sender_type IN ('STUDIO_OWNER', 'SUPER_ADMIN')",
            name="ck_support_ticket_messages_sender_type_valid",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index(
        "ix_support_ticket_msgs_ticket_created",
        "support_ticket_messages",
        ["ticket_id", "created_at"],
    )
    op.create_index(
        "ix_support_ticket_msgs_tenant", "support_ticket_messages", ["tenant_id"]
    )

    # --- Seed `expenses_module = true` entitlement on all existing plans ---
    conn = op.get_bind()
    plans = conn.execute(sa.text("SELECT id FROM subscription_plans")).fetchall()
    for (plan_id,) in plans:
        exists = conn.execute(
            sa.text(
                "SELECT 1 FROM plan_entitlements "
                "WHERE plan_id = :pid AND feature_key = 'expenses_module' LIMIT 1"
            ),
            {"pid": plan_id},
        ).fetchone()
        if exists is None:
            conn.execute(
                sa.text(
                    "INSERT INTO plan_entitlements "
                    "(id, plan_id, feature_key, value_type, bool_value, int_value, text_value, created_at, updated_at) "
                    "VALUES (:id, :pid, 'expenses_module', 'boolean', 1, NULL, NULL, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))"
                ),
                {"id": str(uuid.uuid4()), "pid": plan_id},
            )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM plan_entitlements WHERE feature_key = 'expenses_module'"))

    op.drop_index("ix_support_ticket_msgs_tenant", table_name="support_ticket_messages")
    op.drop_index(
        "ix_support_ticket_msgs_ticket_created", table_name="support_ticket_messages"
    )
    op.drop_table("support_ticket_messages")

    op.drop_index("ix_support_tickets_status_priority", table_name="support_tickets")
    op.drop_index("ix_support_tickets_tenant_status", table_name="support_tickets")
    op.drop_table("support_tickets")

    op.drop_index("ix_expenses_tenant_category", table_name="expenses")
    op.drop_index("ix_expenses_tenant_date", table_name="expenses")
    op.drop_index("ix_expenses_tenant_id", table_name="expenses")
    op.drop_table("expenses")
