"""Cryptography primitives: Argon2id passwords, EdDSA Ed25519 JWT, refresh tokens, CSRF."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthenticatedError

RoleLiteral = Literal["STUDIO_OWNER", "SUPER_ADMIN"]

# Dummy Argon2id hash generated on startup so unknown-email login stays roughly constant-time.
_DUMMY_HASH_PLACEHOLDER: str | None = None


def _build_hasher(settings: Settings | None = None) -> PasswordHasher:
    cfg = settings or get_settings()
    return PasswordHasher(
        time_cost=cfg.ARGON2_TIME_COST,
        memory_cost=cfg.ARGON2_MEMORY_COST_KIB,
        parallelism=cfg.ARGON2_PARALLELISM,
    )


def hash_password(plain_password: str, settings: Settings | None = None) -> str:
    """Hash a password using Argon2id."""
    if not plain_password or len(plain_password) > 128:
        raise ValueError("Password length must be between 1 and 128 characters.")
    return _build_hasher(settings).hash(plain_password)


def verify_password(
    plain_password: str,
    password_hash: str,
    settings: Settings | None = None,
) -> tuple[bool, str | None]:
    """Verify Argon2id password; returns (is_valid, upgraded_hash_if_needed)."""
    if not plain_password or len(plain_password) > 128:
        return False, None
    hasher = _build_hasher(settings)
    try:
        valid = hasher.verify(password_hash, plain_password)
        if valid and hasher.check_needs_rehash(password_hash):
            return True, hasher.hash(plain_password)
        return valid, None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False, None


def verify_dummy_password(settings: Settings | None = None) -> None:
    """Consume equivalent Argon2id CPU time when user email does not exist."""
    global _DUMMY_HASH_PLACEHOLDER
    if _DUMMY_HASH_PLACEHOLDER is None:
        _DUMMY_HASH_PLACEHOLDER = _build_hasher(settings).hash(secrets.token_urlsafe(24))
    verify_password("invalid-dummy-attempt", _DUMMY_HASH_PLACEHOLDER, settings)


def generate_opaque_token(num_bytes: int = 32) -> str:
    """Generate a cryptographically random URL-safe opaque token (default 256-bit)."""
    return secrets.token_urlsafe(num_bytes)


def hash_opaque_token(token: str) -> str:
    """Return lowercase hex SHA-256 digest of an opaque refresh token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    """Constant-time string comparison for CSRF tokens and signatures."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _load_ed25519_private_key(settings: Settings) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(
        settings.JWT_PRIVATE_KEY_PEM.encode("utf-8"), password=None
    )
    if not isinstance(key, Ed25519PrivateKey):
        raise RuntimeError("Configured JWT private key is not Ed25519.")
    return key


def _load_ed25519_public_key(settings: Settings) -> Ed25519PublicKey:
    key = serialization.load_pem_public_key(settings.JWT_PUBLIC_KEY_PEM.encode("utf-8"))
    if not isinstance(key, Ed25519PublicKey):
        raise RuntimeError("Configured JWT public key is not Ed25519.")
    return key


@dataclass(frozen=True)
class TokenClaims:
    """Verified minimal JWT claims extracted by auth middleware/dependencies."""

    sub: str
    role: RoleLiteral
    aud: str
    tid: str | None
    sid: str
    jti: str
    ver: int
    exp: int
    iat: int


def create_access_token(
    *,
    subject_id: str,
    role: RoleLiteral,
    session_family_id: str,
    token_version: int,
    tenant_id: str | None = None,
    settings: Settings | None = None,
) -> str:
    """Sign a short-lived asymmetric EdDSA (Ed25519) JWT access token.

    Strictly separates `aud`:
      - STUDIO_OWNER -> `settings.JWT_AUDIENCE_STUDIO` (requires `tenant_id`)
      - SUPER_ADMIN  -> `settings.JWT_AUDIENCE_ADMIN` (`tenant_id` MUST be None)
    """
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)

    if role == "STUDIO_OWNER":
        if not tenant_id:
            raise ValueError("STUDIO_OWNER access tokens require a tenant_id.")
        audience = cfg.JWT_AUDIENCE_STUDIO
        ttl = timedelta(minutes=cfg.ACCESS_TOKEN_TTL_MINUTES)
    elif role == "SUPER_ADMIN":
        if tenant_id is not None:
            raise ValueError("SUPER_ADMIN access tokens must not contain a tenant_id.")
        audience = cfg.JWT_AUDIENCE_ADMIN
        ttl = timedelta(minutes=cfg.ADMIN_ACCESS_TOKEN_TTL_MINUTES)
    else:
        raise ValueError(f"Unsupported role '{role}'.")

    payload: dict[str, object] = {
        "iss": cfg.JWT_ISSUER,
        "aud": audience,
        "sub": str(subject_id),
        "role": role,
        "sid": str(session_family_id),
        "jti": str(uuid.uuid4()),
        "ver": int(token_version),
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
    }
    if role == "STUDIO_OWNER":
        payload["tid"] = str(tenant_id)

    private_key = _load_ed25519_private_key(cfg)
    return jwt.encode(
        payload,
        private_key,
        algorithm="EdDSA",
        headers={"kid": cfg.JWT_KEY_ID, "typ": "JWT"},
    )


def decode_access_token(
    token: str,
    *,
    expected_audience: str,
    settings: Settings | None = None,
) -> TokenClaims:
    """Verify EdDSA signature, `iss`, `aud`, `exp`, and structural role invariants."""
    cfg = settings or get_settings()
    public_key = _load_ed25519_public_key(cfg)
    try:
        # Strict algorithm allowlist blocks alg:none and HS/RS confusion attacks.
        payload = jwt.decode(
            token,
            public_key,
            algorithms=["EdDSA"],
            audience=expected_audience,
            issuer=cfg.JWT_ISSUER,
            options={
                "require": ["iss", "aud", "sub", "role", "sid", "jti", "ver", "iat", "exp"],
            },
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthenticatedError("Access token expired.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthenticatedError("Invalid access token.", code="UNAUTHENTICATED") from exc

    role = payload.get("role")
    tid = payload.get("tid")

    if expected_audience == cfg.JWT_AUDIENCE_STUDIO:
        if role != "STUDIO_OWNER" or not tid:
            raise UnauthenticatedError("Invalid studio token claims.")
    elif expected_audience == cfg.JWT_AUDIENCE_ADMIN:
        if role != "SUPER_ADMIN" or tid is not None:
            raise UnauthenticatedError("Invalid admin token claims.")
    else:
        raise UnauthenticatedError("Invalid token audience.")

    return TokenClaims(
        sub=str(payload["sub"]),
        role=role,
        aud=str(payload["aud"]),
        tid=str(tid) if tid is not None else None,
        sid=str(payload["sid"]),
        jti=str(payload["jti"]),
        ver=int(payload["ver"]),
        exp=int(payload["exp"]),
        iat=int(payload["iat"]),
    )
