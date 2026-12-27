"""Clean sync SQLAlchemy 2.0 session management and fail-closed MySQL tenant guards.

Because MySQL 8.0+ / 9.x does not support PostgreSQL FORCE ROW LEVEL SECURITY, all
database access goes through one of two explicit session factories:
  - `tenant_session(tenant_id)`: normal STUDIO_OWNER / per-tenant worker execution.
  - `control_plane_session(reason=...)`: audited auth, SaaS billing, sweep, or super_admin use.

Bare `SessionLocal()` sets neither context flag, so any ORM/Core query or flush touching a
`TenantScopedMixin` table fails closed with `TenantContextMissingError`.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import Engine, Table, create_engine, event, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import ORMExecuteState, Session, sessionmaker, with_loader_criteria
from sqlalchemy.sql import ClauseElement

from app.db.base import Base, TenantScopedMixin, validate_uuid

# Load backend/.env locally if present (env vars injected by orchestrator always win).
_BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(_BACKEND_DIR / ".env", override=False)

# Request/task-scoped active tenant ID set strictly from verified JWT `tid` claim.
current_tenant_id_var: ContextVar[str | None] = ContextVar("current_tenant_id", default=None)

# Strict MySQL session SQL mode enforced on every pooled connection (UTC + strict checks).
_STRICT_SQL_MODE = (
    "ONLY_FULL_GROUP_BY,STRICT_TRANS_TABLES,NO_ZERO_IN_DATE,"
    "NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION"
)


class TenantContextMissingError(RuntimeError):
    """Raised when a tenant-plane table is accessed without an explicit tenant_id."""


class CrossTenantViolationError(RuntimeError):
    """Raised when code attempts to insert, mutate, or delete across tenant boundaries."""


def get_database_url(*, for_migration: bool = False) -> str:
    """Resolve database URL from environment without embedding hardcoded credentials."""
    env_key = "MIGRATION_DATABASE_URL" if for_migration else "DATABASE_URL"
    url = os.getenv(env_key, "").strip()
    if not url:
        raise RuntimeError(
            f"{env_key} is not set. Copy backend/.env.example to backend/.env and configure MySQL."
        )
    parsed = make_url(url)
    if not parsed.drivername.startswith("mysql"):
        raise RuntimeError(f"{env_key} must use a MySQL SQLAlchemy URL (got {parsed.drivername}).")
    return url


def create_mysql_engine(url: str | None = None, **overrides: Any) -> Engine:
    """Build a pooled sync SQLAlchemy 2.0 engine configured for MySQL 8.0+ InnoDB."""
    db_url = url or get_database_url()
    pool_size = int(os.getenv("DB_POOL_SIZE", "10"))
    max_overflow = int(os.getenv("DB_MAX_OVERFLOW", "20"))
    pool_recycle = int(os.getenv("DB_POOL_RECYCLE_SECONDS", "1800"))
    pool_timeout = int(os.getenv("DB_POOL_TIMEOUT_SECONDS", "10"))
    connect_timeout = int(os.getenv("DB_CONNECT_TIMEOUT_SECONDS", "5"))
    read_timeout = int(os.getenv("DB_READ_TIMEOUT_SECONDS", "15"))
    write_timeout = int(os.getenv("DB_WRITE_TIMEOUT_SECONDS", "15"))

    connect_args = dict(overrides.pop("connect_args", {}))
    parsed = make_url(db_url)
    if "pymysql" in parsed.drivername:
        connect_args.setdefault("connect_timeout", connect_timeout)
        connect_args.setdefault("read_timeout", read_timeout)
        connect_args.setdefault("write_timeout", write_timeout)

    engine = create_engine(
        db_url,
        pool_pre_ping=True,
        pool_size=overrides.pop("pool_size", pool_size),
        max_overflow=overrides.pop("max_overflow", max_overflow),
        pool_recycle=overrides.pop("pool_recycle", pool_recycle),
        pool_timeout=overrides.pop("pool_timeout", pool_timeout),
        connect_args=connect_args,
        future=True,
        **overrides,
    )

    @event.listens_for(engine, "connect")
    def _configure_mysql_connection(dbapi_conn: Any, _connection_record: Any) -> None:
        cursor = dbapi_conn.cursor()
        try:
            cursor.execute("SET time_zone = '+00:00'")
            cursor.execute(f"SET SESSION sql_mode = '{_STRICT_SQL_MODE}'")
        finally:
            cursor.close()

    return engine


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Lazily initialize the process-wide runtime MySQL engine."""
    global _engine
    if _engine is None:
        _engine = create_mysql_engine()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Lazily initialize the process-wide sync Session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _session_factory


