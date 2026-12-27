"""FastAPI application factory & middleware wiring for PhotoStudio ERP."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import get_settings
from app.core.exceptions import (
    build_error_envelope,
    build_success_envelope,
    register_exception_handlers,
)
from app.db.session import get_engine
from app.middleware.rate_limit import TieredRateLimitMiddleware
from app.middleware.request_context import RequestIDMiddleware, SecurityHeadersMiddleware
from app.middleware.tenant_context import TenantContextMiddleware
from app.modules.audit.router import audit_router
from app.modules.auth.router import admin_auth_router, studio_auth_router
from app.modules.bookings.router import bookings_router
from app.modules.chatbot.router import admin_chatbot_router, public_chat_router
from app.modules.customers.router import customers_router
from app.modules.expenses.router import expenses_router
from app.modules.invoices.router import invoices_router
from app.modules.orders.router import orders_router
from app.modules.payments.router import payments_router
from app.modules.reports.router import reports_router
from app.modules.security_alerts.router import admin_alerts_router
from app.modules.services.router import services_router
from app.modules.settings.router import settings_router
from app.modules.subscriptions.router import subscriptions_router
from app.modules.super_admin.router import super_admin_router
from app.modules.support.router import admin_support_router, studio_support_router


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def create_app() -> FastAPI:
    """Create and validate the FastAPI application (fails fast on bad env/keys)."""
    settings = get_settings()
    _configure_logging(settings.LOG_LEVEL)

    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        docs_url="/docs" if settings.APP_DEBUG else None,
        redoc_url="/redoc" if settings.APP_DEBUG else None,
        openapi_url="/openapi.json" if settings.APP_DEBUG else None,
    )

    register_exception_handlers(app)

    # Middleware runs LIFO (last registered = outermost):
    #   RequestID -> CORS -> SecurityHeaders -> TenantContext -> TieredRateLimit -> Router
    app.add_middleware(TieredRateLimitMiddleware)
    app.add_middleware(TenantContextMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            settings.CSRF_HEADER_NAME,
            settings.CSRF_TOKEN_HEADER_NAME,
            "Idempotency-Key",
            "X-Request-Id",
        ],
        expose_headers=["X-Request-Id"],
    )
    app.add_middleware(RequestIDMiddleware)

    def _health_response(request: Request) -> JSONResponse:
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            req_id = getattr(request.state, "request_id", None)
            return JSONResponse(
                status_code=503,
                content=build_error_envelope(
                    "DATABASE_UNAVAILABLE",
                    "Database health check failed.",
                    req_id,
                ),
            )
        return JSONResponse(
            status_code=200,
            content=build_success_envelope(
                {"status": "ok", "database": "ok"},
                request,
            ),
        )

    @app.get("/health", tags=["Health"])
    def health(request: Request) -> JSONResponse:
        return _health_response(request)

    @app.get(f"{settings.API_V1_PREFIX}/health", tags=["Health"])
    def health_v1(request: Request) -> JSONResponse:
        return _health_response(request)

    # Mount MVP routers.
    app.include_router(studio_auth_router, prefix=settings.API_V1_PREFIX)
    app.include_router(admin_auth_router, prefix=settings.API_V1_PREFIX)
    app.include_router(super_admin_router, prefix=settings.API_V1_PREFIX)
    app.include_router(subscriptions_router, prefix=settings.API_V1_PREFIX)
    app.include_router(settings_router, prefix=settings.API_V1_PREFIX)
    app.include_router(customers_router, prefix=settings.API_V1_PREFIX)
    app.include_router(services_router, prefix=settings.API_V1_PREFIX)
    app.include_router(bookings_router, prefix=settings.API_V1_PREFIX)
    app.include_router(orders_router, prefix=settings.API_V1_PREFIX)
    app.include_router(invoices_router, prefix=settings.API_V1_PREFIX)
    app.include_router(payments_router, prefix=settings.API_V1_PREFIX)
    app.include_router(expenses_router, prefix=settings.API_V1_PREFIX)
    app.include_router(studio_support_router, prefix=settings.API_V1_PREFIX)
    app.include_router(admin_support_router, prefix=settings.API_V1_PREFIX)
    app.include_router(reports_router, prefix=settings.API_V1_PREFIX)
    app.include_router(audit_router, prefix=settings.API_V1_PREFIX)
    app.include_router(public_chat_router, prefix=settings.API_V1_PREFIX)
    app.include_router(admin_chatbot_router, prefix=settings.API_V1_PREFIX)
    app.include_router(admin_alerts_router, prefix=settings.API_V1_PREFIX)

    return app


def get_app() -> FastAPI:
    return create_app()


# Uvicorn entrypoint: `uvicorn app.main:app` (lazy-evaluated only when imported after env setup).
app = create_app()
