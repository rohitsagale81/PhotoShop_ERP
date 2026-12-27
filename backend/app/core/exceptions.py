"""Domain exceptions and centralized FastAPI JSON error envelope handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger("photostudio.api")


def build_success_envelope(
    data: Any,
    request: Request | None = None,
    *,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build standard API success JSON envelope."""
    envelope_meta: dict[str, Any] = {}
    if request is not None:
        envelope_meta["requestId"] = getattr(request.state, "request_id", None)
    if meta:
        envelope_meta.update(meta)
    return {"success": True, "data": data, "meta": envelope_meta}


def build_error_envelope(
    code: str,
    message: str,
    request_id: str | None = None,
    details: dict[str, Any] | list[Any] | None = None,
) -> dict[str, Any]:
    """Build standard API error JSON envelope (never leaks SQL or tracebacks)."""
    payload: dict[str, Any] = {
        "code": code,
        "message": message,
        "requestId": request_id,
    }
    if details is not None:
        payload["details"] = details
    return {"success": False, "error": payload}


class AppError(Exception):
    """Base structured exception serialized directly to the standard error envelope."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | list[Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


class ValidationAppError(AppError):
    def __init__(self, message: str = "Invalid request payload.", details: Any = None) -> None:
        super().__init__(
            status_code=400,
            code="VALIDATION_ERROR",
            message=message,
            details=details,
        )


class UnauthenticatedError(AppError):
    def __init__(
        self,
        message: str = "Authentication required.",
        *,
        code: str = "UNAUTHENTICATED",
    ) -> None:
        super().__init__(status_code=401, code=code, message=message)


class ForbiddenError(AppError):
    def __init__(
        self,
        message: str = "You do not have permission to perform this action.",
        *,
        code: str = "FORBIDDEN",
        details: Any = None,
    ) -> None:
        super().__init__(status_code=403, code=code, message=message, details=details)


class EntitlementNotInPlanError(AppError):
    def __init__(
        self,
        feature_key: str,
        message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=403,
            code="ENTITLEMENT_NOT_IN_PLAN",
            message=message or f"Feature '{feature_key}' is not included in your current plan.",
            details={"featureKey": feature_key, **(details or {})},
        )


class QuotaExceededError(AppError):
    def __init__(
        self,
        *,
        metric_key: str,
        limit: int,
        used: int,
        period_key: str,
        message: str | None = None,
    ) -> None:
        super().__init__(
            status_code=403,
            code="QUOTA_EXCEEDED",
            message=message or f"Plan quota exceeded for '{metric_key}' ({used}/{limit}).",
            details={
                "metricKey": metric_key,
                "limit": limit,
                "used": used,
                "periodKey": period_key,
                "upgradePath": "/billing/plans",
            },
        )


class SubscriptionReadOnlyError(AppError):
    def __init__(
        self,
        status: str,
        message: str | None = None,
    ) -> None:
        super().__init__(
            status_code=403,
            code="SUBSCRIPTION_READ_ONLY",
            message=message
            or "Your subscription is in read-only grace period. Renew to create or edit records.",
            details={"subscriptionStatus": status, "upgradePath": "/billing/plans"},
        )


class SubscriptionInactiveError(AppError):
    def __init__(self, status: str, message: str | None = None) -> None:
        super().__init__(
            status_code=403,
            code="SUBSCRIPTION_INACTIVE",
            message=message
            or f"Your subscription is '{status}'. Please renew to restore workspace access.",
            details={"subscriptionStatus": status, "upgradePath": "/billing/plans"},
        )


class TenantSuspendedError(AppError):
    def __init__(self, message: str = "This studio account is suspended.") -> None:
        super().__init__(
            status_code=403,
            code="TENANT_SUSPENDED",
            message=message,
        )


class RegistrationPendingError(AppError):
    def __init__(
        self,
        message: str = "Your account is awaiting approval by the Platform Owner.",
    ) -> None:
        super().__init__(
            status_code=403,
            code="REGISTRATION_PENDING",
            message=message,
        )


class RegistrationRejectedError(AppError):
    def __init__(self, reason: str | None = None) -> None:
        msg = (
            f"Your registration request was rejected: {reason}"
            if reason
            else "Your registration request was rejected by the Platform Owner."
        )
        super().__init__(
            status_code=403,
            code="REGISTRATION_REJECTED",
            message=msg,
            details={"reason": reason} if reason else None,
        )


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found.") -> None:
        super().__init__(status_code=404, code="RESOURCE_NOT_FOUND", message=message)


class ConflictError(AppError):
    def __init__(self, message: str = "Resource conflict.", *, code: str = "CONFLICT") -> None:
        super().__init__(status_code=409, code=code, message=message)


class BusinessRuleError(AppError):
    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            status_code=422,
            code="BUSINESS_RULE_VIOLATION",
            message=message,
            details=details,
        )


class RateLimitError(AppError):
    def __init__(self, retry_after: int = 60) -> None:
        super().__init__(
            status_code=429,
            code="RATE_LIMITED",
            message="Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


class AccountLockedError(AppError):
    def __init__(self, retry_after: int = 900) -> None:
        super().__init__(
            status_code=423,
            code="ACCOUNT_TEMPORARILY_LOCKED",
            message=(
                "Too many failed sign-in attempts. This sign-in is temporarily locked "
                "for security. Please try again later."
            ),
            details={"retryAfterSeconds": int(retry_after)},
            headers={"Retry-After": str(int(retry_after))},
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Register unified JSON error envelope handlers on the FastAPI app."""

    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_envelope(exc.code, exc.message, req_id, exc.details),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        issues = [
            {
                "field": ".".join(str(loc) for loc in err.get("loc", ())),
                "issue": err.get("msg", "Invalid value"),
                "type": err.get("type", "value_error"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=400,
            content=build_error_envelope(
                "VALIDATION_ERROR",
                "Request validation failed.",
                req_id,
                issues,
            ),
        )

    @app.exception_handler(HTTPException)
    async def _handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        code_map = {
            401: "UNAUTHENTICATED",
            403: "FORBIDDEN",
            404: "RESOURCE_NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            429: "RATE_LIMITED",
        }
        code = code_map.get(exc.status_code, "HTTP_ERROR")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_envelope(code, message, req_id),
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        logger.exception("Unhandled exception [request_id=%s]: %s", req_id, exc.__class__.__name__)
        return JSONResponse(
            status_code=500,
            content=build_error_envelope(
                "INTERNAL_ERROR",
                "An unexpected error occurred.",
                req_id,
            ),
        )