def _tenant_table_names() -> frozenset[str]:
    """Return table names mapped to `TenantScopedMixin` subclasses."""
    names: set[str] = set()
    for mapper in Base.registry.mappers:
        if issubclass(mapper.class_, TenantScopedMixin):
            names.add(mapper.local_table.name)
    return frozenset(names)


def _extract_tenant_tables_from_state(orm_state: ORMExecuteState) -> list[Table]:
    """Identify any tenant-scoped tables referenced by an ORM or Core statement."""
    tenant_names = _tenant_table_names()
    found: dict[str, Table] = {}

    for mapper in orm_state.all_mappers:
        if issubclass(mapper.class_, TenantScopedMixin):
            tbl = mapper.local_table
            found[tbl.name] = tbl

    stmt: ClauseElement = orm_state.statement
    target_table = getattr(stmt, "table", None)
    if isinstance(target_table, Table) and target_table.name in tenant_names:
        found[target_table.name] = target_table

    get_froms = getattr(stmt, "get_final_froms", None)
    if callable(get_froms):
        for from_clause in get_froms():
            name = getattr(from_clause, "name", None)
            if isinstance(from_clause, Table) and name in tenant_names:
                found[name] = from_clause

    return list(found.values())


def _resolve_active_tenant_id(session: Session) -> str | None:
    """Resolve active tenant_id from session info first, then ContextVar."""
    sid = session.info.get("tenant_id")
    if sid:
        return str(sid)
    return current_tenant_id_var.get()


@event.listens_for(Session, "do_orm_execute")
def _enforce_tenant_on_execute(orm_state: ORMExecuteState) -> None:
    """Fail-closed read & bulk-write guard on every `Session.execute(...)` call."""
    session = orm_state.session
    if session.info.get("allow_cross_tenant") is True:
        return

    # Raw text SQL is rejected inside tenant sessions unless explicitly audited/scoped.
    if not orm_state.is_orm_statement and orm_state.statement.__class__.__name__ == "TextClause":
        if session.info.get("allow_scoped_raw_sql") is not True:
            raise TenantContextMissingError(
                "Raw text() SQL is disallowed on guarded tenant sessions; "
                "use typed ORM queries or audited control_plane_session()."
            )
        return

    tenant_tables = _extract_tenant_tables_from_state(orm_state)
    if not tenant_tables:
        return

    tenant_id = _resolve_active_tenant_id(session)
    if not tenant_id:
        table_list = ", ".join(sorted(t.name for t in tenant_tables))
        raise TenantContextMissingError(
            f"Refused query on tenant-scoped table(s) [{table_list}] without tenant_id context."
        )

    if orm_state.is_select:
        stmt = orm_state.statement.options(
            with_loader_criteria(
                TenantScopedMixin,
                lambda cls: cls.tenant_id == tenant_id,
                include_aliases=True,
            )
        )
        # Also apply explicit WHERE for Core select(Table) queries lacking an ORM mapper.
        if not orm_state.all_mappers:
            for tbl in tenant_tables:
                stmt = stmt.where(tbl.c.tenant_id == tenant_id)
        orm_state.statement = stmt
    elif orm_state.is_update or orm_state.is_delete:
        stmt = orm_state.statement
        for tbl in tenant_tables:
            stmt = stmt.where(tbl.c.tenant_id == tenant_id)
        orm_state.statement = stmt
    elif orm_state.is_insert:
        raise CrossTenantViolationError(
            "Core INSERT on tenant-scoped tables is blocked in tenant_session; "
            "use ORM session.add() so before_flush verifies tenant_id."
        )


# Optional post-commit invalidation hooks invoked when a tenant_session writes rows.
_TENANT_WRITE_HOOKS: list[Callable[[str], None]] = []


def register_tenant_write_hook(hook: Callable[[str], None]) -> None:
    """Register a callback `(tenant_id) -> None` triggered after a committed tenant write."""
    if hook not in _TENANT_WRITE_HOOKS:
        _TENANT_WRITE_HOOKS.append(hook)


