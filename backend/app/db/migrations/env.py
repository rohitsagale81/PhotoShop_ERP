"""Alembic migration environment configured for MySQL 8.0+ InnoDB & sync SQLAlchemy 2.0."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.db.models  # noqa: F401  (registers all 23 MVP models onto Base.metadata)
from app.db.base import Base
from app.db.session import get_database_url

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _migration_url() -> str:
    """Load MIGRATION_DATABASE_URL dynamically; escape '%' for ConfigParser interpolation."""
    return get_database_url(for_migration=True)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode without creating a DB connection."""
    url = _migration_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode using MIGRATION_DATABASE_URL."""
    connectable = create_engine(
        _migration_url(),
        poolclass=pool.NullPool,
        future=True,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
