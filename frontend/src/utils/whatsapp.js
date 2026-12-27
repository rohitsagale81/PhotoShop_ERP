/**
 * Safe zero-dependency WhatsApp (`wa.me`) link builder for Indian studio follow-ups.
 */

export function buildWhatsAppLink(phoneE164, message) {
  if (!phoneE164) return null;
  const digits = String(phoneE164).replace(/[^\d]/g, '');
  if (digits.length < 10) return null;
  const text = encodeURIComponent(String(message || ''));
  return `https://wa.me/${digits}?text=${text}`;
}
