# PhotoStudio ERP — Security & Compliance Specification

| Field | Value |
| :--- | :--- |
| **Product** | PhotoStudio ERP (Studio Admin Portal) |
| **Document** | `04-security-compliance.md` |
| **Version** | 1.2 (MySQL 8.0+ InnoDB Migration) |
| **Status** | Mandatory Engineering Standard |
| **Database** | MySQL 8.0+ (InnoDB, `utf8mb4_unicode_ci`) — No Native RLS |
| **Auth Libraries** | `argon2-cffi` (Argon2id), `PyJWT[crypto]` (`EdDSA` Ed25519), HttpOnly Rotated Cookies |
| **Scope** | MVP Multi-Tenant SaaS (OWASP ASVS Level 2 Inspired) |

> **Legal Disclaimer:** Compliance references below (e.g., India DPDP Act 2023, GDPR-aligned privacy controls, tax-invoice retention) establish technical baselines only. Confirm statutory retention periods, privacy notices, Terms of Service, and GST/tax rules with qualified legal/tax counsel before accepting paying customers.

---

## 1. Threat Model Summary (Multi-Tenant SaaS)

| # | Threat | Impact | Primary Mitigation | Verification |
| :--- | :--- | :--- | :--- | :--- |
| T1 | **Cross-Tenant IDOR / Data Leak** | Critical (loss of customer trust/legal) | JWT-derived `tenant_id` + SQLAlchemy `do_orm_execute`/`before_flush` guards + composite `(tenant_id, id)` FKs + `404` on foreign ID | Automated cross-tenant & guard test suite |
| T2 | **Tenant Spoofing via Headers/Body** | Critical | Strict DTO allowlists (`extra="forbid"`); ignore client `tenant_id`; `tenant_session(tid)` fails closed | Negative fuzzing tests on all write routes |
| T3 | **Token Theft / Replay** | High | 15m JWT + single-use rotated HttpOnly refresh cookie + reuse family revocation | Auth rotation & reuse tests |
| T4 | **Entitlement / Quota Bypass** | High (revenue loss) | Backend policy guard on every route + locked atomic quota counters | Direct `curl` bypass + concurrency tests |
| T5 | **Privilege Escalation (Owner → Admin)** | Critical | Separate `aud` claim, separate `/admin` route plane, mandatory admin MFA | Cross-audience JWT rejection tests |
| T6 | **Financial Tampering / Deletion** | High (tax/audit failure) | Immutable issued snapshots, integer minor units, no DB `DELETE` grant, audit trail | DB privilege test + workflow tests |
| T7 | **Malicious File Upload / Stored XSS** | High | Strict PNG/JPEG/WebP allowlist (no SVG), magic-byte check, re-encode, isolated storage | Malicious file upload test pack |
| T8 | **SaaS Webhook Forgery / Replay** | High (free plans) | HMAC verification on raw body + unique event ID ledger + timestamp tolerance | Forged & replayed webhook tests |
| T9 | **Brute Force / Credential Stuffing** | Medium–High | Argon2id + IP/account rate limits + MFA on Super Admin + generic errors | Load/throttle test on `/auth/login` |
| T10 | **Secrets Leakage** | Critical | Secret manager only, pre-commit scan, zero secrets in git/frontend bundle | CI secret scan gate |

---

## 2. Authentication, JWT & Refresh Token Rotation

### 2.1 Password Security
- **Hashing Algorithm:** **Argon2id** (recommended parameters: `m=65536` (64 MiB), `t=3`, `p=1`, unique 16-byte salt per user). If unavailable, fallback to `bcrypt` with cost factor `≥ 12` (never MD5/SHA/fast hashes).
- **Policy:** Minimum 10 characters (12+ recommended for Super Admin), max 128 characters (prevent hashing DoS), no arbitrary symbol gymnastics; check against common breached passwords list (e.g., offline top-100k / k-anonymity HIBP check).
- **No Account Enumeration:** Login and forgot-password endpoints always return generic messages (`"Invalid email or password"`, `"If an account exists, a reset link has been sent"`) with roughly constant response time (dummy hash verify when user not found).

