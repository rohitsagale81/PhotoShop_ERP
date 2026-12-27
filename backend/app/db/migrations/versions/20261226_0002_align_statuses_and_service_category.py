"""Align booking/order status CHECK constraints and add optional service category.

Revision ID: 20261226_0002
Revises: 20261226_0001
Create Date: 2026-12-26 16:45:00+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_0002"
down_revision: Union[str, None] = "20261226_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("services", sa.Column("category", sa.String(80), nullable=True))
    op.create_index("ix_services_tenant_category", "services", ["tenant_id", "category"])

    # MySQL 8.0+ / 9.x requires DROP CHECK + ADD CONSTRAINT to modify a CHECK clause.
    op.execute("ALTER TABLE bookings DROP CHECK ck_bookings_ck_bookings_status_valid")
    op.execute(
        "ALTER TABLE bookings ADD CONSTRAINT ck_bookings_ck_bookings_status_valid "
        "CHECK (status IN ('inquiry', 'pending', 'confirmed', 'rescheduled', "
        "'completed', 'cancelled', 'no_show'))"
    )

    op.execute("ALTER TABLE orders DROP CHECK ck_orders_ck_orders_status_valid")
    op.execute(
        "ALTER TABLE orders ADD CONSTRAINT ck_orders_ck_orders_status_valid "
        "CHECK (status IN ('new', 'pending', 'in_progress', 'ready', 'delivered', 'cancelled'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE orders DROP CHECK ck_orders_ck_orders_status_valid")
    op.execute(
        "ALTER TABLE orders ADD CONSTRAINT ck_orders_ck_orders_status_valid "
        "CHECK (status IN ('pending', 'in_progress', 'ready', 'delivered', 'cancelled'))"
    )

    op.execute("ALTER TABLE bookings DROP CHECK ck_bookings_ck_bookings_status_valid")
    op.execute(
        "ALTER TABLE bookings ADD CONSTRAINT ck_bookings_ck_bookings_status_valid "
        "CHECK (status IN ('inquiry', 'confirmed', 'completed', 'cancelled', 'no_show'))"
    )

    op.drop_index("ix_services_tenant_category", table_name="services")
    op.drop_column("services", "category")
