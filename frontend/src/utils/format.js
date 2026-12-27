/**
 * Shared formatting and cookie helpers (JavaScript only).
 */

export const CSRF_COOKIE_NAME = 'ps_csrf';

/**
 * Read a non-HttpOnly browser cookie value (used for double-submit CSRF header).
 * @param {string} name
 * @returns {string}
 */
export function getCookie(name) {
  if (typeof document === 'undefined') return '';
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const match = document.cookie.match(new RegExp(`(?:^|;\\s*)${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : '';
}

/**
 * Format integer paise into Indian Rupee display string (e.g., 125050 -> "₹1,250.50").
 * @param {number} minorUnits
 * @returns {string}
 */
export function formatInr(minorUnits) {
  const value = Number(minorUnits || 0) / 100;
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

/**
 * Format ISO date/datetime in IST (Asia/Kolkata) or tenant timezone.
 * @param {string | null | undefined} isoValue
 * @param {string} timeZone
 * @returns {string}
 */
export function formatDate(isoValue, timeZone = 'Asia/Kolkata') {
  if (!isoValue) return '—';
  const dt = new Date(isoValue);
  if (Number.isNaN(dt.getTime())) return '—';
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone,
  }).format(dt);
}

/**
 * Generate a lightweight client request correlation ID.
 * @returns {string}
 */
export function generateRequestId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `web_${crypto.randomUUID().replace(/-/g, '')}`;
  }
  return `web_${Date.now()}_${Math.random().toString(16).slice(2)}`;
}

/**
 * Generate an Idempotency-Key for mutating create/financial requests.
 * @param {string} prefix
 * @returns {string}
 */
export function newIdempotencyKey(prefix = 'req') {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}_${crypto.randomUUID()}`;
  }
  return `${prefix}_${Date.now()}_${Math.random().toString(16).slice(2)}`;
}

/**
 * Safely convert an INR rupee input string (e.g. "1250.50") to exact integer paise (125050)
 * without IEEE-754 floating-point drift. Returns null if empty/invalid.
 * @param {string | number} raw
 * @returns {number | null}
 */
export function rupeesToPaise(raw) {
  if (raw === '' || raw === null || raw === undefined) return null;
  const str = String(raw).trim();
  if (!/^\d+(?:\.\d{1,2})?$/.test(str)) return null;
  const [intPart, fracPart = ''] = str.split('.');
  const paddedFrac = (fracPart + '00').slice(0, 2);
  return Number(intPart) * 100 + Number(paddedFrac);
}

/**
 * Convert integer paise into a plain decimal rupee string for form inputs.
 * @param {number | null | undefined} paise
 * @returns {string}
 */
export function paiseToRupeeInput(paise) {
  if (paise === null || paise === undefined) return '';
  return (Number(paise) / 100).toFixed(2);
}

/**
 * Format ISO datetime string for display in IST / tenant timezone.
 * @param {string | null | undefined} isoValue
 * @param {string} timeZone
 * @returns {string}
 */
export function formatDateTime(isoValue, timeZone = 'Asia/Kolkata') {
  if (!isoValue) return '—';
  // Backend stores naive UTC timestamps without trailing 'Z'; treat naive ISO strings as UTC.
  const normalized =
    /[zZ]|[+-]\d{2}:\d{2}$/.test(isoValue) ? isoValue : `${isoValue}Z`;
  const dt = new Date(normalized);
  if (Number.isNaN(dt.getTime())) return '—';
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone,
  }).format(dt);
}

/**
 * Convert UTC ISO string into HTML `<input type="datetime-local">` value in local browser time.
 * @param {string | null | undefined} isoValue
 * @returns {string}
 */
export function toDateTimeLocalInput(isoValue) {
  if (!isoValue) return '';
  const normalized =
    /[zZ]|[+-]\d{2}:\d{2}$/.test(isoValue) ? isoValue : `${isoValue}Z`;
  const dt = new Date(normalized);
  if (Number.isNaN(dt.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(
    dt.getHours()
  )}:${pad(dt.getMinutes())}`;
}

/**
 * Convert HTML `datetime-local` value into explicit UTC ISO string.
 * @param {string} localValue
 * @returns {string}
 */
export function localDateTimeToUtcIso(localValue) {
  if (!localValue) return '';
  const dt = new Date(localValue);
  if (Number.isNaN(dt.getTime())) return '';
  return dt.toISOString();
}
