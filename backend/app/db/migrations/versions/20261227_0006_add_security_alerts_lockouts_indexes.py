"""Add login_lockouts, security_alerts, and high-concurrency composite tenant indexes.

Revision ID: 20261227_0006
Revises: 20261227_0005
Create Date: 2026-12-27 21:32:00+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "20261227_0006"
down_revision: Union[str, None] = "20261227_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = mysql.CHAR(36, charset="ascii", collation="ascii_bin")
_HASH64 = mysql.CHAR(64, charset="ascii", collation="ascii_bin")
_UTC_DT = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    op.create_table(
        "login_lockouts",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("audience", sa.String(20), nullable=False),
        sa.Column("principal_hash", _HASH64, nullable=False),
        sa.Column("ip_hash", _HASH64, nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column("lockout_count", sa.Integer(), nullable=False),
        sa.Column("locked_until", _UTC_DT, nullable=True),
        sa.Column("last_failed_at", _UTC_DT, nullable=True),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.Column("updated_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_login_lockouts"),
        sa.UniqueConstraint(
            "audience", "principal_hash", "ip_hash", name="uq_login_lockouts_key"
        ),
        sa.CheckConstraint(
            "audience IN ('STUDIO_OWNER', 'SUPER_ADMIN')",
            name="ck_login_lockouts_audience_valid",
        ),
        sa.CheckConstraint("failed_attempts >= 0", name="ck_login_lockouts_failed_attempts_nn"),
        sa.CheckConstraint("lockout_count >= 0", name="ck_login_lockouts_lockout_count_nn"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index("ix_login_lockouts_locked_until", "login_lockouts", ["locked_until"])

    op.create_table(
        "security_alerts",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("alert_type", sa.String(40), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("audience", sa.String(20), nullable=True),
        sa.Column("actor_id", _UUID, nullable=True),
        sa.Column("tenant_id", _UUID, nullable=True),
        sa.Column("principal_hash", _HASH64, nullable=True),
        sa.Column("ip_hash", _HASH64, nullable=True),
        sa.Column("summary", sa.String(300), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=True),
        sa.Column("acknowledged_by_admin_id", _UUID, nullable=True),
        sa.Column("acknowledged_at", _UTC_DT, nullable=True),
        sa.Column("resolved_at", _UTC_DT, nullable=True),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.Column("updated_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_security_alerts"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_security_alerts_tenant_id_tenants",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["acknowledged_by_admin_id"],
            ["super_admins.id"],
            name="fk_security_alerts_acknowledged_by_admin_id_super_admins",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "alert_type IN ('login_lockout', 'token_reuse', 'spoofing_attempt', 'rate_limit_spike')",
            name="ck_security_alerts_alert_type_valid",
        ),
        sa.CheckConstraint(
            "severity IN ('medium', 'high', 'critical')",
            name="ck_security_alerts_severity_valid",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved')",
            name="ck_security_alerts_status_valid",
        ),
        sa.CheckConstraint(
            "(audience IS NULL) OR (audience IN ('STUDIO_OWNER', 'SUPER_ADMIN', 'PUBLIC'))",
            name="ck_security_alerts_audience_valid",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index(
        "ix_security_alerts_status_created", "security_alerts", ["status", "created_at"]
    )
    op.create_index(
        "ix_security_alerts_type_status", "security_alerts", ["alert_type", "status"]
    )

    # Composite (tenant_id, created_at) indexes for high-concurrency pagination & dashboard feeds.
    op.create_index("ix_customers_tenant_created", "customers", ["tenant_id", "created_at"])
    op.create_index("ix_bookings_tenant_created", "bookings", ["tenant_id", "created_at"])
    op.create_index("ix_orders_tenant_created", "orders", ["tenant_id", "created_at"])
    op.create_index("ix_invoices_tenant_created", "invoices", ["tenant_id", "created_at"])
    op.create_index("ix_payments_tenant_created", "payments", ["tenant_id", "created_at"])
    op.create_index("ix_expenses_tenant_created", "expenses", ["tenant_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_expenses_tenant_created", table_name="expenses")
    op.drop_index("ix_payments_tenant_created", table_name="payments")
    op.drop_index("ix_invoices_tenant_created", table_name="invoices")
    op.drop_index("ix_orders_tenant_created", table_name="orders")
    op.drop_index("ix_bookings_tenant_created", table_name="bookings")
    op.drop_index("ix_customers_tenant_created", table_name="customers")
    op.drop_index("ix_security_alerts_type_status", table_name="security_alerts")
    op.drop_index("ix_security_alerts_status_created", table_name="security_alerts")
    op.drop_table("security_alerts")
    op.drop_index("ix_login_lockouts_locked_until", table_name="login_lockouts")
    op.drop_table("login_lockouts")
