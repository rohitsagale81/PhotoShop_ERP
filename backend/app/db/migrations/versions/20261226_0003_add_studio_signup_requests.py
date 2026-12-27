"""Add studio_signup_requests table for approval-gated Studio Owner onboarding.

Revision ID: 20261226_0003
Revises: 20261226_0002
Create Date: 2026-12-26 17:55:00+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "20261226_0003"
down_revision: Union[str, None] = "20261226_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = mysql.CHAR(36, charset="ascii", collation="ascii_bin")
_UTC_DT = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    op.create_table(
        "studio_signup_requests",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("studio_name", sa.String(200), nullable=False),
        sa.Column("owner_name", sa.String(150), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone_e164", sa.String(20), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("requested_plan_code", sa.String(30), nullable=False),
        sa.Column("billing_cycle", sa.String(20), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("reviewed_by_admin_id", _UUID, nullable=True),
        sa.Column("reviewed_at", _UTC_DT, nullable=True),
        sa.Column("created_tenant_id", _UUID, nullable=True),
        sa.Column(
            "active_email",
            sa.String(255),
            sa.Computed(
                "CASE WHEN status IN ('pending', 'approved') THEN email ELSE NULL END",
                persisted=True,
            ),
            nullable=True,
        ),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.Column("updated_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_studio_signup_requests"),
        sa.ForeignKeyConstraint(
            ["reviewed_by_admin_id"],
            ["super_admins.id"],
            name="fk_studio_signup_requests_reviewed_by_admin_id_super_admins",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_tenant_id"],
            ["tenants.id"],
            name="fk_studio_signup_requests_created_tenant_id_tenants",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("active_email", name="uq_signup_req_active_email"),
        sa.CheckConstraint(
            "requested_plan_code IN ('basic', 'advanced', 'premium')",
            name="ck_studio_signup_requests_plan_valid",
        ),
        sa.CheckConstraint(
            "billing_cycle IN ('monthly', 'yearly')",
            name="ck_studio_signup_requests_billing_cycle_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_studio_signup_requests_status_valid",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index(
        "ix_signup_req_status_created",
        "studio_signup_requests",
        ["status", "created_at"],
    )
    op.create_index("ix_signup_req_email", "studio_signup_requests", ["email"])
    op.create_index("ix_signup_req_phone", "studio_signup_requests", ["phone_e164"])


def downgrade() -> None:
    op.drop_index("ix_signup_req_phone", table_name="studio_signup_requests")
    op.drop_index("ix_signup_req_email", table_name="studio_signup_requests")
    op.drop_index("ix_signup_req_status_created", table_name="studio_signup_requests")
    op.drop_table("studio_signup_requests")