@event.listens_for(Session, "before_flush")
def _enforce_tenant_on_flush(session: Session, _flush_context: Any, _instances: Any) -> None:
    """Stamp new rows, reject mismatched tenant_id, and forbid tenant_id mutation on flush."""
    allow_cross_tenant = session.info.get("allow_cross_tenant") is True
    tenant_id = _resolve_active_tenant_id(session)
    if not allow_cross_tenant and (session.new or session.dirty or session.deleted):
        session.info["had_tenant_writes"] = True

    for obj in session.new:
        if not isinstance(obj, TenantScopedMixin):
            continue
        if allow_cross_tenant:
            if not obj.tenant_id:
                raise TenantContextMissingError(
                    f"Cannot insert {type(obj).__name__} with empty tenant_id."
                )
            continue
        if not tenant_id:
            raise TenantContextMissingError(
                f"Cannot insert {type(obj).__name__} without active tenant_id context."
            )
        if obj.tenant_id is None:
            obj.tenant_id = tenant_id
        elif str(obj.tenant_id) != tenant_id:
            raise CrossTenantViolationError(
                f"Blocked cross-tenant INSERT on {type(obj).__name__} "
                f"(row tenant_id={obj.tenant_id}, active tenant_id={tenant_id})."
            )

    for obj in session.dirty:
        if not isinstance(obj, TenantScopedMixin):
            continue
        history = inspect(obj).attrs.tenant_id.history
        if history.has_changes():
            raise CrossTenantViolationError(
                f"Mutating tenant_id on {type(obj).__name__} is strictly forbidden."
            )
        if allow_cross_tenant:
            continue
        if not tenant_id:
            raise TenantContextMissingError(
                f"Cannot update {type(obj).__name__} without active tenant_id context."
            )
        if str(obj.tenant_id) != tenant_id:
            raise CrossTenantViolationError(
                f"Blocked cross-tenant UPDATE on {type(obj).__name__} "
                f"(row tenant_id={obj.tenant_id}, active tenant_id={tenant_id})."
            )

    for obj in session.deleted:
        if not isinstance(obj, TenantScopedMixin):
            continue
        if allow_cross_tenant:
            continue
        if not tenant_id:
            raise TenantContextMissingError(
                f"Cannot delete {type(obj).__name__} without active tenant_id context."
            )
        if str(obj.tenant_id) != tenant_id:
            raise CrossTenantViolationError(
                f"Blocked cross-tenant DELETE on {type(obj).__name__} "
                f"(row tenant_id={obj.tenant_id}, active tenant_id={tenant_id})."
            )


@contextmanager
def tenant_session(
    tenant_id: str,
    *,
    session_factory: sessionmaker[Session] | None = None,
    auto_commit: bool = True,
) -> Iterator[Session]:
    """Open a guarded tenant-scoped DB session bound to a single validated tenant UUID."""
    normalized_tid = validate_uuid(tenant_id)
    factory = session_factory or get_session_factory()
    token = current_tenant_id_var.set(normalized_tid)
    session = factory()
    session.info["tenant_id"] = normalized_tid
    session.info["allow_cross_tenant"] = False
    try:
        yield session
        if auto_commit:
            session.commit()
            if session.info.get("had_tenant_writes") and _TENANT_WRITE_HOOKS:
                for hook in _TENANT_WRITE_HOOKS:
                    hook(normalized_tid)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        current_tenant_id_var.reset(token)


@contextmanager
def control_plane_session(
    *,
    reason: str,
    session_factory: sessionmaker[Session] | None = None,
    auto_commit: bool = True,
) -> Iterator[Session]:
    """Open an explicit control-plane session bypassing tenant ORM filters.

    RESTRICTED USE ONLY: auth lookups, atomic onboarding, SaaS billing webhooks,
    scheduled subscription sweeps, super_admin control-plane reads/writes, and tests.
    Never call inside tenant studio CRUD endpoints.
    """
    if not reason or len(reason.strip()) < 5:
        raise ValueError("control_plane_session requires an explicit audit reason (>= 5 chars).")
    factory = session_factory or get_session_factory()
    session = factory()
    session.info["allow_cross_tenant"] = True
    session.info["control_plane_reason"] = reason.strip()
    try:
        yield session
        if auto_commit:
            session.commit()
            if session.info.get("had_tenant_writes") and _TENANT_WRITE_HOOKS:
                for hook in _TENANT_WRITE_HOOKS:
                    hook(normalized_tid)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
