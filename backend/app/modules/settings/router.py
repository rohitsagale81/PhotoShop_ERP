"""Studio settings routes (/api/v1/settings/* — read-only allowed in grace_period)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.core.deps import (
    StudioPrincipal,
    build_studio_owner_guard,
    get_client_ip,
    get_current_studio_owner,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.settings import service
from app.modules.settings.schemas import (
    ImageUploadMetadataRequest,
    StudioSettingsUpdateRequest,
)
from app.modules.subscriptions.guards import require_feature

settings_router = APIRouter(prefix="/settings", tags=["Studio Settings"])

_read_owner_dep = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@settings_router.get("")
def get_settings_route(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner_dep),
) -> dict:
    """Get studio profile, GST/tax, FY prefixes, UPI info, payment labels, and logo metadata."""
    data = service.get_studio_settings(principal.tenant_id)
    return build_success_envelope(data, request)


@settings_router.patch("")
def update_settings_route(
    payload: StudioSettingsUpdateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    """Update studio settings (requires writable subscription — blocked in grace_period)."""
    data = service.update_studio_settings(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@settings_router.post("/logo")
def upload_logo_metadata(
    payload: ImageUploadMetadataRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    """Validate & save studio logo metadata (NO SVG; requires custom_branding + writable sub)."""
    require_feature(principal.subscription, "custom_branding")
    data = service.register_branding_asset_metadata(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        asset_kind="logo",
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@settings_router.post("/upi-qr")
def upload_upi_qr_metadata(
    payload: ImageUploadMetadataRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    """Validate & save UPI QR image metadata (NO SVG; requires custom_branding + writable sub)."""
    require_feature(principal.subscription, "custom_branding")
    data = service.register_branding_asset_metadata(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        asset_kind="upi_qr",
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)
