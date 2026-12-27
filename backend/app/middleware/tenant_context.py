"""Tenant context middleware extracting EdDSA JWT claims safely per request."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.core.exceptions import AppError, build_error_envelope
from app.core.security import decode_access_token
from app.db.session import current_tenant_id_var


def _expected_audience_for_path(path: str) -> str:
    """Strictly separate JWT audience between /api/v1/admin/* and studio routes."""
    settings = get_settings()
    admin_prefix = f"{settings.API_V1_PREFIX}/admin"
    if path == admin_prefix or path.startswith(f"{admin_prefix}/"):
        return settings.JWT_AUDIENCE_ADMIN
    return settings.JWT_AUDIENCE_STUDIO


class TenantContextMiddleware(BaseHTTPMiddleware):
    """Parse Bearer JWT (if present), bind `request.state.auth` & ContextVar, always reset.

    - Never reads `tenant_id` from client headers, query params, or request bodies.
    - Rejects malformed/wrong-audience Bearer tokens immediately with standard JSON 401.
    - Routes without a Bearer token pass through; protected endpoints enforce auth via
      FastAPI dependencies (`deps.py`) — deny by default!
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.auth = None
        token_ctx = None

        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            raw_token = auth_header[7:].strip()
            expected_aud = _expected_audience_for_path(request.url.path)
            try:
                claims = decode_access_token(raw_token, expected_audience=expected_aud)
            except AppError as exc:
                req_id = getattr(request.state, "request_id", None)
                return JSONResponse(
                    status_code=exc.status_code,
                    content=build_error_envelope(exc.code, exc.message, req_id, exc.details),
                )

            request.state.auth = claims
            if claims.role == "STUDIO_OWNER" and claims.tid:
                token_ctx = current_tenant_id_var.set(claims.tid)

        try:
            return await call_next(request)
        finally:
            if token_ctx is not None:
                current_tenant_id_var.reset(token_ctx)
