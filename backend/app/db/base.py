"""SQLAlchemy 2.0 declarative base, MySQL 8.0+ types, and tenant-isolation mixins."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import ForeignKey, Integer, MetaData, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

# Deterministic constraint naming convention for Alembic autogenerate & MySQL DDL.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# Fixed-width ASCII binary-collated canonical UUID string (36 bytes, exact case match).
# Must match identically across every PK and FK column in InnoDB.
UUID_TYPE = mysql.CHAR(36, charset="ascii", collation="ascii_bin")

# MySQL DATETIME(6) storing UTC timestamps with microsecond precision.
UTC_DATETIME = mysql.DATETIME(fsp=6)

# Default InnoDB table options for every MVP table.
MYSQL_TABLE_OPTS: dict[str, str] = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


def new_uuid() -> str:
    """Return a canonical lowercase UUIDv4 string (Python 3.12+ compatible)."""
    return str(uuid.uuid4())


def validate_uuid(value: str) -> str:
    """Validate and return a normalized canonical lowercase UUID string."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("tenant_id must be a non-empty canonical UUID string.")
    parsed = uuid.UUID(value.strip())
    return str(parsed)


def utcnow() -> datetime:
    """Return current UTC timestamp as naive datetime for MySQL DATETIME(6) storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def mysql_table_args(*constraints_or_indexes: Any) -> tuple[Any, ...]:
    """Attach standard InnoDB utf8mb4_unicode_ci options to a table's __table_args__."""
    return (*constraints_or_indexes, dict(MYSQL_TABLE_OPTS))


class Base(DeclarativeBase):
    """Shared declarative base for all control-plane and tenant-plane models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class TimestampMixin:
    """UTC created_at / updated_at columns using DATETIME(6)."""

    created_at: Mapped[datetime] = mapped_column(
        UTC_DATETIME,
        nullable=False,
        default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTC_DATETIME,
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )


class SoftDeleteMixin:
    """Soft-delete column for mutable non-financial masters (never issued invoices/payments)."""

    archived_at: Mapped[datetime | None] = mapped_column(
        UTC_DATETIME,
        nullable=True,
    )


class VersionMixin:
    """Integer optimistic concurrency lock version incremented on mutable updates."""

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )


class TenantScopedMixin:
    """Marker and base column for every tenant-plane table.

    MySQL 8.0+ has no native FORCE ROW LEVEL SECURITY. Every subclass is enforced by:
      1. SQLAlchemy `do_orm_execute` read / bulk-write guards (`app/db/session.py`).
      2. SQLAlchemy `before_flush` write & immutability guards (`app/db/session.py`).
      3. Composite `(tenant_id, id)` UNIQUE key + composite InnoDB foreign keys.
    """

    @declared_attr
    def tenant_id(cls) -> Mapped[str]:  # noqa: N805
        return mapped_column(
            UUID_TYPE,
            ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )

    @classmethod
    def composite_pk_unique(cls, table_name: str) -> UniqueConstraint:
        """Build `uq_<table>_tenant_id_id` required as a composite FK parent target."""
        return UniqueConstraint(
            "tenant_id",
            "id",
            name=f"uq_{table_name}_tenant_id_id",
        )
