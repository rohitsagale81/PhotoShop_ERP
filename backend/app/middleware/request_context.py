"""Request-ID correlation, structured access logging, and HTTP security headers."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings
from app.db.session import current_tenant_id_var

logger = logging.getLogger("photostudio.access")
_SAFE_REQ_ID_RE = re.compile(r"^[A-Za-z0-9_\-:.]{1,80}$")


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Assign a correlation `X-Request-Id` to every request and emit structured JSON logs."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("X-Request-Id", "").strip()
        request_id = incoming if _SAFE_REQ_ID_RE.match(incoming) else f"req_{uuid.uuid4().hex}"
        request.state.request_id = request_id
        started = time.perf_counter()

        response = await call_next(request)
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-Id"] = request_id

        logger.info(
            json.dumps(
                {
                    "requestId": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "latencyMs": latency_ms,
                    "tenantId": current_tenant_id_var.get(),
                }
            )
        )
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline OWASP security headers and disable caching on sensitive API routes."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        response = await call_next(request)

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )
        response.headers.setdefault(
            "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")

        if settings.APP_ENV in {"staging", "production"}:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains; preload"
            )

        if request.url.path.startswith(f"{settings.API_V1_PREFIX}/auth") or request.url.path.startswith(
            f"{settings.API_V1_PREFIX}/admin"
        ):
            response.headers["Cache-Control"] = "no-store"

        return response
