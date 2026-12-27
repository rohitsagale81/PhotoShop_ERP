"""Centralized tiered rate-limiting middleware (Redis-ready + in-memory fallback)."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.core.exceptions import build_error_envelope
from app.core.rate_limiter import rate_limiter
from app.core.security_alerts import emit_security_alert_safe


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


class TieredRateLimitMiddleware(BaseHTTPMiddleware):
    """Enforce strict per-route-tier rate limits before handlers hit MySQL or WeasyPrint."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        if not settings.RATE_LIMIT_ENABLED or request.method == "OPTIONS":
            return await call_next(request)

        path = request.url.path
        prefix = settings.API_V1_PREFIX
        if not path.startswith(prefix) or path == f"{prefix}/health":
            return await call_next(request)

        ip = _client_ip(request)
        claims = getattr(request.state, "auth", None)
        req_id = getattr(request.state, "request_id", None)

        bucket: str
        limit: int
        window_seconds = 60
        audience = "PUBLIC"

        # 1. Public Auth Endpoints (tightest protection against stuffing/scraping)
        if path in {f"{prefix}/auth/login", f"{prefix}/admin/auth/login"} and request.method == "POST":
            bucket = f"auth_login:{path}:{ip}"
            limit = settings.AUTH_LOGIN_RATE_LIMIT_PER_MIN
            audience = "SUPER_ADMIN" if "/admin/" in path else "STUDIO_OWNER"
        elif path == f"{prefix}/auth/register" and request.method == "POST":
            bucket = f"auth_register:{ip}"
            limit = settings.AUTH_REGISTER_RATE_LIMIT_PER_MIN
            audience = "STUDIO_OWNER"
        elif path in {f"{prefix}/auth/refresh", f"{prefix}/admin/auth/refresh"} and request.method == "POST":
            bucket = f"auth_refresh:{path}:{ip}"
            limit = settings.AUTH_REFRESH_RATE_LIMIT_PER_MIN
            audience = "SUPER_ADMIN" if "/admin/" in path else "STUDIO_OWNER"
        # 2. Heavy Export / PDF Endpoints
        elif (
            path.endswith("/pdf")
            or path.endswith("/export")
            or path.startswith(f"{prefix}/invoices/") and path.endswith("/print")
        ):
            principal_key = f"t:{claims.tid}" if claims and claims.tid else f"ip:{ip}"
            bucket = f"heavy_export:{principal_key}"
            limit = settings.EXPORT_PDF_RATE_LIMIT_PER_MIN
            audience = claims.role if claims else "PUBLIC"
        # 3. Public chatbot endpoints handle their own dedicated burst + daily session caps.
        elif path.startswith(f"{prefix}/public/chat"):
            return await call_next(request)
        # 4. General authenticated tenant / admin API ceiling
        else:
            subject_key = (
                f"t:{claims.tid}"
                if claims and claims.tid
                else (f"a:{claims.sub}" if claims else f"ip:{ip}")
            )
            bucket = f"api:{subject_key}"
            limit = settings.TENANT_API_RATE_LIMIT_PER_MIN
            audience = claims.role if claims else "PUBLIC"

        decision = rate_limiter.check(
            bucket,
            limit=limit,
            window_seconds=window_seconds,
            redis_url=settings.REDIS_URL,
        )
        if not decision.allowed:
            if rate_limiter.record_violation_and_should_alert(
                f"spike:{bucket}",
                threshold=settings.RATE_LIMIT_SPIKE_ALERT_THRESHOLD,
            ):
                emit_security_alert_safe(
                    alert_type="rate_limit_spike",
                    severity="medium",
                    summary=f"Rate-limit spike detected on {path} (limit {limit}/min)",
                    audience=audience,
                    actor_id=claims.sub if claims else None,
                    tenant_id=claims.tid if claims else None,
                    ip_address=ip,
                    details={"path": path, "limitPerMin": limit},
                )
            return JSONResponse(
                status_code=429,
                content=build_error_envelope(
                    "RATE_LIMITED",
                    "Too many requests. Please try again later.",
                    req_id,
                ),
                headers={
                    "Retry-After": str(decision.retry_after),
                    "X-Request-Id": req_id or "",
                },
            )

        response = await call_next(request)
        response.headers.setdefault("X-RateLimit-Remaining", str(decision.remaining))
        return response