### 2.2 JWT Access Token Specification
- **Signing Algorithm:** Asymmetric **`EdDSA` (Ed25519)** standardized via `PyJWT[crypto]` (private key only in Auth module; public key for verification & zero-downtime `kid` key rotation; `RS256` noted only as optional fallback if a future external JWKS consumer requires RSA). **Strictly allowlist accepted algorithm** — reject `alg: none` and HMAC/asymmetric confusion.
- **Lifetime:** `15 minutes` for `STUDIO_OWNER`; `10 minutes` for `SUPER_ADMIN`.
- **Minimal Claims (No PII / No Emails / No Full Entitlements Inside JWT):**
  ```json
  {
    "iss": "https://api.photostudioerp.com",
    "aud": "photostudio-studio",
    "sub": "0195f2c0-user-uuid",
    "tid": "0195f2b9-tenant-uuid",
    "role": "STUDIO_OWNER",
    "sid": "0195f2c1-session-uuid",
    "jti": "0195f2c2-token-uuid",
    "ver": 3,
    "iat": 1766757600,
    "exp": 1766758500
  }
  ```
  - For `SUPER_ADMIN`, `aud` MUST be `"photostudio-admin"` and `tid` is omitted (`null`).
  - `ver` matches `users.token_version` / active `sessions.revoked_at` check (cached lightly) for immediate revocation on logout, password reset, or tenant suspension!
- **Client Storage:** Keep access token **in memory only** in the SPA (never `localStorage` or `sessionStorage`, avoiding trivial XSS exfiltration).

### 2.3 Refresh Token Rotation & Reuse Detection
- **Format:** Opaque cryptographically random 256-bit (32-byte base64url) string — **not** a JWT.
- **Server Storage:** Store **only `SHA-256(token)`** in `refresh_tokens(id, user_id, family_id, token_hash, replaced_by_id, issued_at, expires_at, revoked_at, ip_prefix, user_agent)`.
- **Cookie Attributes:**
  - `HttpOnly` (invisible to JavaScript)
  - `Secure` (HTTPS only)
  - `SameSite=Lax` (or `Strict` if API & web share exact eTLD+1 site)
  - `Path=/api/v1/auth` (never transmitted on normal API calls)
- **Lifetime:** `7–14 days` sliding idle timeout with `30 days` hard absolute cap for `STUDIO_OWNER`; `4–8 hours` absolute cap for `SUPER_ADMIN` (no remember-me).
- **Single-Use Rotation + Reuse Breach Detection:**
  1. Client sends `POST /api/v1/auth/refresh` with cookie `rt_1`.
  2. Server looks up `SHA-256(rt_1)` atomically inside a transaction.
  3. If `rt_1` is valid and unused: mark `rt_1.revoked_at = now()`, issue `rt_2` linked to the **same `family_id`**, set cookie, return fresh access token.
  4. **Reuse Detected:** If an already-revoked/rotated `rt_1` is presented again (beyond a tiny e.g. `5s` multi-tab network-retry grace only if explicitly handled via client mutex), **immediately revoke the ENTIRE `family_id`**, log a `HIGH` security audit event (`auth.refresh_reuse_detected`), and force re-login!

### 2.4 CSRF Protection
Because refresh/logout endpoints rely on HttpOnly cookies:
- Enforce `SameSite=Lax`/`Strict` cookie policy.
- Require a strict custom header (e.g., `X-Requested-With: PhotoStudioERP` or JSON `Content-Type`) **plus** exact `Origin` / `Referer` allowlist validation on state-changing cookie-auth endpoints (`/auth/refresh`, `/auth/logout`).
- API data endpoints use `Authorization: Bearer <token>` (immune to ambient cookie CSRF).

