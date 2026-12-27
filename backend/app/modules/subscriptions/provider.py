"""Webhook-ready SaaS billing provider abstraction (Pilot: Manual Bank Transfer + Razorpay stub)."""

from __future__ import annotations

import hashlib
import hmac
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from app.core.exceptions import BusinessRuleError, ForbiddenError


@dataclass(frozen=True)
class CheckoutSessionResult:
    """Normalized response returned when initiating an upgrade/renewal request."""

    provider: str
    mode: str  # 'manual_instructions' | 'gateway_redirect'
    external_order_id: str | None = None
    payment_instructions: dict[str, str] | None = None


@dataclass(frozen=True)
class ParsedWebhookEvent:
    """Normalized SaaS webhook event contract for idempotent ledger updates."""

    provider: str
    event_id: str
    event_type: str
    provider_payment_id: str | None
    provider_order_id: str | None
    amount_minor: int | None
    currency: str | None
    raw_payload: dict[str, Any]


class SaasBillingProvider(ABC):
    """Interface allowing manual pilot billing to swap cleanly to Razorpay webhooks."""

    provider_name: str

    @abstractmethod
    def create_checkout(
        self,
        *,
        tenant_id: str,
        saas_invoice_number: str,
        amount_minor: int,
        currency: str,
    ) -> CheckoutSessionResult:
        """Prepare manual transfer instructions or an external gateway checkout order."""

    @abstractmethod
    def verify_webhook_signature(
        self,
        *,
        raw_body: bytes,
        signature_header: str,
        webhook_secret: str,
    ) -> bool:
        """Verify HMAC signature over the raw HTTP body before JSON parsing."""

    @abstractmethod
    def parse_webhook_event(self, *, raw_body: bytes) -> ParsedWebhookEvent:
        """Parse verified webhook payload into normalized event fields."""


class ManualBankTransferProvider(SaasBillingProvider):
    """Closed-pilot provider issuing NEFT/IMPS/UPI instructions for Super Admin activation."""

    provider_name = "manual"

    def create_checkout(
        self,
        *,
        tenant_id: str,
        saas_invoice_number: str,
        amount_minor: int,
        currency: str,
    ) -> CheckoutSessionResult:
        return CheckoutSessionResult(
            provider=self.provider_name,
            mode="manual_instructions",
            external_order_id=None,
            payment_instructions={
                "invoiceNumber": saas_invoice_number,
                "amountMinor": str(amount_minor),
                "currency": currency,
                "method": "NEFT / IMPS / UPI bank transfer (activate via Super Admin after UTR verification)",
            },
        )

    def verify_webhook_signature(
        self,
        *,
        raw_body: bytes,
        signature_header: str,
        webhook_secret: str,
    ) -> bool:
        return False

    def parse_webhook_event(self, *, raw_body: bytes) -> ParsedWebhookEvent:
        raise BusinessRuleError("Manual bank transfer provider does not accept automated webhooks.")


class RazorpayBillingProvider(SaasBillingProvider):
    """Razorpay-ready adapter: HMAC-SHA256 verification & payload parser wired for post-pilot."""

    provider_name = "razorpay"

    def create_checkout(
        self,
        *,
        tenant_id: str,
        saas_invoice_number: str,
        amount_minor: int,
        currency: str,
    ) -> CheckoutSessionResult:
        raise BusinessRuleError(
            "Live Razorpay checkout API is disabled during manual pilot mode."
        )

    def verify_webhook_signature(
        self,
        *,
        raw_body: bytes,
        signature_header: str,
        webhook_secret: str,
    ) -> bool:
        if not webhook_secret or not signature_header:
            return False
        expected = hmac.new(
            webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature_header.strip())

    def parse_webhook_event(self, *, raw_body: bytes) -> ParsedWebhookEvent:
        payload = json.loads(raw_body.decode("utf-8"))
        event_id = str(payload.get("event_id") or payload.get("account_id", "") + ":" + str(payload.get("created_at", "")))
        payment_entity = (
            payload.get("payload", {}).get("payment", {}).get("entity", {})
        )
        return ParsedWebhookEvent(
            provider=self.provider_name,
            event_id=event_id,
            event_type=str(payload.get("event", "")),
            provider_payment_id=payment_entity.get("id"),
            provider_order_id=payment_entity.get("order_id"),
            amount_minor=payment_entity.get("amount"),
            currency=payment_entity.get("currency"),
            raw_payload=payload,
        )


def get_saas_billing_provider(provider_name: str) -> SaasBillingProvider:
    """Resolve SaaS billing adapter by config name."""
    key = provider_name.strip().lower()
    if key == "manual":
        return ManualBankTransferProvider()
    if key == "razorpay":
        return RazorpayBillingProvider()
    raise ForbiddenError(f"Unsupported SaaS billing provider '{provider_name}'.")
