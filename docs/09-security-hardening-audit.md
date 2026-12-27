# Security Hardening & Integration Audit (`docs/09-security-hardening-audit.md`)

**Date:** 2026-12-27  
**Scope:** PhotoStudio ERP MVP (FastAPI + SQLAlchemy 2.0 + MySQL 8.0+ InnoDB + React.js JavaScript-only)

## 1. Summary of Audit & Findings

All backend routers, middleware, session guards, database models, migrations, and frontend API clients/pages were audited for OWASP API Security Top 10 risks, BOLA/IDOR, tenant isolation gaps, auth brute-force/timing issues, rate limiting, high-concurrency bottlenecks, and RAG chatbot data leakage.

| # | Area | Finding | Severity | Status |
|---|------|---------|----------|--------|
| 1 | Auth / Brute-Force | `MAX_FAILED_LOGIN_ATTEMPTS` defaulted to `5` instead of strict `3`; locked accounts returned generic `401` without `Retry-After`; concurrent logins could race `failed_login_attempts += 1`; unknown emails lacked IP+principal lockout tracking | **High** | **Fixed** (`20261227_0006` + `login_lockouts` atomic `SELECT ... FOR UPDATE`, progressive backoff `15m -> 30m -> 60m -> 120m`, `423 LOCKED` + `Retry-After`) |
| 2 | Auth / Timing | Auth failure paths lacked non-deterministic smoothing jitter alongside constant-time dummy Argon2id verification | **Medium** | **Fixed** (`_apply_auth_failure_jitter` 10–35ms SystemRandom jitter) |
| 3 | Incident Visibility | No Admin Panel security notifications existed for lockouts, refresh-token reuse, tenant spoofing, or rate-limit spikes | **High** | **Fixed** (`security_alerts` table, `/api/v1/admin/alerts/*`, explicit unlock endpoint, `AdminLayout.jsx` badge, `/admin/alerts` UI) |
| 4 | Tiered Rate Limiting | Only `/api/v1/public/chat/*` was rate-limited; auth, refresh, tenant APIs, and heavy export/PDF routes had no rate limiter and no Redis multi-worker adapter | **High** | **Fixed** (`app/core/rate_limiter.py` atomic Redis Lua + thread-safe in-memory fallback + `TieredRateLimitMiddleware` returning `429` + `Retry-After` + `X-Request-Id` + `rate_limit_spike` alerts) |
| 5 | DB Pooling & Indexes | MySQL engine lacked bounded `pool_timeout`, `connect_timeout`, `read_timeout`, `write_timeout`; six tenant-plane tables lacked `(tenant_id, created_at)` composite indexes; `_ENTITLEMENT_CACHE` had no max-entry cap | **Medium** | **Fixed** (`session.py` timeouts, migration `20261227_0006` indexes, bounded `_ENTITLEMENT_CACHE` & 15s write-invalidated dashboard TTL cache) |
| 6 | Public RAG Chatbot | Injection detector lacked explicit data-exfiltration clauses (customers/other studios/DB schema/learning queue/admin emails); replies lacked an output PII/secret scrubber before DB storage/return; daily per-session ask cap missing | **High** | **Fixed** (`safety.py` expanded firewall + `scrub_assistant_output`, explicit `source_type` allowlist in `rag.py`/`service.py`, `CHATBOT_SESSION_DAILY_CAP`) |
| 7 | Request Headers / Log Hygiene | `X-Request-Id` accepted any ASCII char (up to 80); missing `Cross-Origin-Opener-Policy` and `X-Permitted-Cross-Domain-Policies` headers | **Low** | **Fixed** (`_SAFE_REQ_ID_RE` strict allowlist + added OWASP headers in `request_context.py`) |

## 2. Verified Baseline Controls (No Regression)

- **Authorization & BOLA/IDOR:** Every business router endpoint uses strict `Depends(...)` guards (`get_current_studio_owner`, `_read_owner`, `get_current_studio_owner_billing_access`, or `get_current_super_admin`). Zero endpoints trust client-supplied `tenant_id`.
- **Database Isolation:** All 13 tenant-plane tables inherit `TenantScopedMixin`, carry composite `(tenant_id, id)` InnoDB foreign keys, and execute through guarded `tenant_session()` (`do_orm_execute` + `before_flush` fail-closed hooks).
- **Secrets & Cryptography:** Argon2id hashing, EdDSA (Ed25519) asymmetric JWTs with distinct `photostudio-studio` vs `photostudio-admin` audiences, HttpOnly rotated refresh cookies, double-submit CSRF validation, zero hardcoded credentials.
- **Frontend XSS / Token Safety:** Zero `dangerouslySetInnerHTML`, `innerHTML`, `eval`, or `localStorage` access tokens. Invoice print previews render inside `<iframe sandbox="">` (zero JS/network/forms). External WhatsApp links enforce `rel="noopener noreferrer"`.
- **Backend Static Sink Check:** Zero `shell=True`, `subprocess`, `eval`, `exec`, `pickle`, `yaml.load`, or unguarded raw SQL `text()`.

## 3. Production Deployment Recommendations

1. **TLS & Edge WAF / CDN:** Terminate HTTPS at Cloudflare / AWS ALB / Nginx with TLS 1.3, HSTS (`APP_ENV=production`), managed WAF rules (SQLi/XSS/bot mitigation), and strict `CORS_ALLOWED_ORIGINS`.
2. **Redis Cluster:** Set `REDIS_URL=redis://...` (with TLS/AUTH `rediss://`) in staging and production so rate limits synchronize atomically across all Uvicorn/Gunicorn workers.
3. **Least-Privilege MySQL Users:** Never run `DATABASE_URL` as `root` in production (`config.py` enforces this fail-fast); separate `migration_owner` from runtime `app_runtime`.
4. **Automated Backups & Drills:** Nightly encrypted `mysqldump --single-transaction --routines` / point-in-time binlog backups for `Studio_Erp` to immutable off-site storage with quarterly restore drills.
5. **External LLM Keys:** Keep `CHATBOT_LLM_API_KEY` and `CHATBOT_EMBEDDING_API_KEY` in a secret manager (never committed to Git); monitor daily spend caps alongside `CHATBOT_SESSION_DAILY_CAP`.
6. **PDF Rendering Isolation:** Run WeasyPrint inside memory/CPU-capped Linux containers with `PDF_RENDER_TIMEOUT_SECONDS` enforced; offload bulk exports to a worker queue if volume grows past single-tenant bursts.
7. **Bundle Code Splitting:** Consider route-level `React.lazy()` splitting in a future optimization pass to reduce the single Vite JS chunk (`>500 kB` Rollup notice).