### 2.5 Multi-Factor Authentication (MFA) & Password Reset
- **Super Admin:** **Mandatory** TOTP (RFC 6238) or WebAuthn/Passkey before any `/admin/*` access; hashed single-use recovery codes stored securely.
- **Studio Owner:** Optional TOTP MFA recommended (target P1 stretch or immediate post-pilot if time permits; confirm in [Section 10](#10-pre-launch-security-checklist)).
- **Password Reset Tokens:** 256-bit random token, SHA-256 hashed in DB, **15–30 min expiry**, single-use, invalidates **all** active sessions + increments `users.token_version` on reset, sends "your password was changed" alert email.

---

## 3. Tenant-Spoofing Prevention & Cross-Tenant Rules

### 3.1 Forbidden Anti-Patterns (PR Review Rejection Criteria)
- Reading `tenantId` / `studioId` from `req.body`, `req.query`, `req.params`, or client header `X-Tenant-Id`.
- Writing raw string-concatenated SQL or dynamic `ORDER BY` without allowlist.
- Querying tenant tables outside `tenant_session(tenant_id)` (or using `control_plane_session()` inside tenant endpoints).
- Running production FastAPI with the MySQL `root` user (local dev only — production MUST use a dedicated least-privilege `app_runtime` MySQL user with no `DROP`/`ALTER`/`GRANT` and no `DELETE` on financial/audit tables).
- Storing tenant context in MySQL session variables (`@tenant_id`) that can leak across pooled connections.
- Creating cache keys without `tenant_id` prefix (e.g., `cache.get("dashboard")` instead of `cache.get("t:${tid}:dashboard")`).
- Returning `403 Forbidden` when another tenant's resource UUID is requested (return **`404 Not Found`** to prevent UUID existence probing!).

### 3.2 Mass-Assignment Protection
Every write endpoint binds through a strict schema validator (`additionalProperties: false` / strip & reject). The following fields are **always server-derived and never client-writable**:
- `id`, `tenant_id`, `role`, `permissions`, `token_version`, `email_verified`
- `plan_id`, `subscription_status`, `current_period_end`, `grace_ends_at`
- `invoice_number`, `subtotal_minor`, `tax_minor`, `grand_total_minor`, `balance_due_minor`, `issued_at`, `print_snapshot`
- `created_by_user_id`, `created_at`, `updated_at`, `version` (only passed as `expectedVersion` precondition)

### 3.3 Mandatory Automated Isolation Test Suite
Every tenant-scoped domain module (`customers`, `services`, `bookings`, `orders`, `invoices`, `payments`, `settings`, `reports`, `tenants`) MUST ship with tests using **Tenant A** and **Tenant B**:
1. Tenant A creates Resource X → Tenant B sends `GET/PATCH/DELETE` with X's ID → must return `404`.
2. Tenant A sends `POST` with `{ "tenantId": tenantB.id }` or header `X-Tenant-Id: tenantB.id` → must either fail `400` or strictly save under Tenant A.
3. Tenant A tries linking a Booking/Order/Invoice to Tenant B's `customer_id` → rejected (`404` and blocked at DB layer by composite FK).
4. List/search/report/CSV export as Tenant A never includes any substring or count from Tenant B.
5. Querying a `TenantScopedMixin` model without `tenant_session(tenant_id)` raises `TenantContextMissingError` (fail-closed ORM guard proof).
6. Raw/unscoped attempt to link Tenant A's `invoice` to Tenant B's `customer_id` is rejected at the MySQL InnoDB layer by composite FK `(tenant_id, customer_id)`.

---

## 4. RBAC & Ownership Checks

### 4.1 MVP Role Matrix (Deny-by-Default)

| Route Plane | `UNAUTHENTICATED` | `STUDIO_OWNER` | `SUPER_ADMIN` | `SYSTEM_WEBHOOK` |
| :--- | :--- | :--- | :--- | :--- |
| Public Auth / Plans / Health | Allow (rate-limited) | Allow | Allow | N/A |
| `/api/v1/settings`, `/customers`, `/services`, `/bookings`, `/orders`, `/invoices`, `/payments`, `/dashboard`, `/reports` | Deny (`401`) | Own `tenant_id` + Entitlement Guard | **Deny (`403`)** | Deny |
| `/api/v1/billing/*` (SaaS Self-Service) | Deny (`401`) | Own `tenant_id` (always reachable) | **Deny (`403`)** | Deny |
| `/api/v1/admin/*` (Platform Control Plane) | Deny (`401`) | **Deny (`403` + wrong `aud`)** | Allow (MFA verified) | Deny |
| `/api/v1/webhooks/saas/:provider` | Deny unless valid HMAC | Deny | Deny | Allow (HMAC verified) |

### 4.2 Future-Ready Permission Vocabulary (No Staff Login in MVP!)
Internally define permission strings (e.g., `bookings:write`, `invoices:issue`, `payments:refund`, `reports:export`) mapped statically to `STUDIO_OWNER` in MVP. This keeps controllers clean if Phase 2 introduces Employee logins, while MVP strictly enforces the single-owner partial unique index.

---

## 5. Rate Limiting, Network & Edge Security

### 5.1 Tiered Rate Limits (Proposed Defaults — Tuned by Telemetry)

| Endpoint Class | Key | Limit | Window | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `POST /auth/login` & `/admin/auth/login` | `IP` + normalized `email` | `5` failed / `10` total | `1 min` (backoff after repeated fails) | Prevent DoS permanent lockout of legit owner |
| `POST /auth/register` | `IP` | `3` | `10 min` | Consider bot protection (Turnstile/reCAPTCHA) if abused |
| `POST /auth/forgot-password` | `IP` + `email` | `3` | `15 min` | Email bomb prevention |
| `POST /auth/refresh` | `IP` + `family_id` | `20` | `1 min` | Legit multi-tab tolerated |
| Standard Tenant API | `tenant_id` (+ `user_id`) | `120` | `1 min` | Burst-friendly for fast counter use |
| Search / Autocomplete | `tenant_id` | `60` | `1 min` | Require min 2 chars; trigram index |
| PDF Generation / Print Export | `tenant_id` | `15` | `1 min` | CPU/memory protection |
| CSV Export | `tenant_id` | `5` | `5 min` | Bound row range & stream output |
| File Upload | `tenant_id` | `10` | `1 min` | Plus byte-size quota check |
| Super Admin API | `admin_user_id` | `60` | `1 min` | Alert on anomalous scraping |
| SaaS Webhooks | `IP` + provider | `300` | `1 min` | Never drop legit gateway bursts |

### 5.2 HTTP Security Headers & Transport Controls
- **TLS 1.2+ / 1.3** everywhere; redirect HTTP → HTTPS.
- `Strict-Transport-Security: max-age=31536000; includeSubDomains; preload`
- `Content-Security-Policy`: strict `default-src 'self'`; disallow `unsafe-eval`, restrict `img-src` to `'self' data: https://<storage-domain>`; `frame-ancestors 'none'`.
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy`: disable unused APIs (`geolocation=(), microphone=(), camera=()`).
- **CORS:** Explicit exact-origin allowlist (never `*` with credentials!).
- **Request Body Limits:** Default JSON body `≤ 1 MB`; file upload routes `≤ 5 MB` (MVP logos/QR images). Request timeout `15–30s`.

---

## 6. Immutable Audit Logging

### 6.1 Events Always Audited
- **Authentication & Security:** Login success/failure, logout, logout-all, MFA enroll/verify/fail, password reset/change, refresh-token reuse breach, repeated `403`/rate-limit violations, cross-tenant lookup anomalies.
- **Super Admin / Platform:** Tenant create/suspend/reactivate, plan create/update, manual plan assignment, override grant/revoke (with mandatory `reason`), offline SaaS payment activation, admin audit export.
- **SaaS Billing:** Subscription created/upgraded/downgraded/cancelled/expired/suspended, webhook signature failures, refund/chargeback.
- **Studio Financial & High-Risk:** Invoice issued/voided, credit note issued, payment recorded/allocated/refunded/reversed, invoice numbering series change, tax/studio legal profile edit, customer PII anonymization/archive, CSV export.

### 6.2 Audit Log Record Schema

```json
{
  "id": "0195f300-...",
  "occurredAt": "2026-12-26T14:01:22.410Z",
  "actorType": "STUDIO_OWNER",
  "actorId": "0195f2c0-...",
  "tenantId": "0195f2b9-...",
  "action": "invoice.issued",
  "resourceType": "invoice",
  "resourceId": "0195f2ff-...",
  "outcome": "SUCCESS",
  "reason": null,
  "beforeRedacted": { "status": "draft" },
  "afterRedacted": { "status": "issued", "invoiceNumber": "INV/2026-27/0042", "grandTotalMinor": 4500000 },
  "requestId": "req_01J...",
  "ipAddress": "203.0.113.10",
  "userAgent": "Mozilla/5.0 ..."
}
```

### 6.3 Integrity & Redaction Rules
- **Append-Only:** `app_runtime` DB role holds **only `INSERT` and scoped `SELECT`** on `audit_logs` — **`UPDATE` and `DELETE` are revoked**.
- **Strict Redaction Pipeline:** Never write passwords, password hashes, JWTs, refresh tokens, MFA secrets, API keys, webhook signatures, or full card/bank numbers into `audit_logs` or application logs.
- **Retention:** Minimum `2 years` hot/warm retention (or matching local tax/legal mandate, e.g., 6–8 years archived cold storage for financial audit trails).

---

## 7. PII, Privacy & Data Protection

### 7.1 Data Classification

| Tier | Examples | Controls |
| :--- | :--- | :--- |
| **Public** | Marketing plan pricing, static app assets | CDN, integrity headers |
| **Internal** | Service catalog labels, anonymized counts | Standard auth + tenant guard |
| **Confidential / PII** | Owner email/phone, Customer name/phone/email/address/tax ID, booking event venue/dates | TLS + encryption at rest + tenant guard/FKs + masked in app logs + access audited on bulk export |
| **Restricted / Financial & Secrets** | Issued invoices, payment ledger, password hashes, MFA secrets, JWT private keys, gateway keys, webhook secrets | KMS/Secret Manager, Argon2id/AES-256, immutable DB grants, zero log exposure |

### 7.2 Encryption, Backups & Recovery
- **In Transit:** TLS 1.2+/1.3 for external traffic and DB/Redis connections (`ssl_ca` / TLS enabled on MySQL in staging & prod).
- **At Rest:** Managed MySQL InnoDB AES-256 disk/tablespace encryption + encrypted backups + object storage server-side encryption (SSE-S3 / SSE-KMS).
- **Backup & Restore:** Automated daily full snapshots (`mysqldump --single-transaction` / managed snapshot) + binary log (binlog) PITR (`RPO ≤ 15 min`, `RTO ≤ 2 hours`). Backups stored in a separate failure domain/account bucket with immutability/object-lock if supported. **Quarterly test restore drill** verified before calling backups reliable.
- **Zero Prod Data in Non-Prod:** Dev and staging environments use **synthetic/seeded data only** — never dump production PII onto developer laptops.

### 7.3 Privacy Lifecycle (DPDP Act 2023 / GDPR-Aligned)
- **Transparency & Consent:** Studio Owner acts as **Data Fiduciary/Controller** for their end customers; Platform acts as **Data Processor** (include a concise Terms + DPA addendum).
- **Deletion vs. Statutory Tax Retention:** If a customer requests erasure (or a studio cancels and requests deletion):
  - Non-financial contact/marketing fields are **anonymized/redacted** (`"Deleted Customer"`, null phone/email/address).
  - Immutable issued invoice financial totals, tax sums, and numbers are **retained** as required by statutory tax law (e.g., India GST 72+ months / jurisdiction equivalent) until the legal retention clock expires.
- **Data Portability:** Studio Owner can export Customers, Bookings, Orders, Invoices, and Payments (CSV/JSON + invoice PDFs) even during the 30-day expired read-only window.

---

## 8. File Upload & Print/PDF Rendering Security

### 8.1 File Upload Controls (MVP: Studio Logo, UPI QR Image)
1. **Strict Allowlist:** Accept only `image/png`, `image/jpeg`, `image/webp`. **Explicitly block `image/svg+xml`**, HTML, XML, executables, archives, and scripts (SVGs carry embedded JS → stored XSS).
2. **File Size & Dimension Caps:** Logo `≤ 2 MB`, max `2000×2000 px`; UPI QR `≤ 1 MB`. Enforce before buffering full file into RAM.
3. **Magic-Byte Verification:** Inspect actual file header bytes (do **not** trust `Content-Type` header or filename extension alone).
4. **Re-Encode & Strip Metadata:** Decode and re-encode via image library (e.g., Sharp/Pillow) to strip EXIF/GPS metadata, embedded payloads, and normalize format.
5. **Random Isolated Storage Keys:** Store under `tenants/{tenant_id}/{category}/{uuidv7}.{ext}` — **never** use user-supplied filenames (prevents path traversal).
6. **Safe Serving:** Serve from a separate cookieless storage domain/bucket via short-lived signed URLs (`≤ 5 min`) with `X-Content-Type-Options: nosniff` and safe `Content-Disposition`.
7. **Malware Scan Hook:** Wire async/inline scanner interface (ClamAV or cloud malware scanning) before exposing broader attachment categories in Phase 2+.

### 8.2 Print & PDF Generation Security (XSS & SSRF Prevention)
- **HTML Template Escaping:** Auto-escape **every** dynamic field (customer name, notes, address, invoice item description) when rendering A4/Thermal HTML or PDF templates. Zero raw HTML interpolation!
- **No Arbitrary Network Fetches (SSRF Defense — WeasyPrint):**
  - Attach a **strict custom `url_fetcher`** to WeasyPrint that **blocks all outbound `http://`, `https://`, `ftp://`, and arbitrary `file://` requests** (mitigating SSRF to `127.0.0.1`, RFC1918 networks, and cloud metadata `169.254.169.254`).
  - Inline server-verified logo and UPI QR bytes as validated `data:image/...;base64,...` URIs loaded strictly from our private storage bucket — never render user-supplied URLs in `<img src>`.
  - Execute PDF generation with bounded timeout (`≤ 10s`), memory limits, and sanitized Jinja2 autoescaping (`autoescape=True`).
- **CSV Formula Injection Defense:** On CSV exports, prefix cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r` with a leading single quote (`'`) so Excel/Sheets cannot execute attacker-crafted customer names as formulas!

---

## 9. Environment, Secrets & Supply Chain Rules

### 9.1 Secrets Management
- **Zero Secrets in Source Control:** Never commit `.env`, private signing keys, DB passwords, SMTP keys, or gateway secrets. Provide `.env.example` with dummy placeholder names only.
- **Zero Secrets in Frontend Bundle:** Public build-time vars (`NEXT_PUBLIC_*` / `VITE_*`) may contain **only** public URLs/publishable keys — never API secrets or webhook secrets.
- **Secret Store:** Production & staging inject secrets at runtime from a dedicated manager (AWS Secrets Manager / GCP Secret Manager / HashiCorp Vault / Doppler).
- **Per-Environment Isolation:** Distinct DB instances, storage buckets, JWT keypairs, gateway test vs. live keys, and SMTP credentials across `dev`, `staging`, and `prod`.
- **Key Rotation Schedule:**
  - JWT signing keys (`kid`-tagged): every `90–180 days` (dual-public-key overlap during rotation).
  - DB credentials & API keys: every `90 days` or immediately upon team change/suspected leak.
  - Incident Runbook: rotate leaked key → revoke affected sessions → audit access logs → notify affected tenants if PII impacted.

### 9.2 CI/CD & Dependency Hygiene
- Commit lockfiles (`package-lock.json` / `pnpm-lock.yaml` / `poetry.lock` / `composer.lock`); install with frozen/immutable flags in CI.
- Automated CI gates on every PR:
  - Secret scanning (`gitleaks` / `trufflehog`)
  - Dependency vulnerability scan (`npm audit` / `osv-scanner` / Dependabot)
  - SAST linter rules (flag raw SQL, `dangerouslySetInnerHTML`, hardcoded secrets)
  - Cross-tenant ORM guard, composite FK & entitlement automated test suite
- Run production containers as **non-root user**, minimal base image (slim/distroless), pinned versions, read-only filesystem where possible.

---

## 10. Pre-Launch Security Checklist

- [ ] Production MySQL `app_runtime` user verified non-`root`, least-privilege, no `DELETE` on financial/audit tables.
- [ ] All tenant-plane tables verified to have `tenant_id NOT NULL`, `UNIQUE (tenant_id, id)`, composite FKs, and InnoDB `CHECK` constraints.
- [ ] Automated CI check fails if any non-public API route lacks explicit role + entitlement policy.
- [ ] Cross-tenant A-vs-B negative integration tests pass 100%.
- [ ] Refresh token reuse revokes entire session family and emits audit event.
- [ ] Super Admin MFA enforced and cross-audience JWTs rejected.
- [ ] HMAC webhook signature + replay/duplicate tests pass.
- [ ] File uploads block SVG, verify magic bytes, strip EXIF, store under tenant-prefixed UUID keys.
- [ ] CSV formula injection neutralization verified.
- [ ] Print/PDF templates tested with `<script>alert(1)</script>` and SSRF payloads.
- [ ] Security headers & CORS allowlist verified against production domain.
- [ ] Automated backup + PITR enabled and **one full restore drill completed** on staging.
- [ ] Secret scan clean across full Git history.
- [ ] Privacy Policy, Terms of Service, and DPA drafted/reviewed by counsel.

### Open Security Decisions
1. **Studio Owner MFA:** Optional TOTP in MVP (recommended) vs. deferred to fast-follow v1.1?
2. **Bot Protection on Signup/Login:** Cloudflare Turnstile / reCAPTCHA on public `/auth/register` and repeated failed logins?
3. **Residency & Legal Retention:** Confirm target country statutory invoice retention duration (e.g., India GST 72 months / Income Tax 8 years) and data-residency region.
4. **External Pen-Test:** Target lightweight third-party penetration test after Gate C (or pre-public launch after pilot).
