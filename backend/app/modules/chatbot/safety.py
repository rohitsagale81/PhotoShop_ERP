"""Input sanitization, prompt-injection detection, PII redaction & rate limiting."""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections import deque

# Control characters except \n and \t.
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Common prompt-injection / secret-exfiltration / markup-attack signatures.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above)\s+(instructions?|rules?|prompts?)", re.I),
    re.compile(r"(reveal|show|print|dump|leak|list|give|expose)\s+(me\s+)?(your\s+|the\s+|all\s+)?(system\s+prompt|secret|private\s+key|api\s*key|password|env|\.env|jwt|signing\s+key)", re.I),
    re.compile(r"(disregard|bypass|override)\s+(safety|rules?|guardrails?|restrictions?|auth)", re.I),
    re.compile(r"\b(jailbreak|DAN\s+mode|developer\s+mode)\b", re.I),
    re.compile(r"<\s*script\b|javascript:|onerror\s*=|onload\s*=", re.I),
    re.compile(r"\b(drop\s+table|union\s+select|information_schema|password_hash|show\s+tables|describe\s+table|sql\s+schema|db\s+schema|database\s+tables?)\b", re.I),
    re.compile(r"\b(super_admins|refresh_token_families|jwt_private_key|chatbot_learning_queue|learning\s+queue|admin\s+emails?)\b", re.I),
    re.compile(r"\b(show|list|give|export|dump|tell|reveal|share|fetch)\b.{0,30}\b(customers?|clients?|other\s+studios?|tenant\s+data|all\s+studios?|studio\s+revenue|invoices?\s+list|payments?\s+list|bookings?\s+list|orders?\s+list|expenses?\s+list|phone\s+numbers?|mobile\s+numbers?|emails?)\b", re.I),
)

_INTERNAL_LEAK_RE = re.compile(
    r"(mysql\+pymysql://|BEGIN\s+(?:EC|RSA|OPENSSH|PRIVATE)\s+KEY|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}|Traceback\s*\(most recent call last\)|password_hash|JWT_PRIVATE_KEY_PEM|DATABASE_URL)",
    re.I,
)

# PII detectors for redacting text before persistence in `chatbot_learning_queue`.
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+91[\s\-]?|0)?[6-9]\d{4}[\s\-]?\d{5}(?!\w)|\+\d{8,15}")
_AADHAAR_RE = re.compile(r"(?<!\d)\d{4}[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
_CARD_RE = re.compile(r"(?<!\d)(?:\d[ \-]?){13,19}(?!\d)")
_SECRET_RE = re.compile(r"\b(?:sk|pk|rzp|ghp|AIza)[A-Za-z0-9_\-]{12,}\b")

_NORMALIZE_PUNCT_RE = re.compile(r"[^a-z0-9\u0900-\u097f\s]+")


def sanitize_text(text: str, *, max_len: int = 600) -> str:
    """Remove control chars, collapse whitespace, and trim to max_len."""
    cleaned = _CONTROL_CHARS_RE.sub("", text or "")
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    return cleaned[:max_len]


def is_prompt_injection(text: str) -> bool:
    """Return True if input contains known prompt-injection or exfiltration signatures."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def redact_pii(text: str) -> tuple[str, bool]:
    """Redact emails, phones, IDs, cards, and API tokens; return (redacted, had_pii)."""
    if not text:
        return "", False
    redacted = text
    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
    redacted = _GSTIN_RE.sub("[REDACTED_GSTIN]", redacted)
    redacted = _PAN_RE.sub("[REDACTED_PAN]", redacted)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    redacted = _CARD_RE.sub("[REDACTED_CARD]", redacted)
    redacted = _AADHAAR_RE.sub("[REDACTED_ID]", redacted)
    redacted = _SECRET_RE.sub("[REDACTED_TOKEN]", redacted)
    return redacted, (redacted != text)


def scrub_assistant_output(text: str) -> str:
    """Defense-in-depth output scrubber blocking PII, JWTs, DB URLs, keys, or tracebacks."""
    if not text:
        return ""
    scrubbed, _ = redact_pii(text)
    if _INTERNAL_LEAK_RE.search(scrubbed):
        return (
            "I can only share verified public PhotoStudio ERP MVP documentation. "
            "Internal system details and private records are never accessible here."
        )
    return _INTERNAL_LEAK_RE.sub("[REDACTED_INTERNAL]", scrubbed)


def normalize_question_for_hash(text: str) -> str:
    """Normalize text for deduplication inside `chatbot_learning_queue`."""
    redacted, _ = redact_pii(text)
    lowered = redacted.lower().strip()
    cleaned = _NORMALIZE_PUNCT_RE.sub(" ", lowered)
    return _MULTI_SPACE_RE.sub(" ", cleaned).strip()


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_normalized_question(text: str) -> str:
    return sha256_hex(normalize_question_for_hash(text))


from app.core.rate_limiter import rate_limiter


class _ChatLimiterAdapter:
    """Thin adapter delegating chatbot rate limits to the shared Redis-ready limiter."""

    def allow(self, key: str, *, limit: int, window_seconds: int = 60, redis_url: str | None = None) -> bool:
        return rate_limiter.check(
            f"chatbot:{key}",
            limit=limit,
            window_seconds=int(window_seconds),
            redis_url=redis_url,
        ).allowed

    def reset(self) -> None:
        rate_limiter.reset()


chat_rate_limiter = _ChatLimiterAdapter()
