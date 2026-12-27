# PhotoStudio ERP — Folder Structure & Engineering Conventions

| Field | Value |
| :--- | :--- |
| **Product** | PhotoStudio ERP (Studio Admin Portal) |
| **Document** | `06-folder-structure-and-conventions.md` |
| **Version** | 1.2 (MySQL 8.0+ InnoDB Stack) |
| **Status** | Active Engineering Standard — Initial DB Schema & Migration Ready |
| **Repo Type** | Monorepo (`/backend`, `/frontend`, `/docs`) |

---

## 1. Locked Technology Stack & Architectural Decisions

| Layer | Locked Choice | Why Standardized Here |
| :--- | :--- | :--- |
| **Backend Runtime** | **Python 3.12+** | Strong typing support, fast startup, rich ecosystem for PDF/GST/finance |
| **API Framework** | **FastAPI** | Native Pydantic v2 validation, OpenAPI generation, clean dependency injection for auth/entitlement guards |
| **ORM & Driver** | **SQLAlchemy 2.0 (Clean Sync Session) + `PyMySQL`** | Pure-Python MySQL driver (zero Windows C-compiler friction), requires `cryptography` for MySQL 8+/9+ `caching_sha2_password`; zero `MissingGreenlet` async pitfalls; native Alembic & WeasyPrint compatibility; FastAPI runs sync `def` routes safely in its threadpool (see [Section 5](#5-sqlalchemy-20-sync-session--tenant-guard-pattern)) |
| **Migrations** | **Alembic** | Deterministic, versioned SQL/Python migrations with explicit InnoDB composite FKs, `CHECK` constraints, and generated unique columns |
| **Validation / DTOs** | **Pydantic v2** | Fast strict schemas (`extra="forbid"`), automatic `snake_case` ↔ `camelCase` JSON aliasing |
| **Database** | **MySQL 8.0+ (InnoDB, `utf8mb4_unicode_ci`)** | Widely available locally & in managed cloud; no native RLS — compensated via 6-layer tenant isolation (see [07-database-schema.md](07-database-schema.md)) |
| **Frontend** | **React.js (JavaScript, NOT TypeScript) + Vite** | Fast HMR builds, lower solo-founder boilerplate overhead, strict ESLint/JSDoc discipline |
| **Routing / HTTP / UI** | **React Router + Axios + Tailwind CSS** | Axios interceptors centralize Bearer token injection & single-flight HttpOnly refresh cookie rotation |
| **Auth / Crypto** | **Argon2id (`argon2-cffi`) + Asymmetric JWT `EdDSA` Ed25519 (`PyJWT[crypto]`)** | Small, fast Ed25519 tokens immune to RSA padding bugs; separate `aud` (`photostudio-studio` vs `photostudio-admin`); HttpOnly rotated refresh cookie + CSRF Origin/header guard |
| **PDF / Print Engine** | **WeasyPrint** (Jinja2 HTML/CSS → PDF) + Browser `@media print` | Native Python, ~40–80 MB RAM (vs. ~300–500 MB+ for Playwright/Chromium), zero JS execution XSS risk, first-class CSS Paged Media (`@page` for A4, `58mm`, `80mm`), strict custom `url_fetcher` blocking SSRF |
| **Market Default** | **India-First (`INR` / paise, GST `CGST`/`SGST`/`IGST`, HSN/SAC, April–March FY, UPI QR, `Asia/Kolkata`)** | Configurable per tenant via `settings` so non-GST or future global studios remain supported |
| **Pilot SaaS Billing** | **Manual NEFT/IMPS/UPI activation + Razorpay-ready `SaasBillingProvider`** | Fastest safe closed pilot with webhook HMAC/idempotency seam ready for self-service Razorpay launch |

> **Windows Dev Note for WeasyPrint:** On Windows, WeasyPrint requires native GTK/Pango runtime libraries (installed via MSYS2/GTK3 runtime, WSL2, or Docker). Production Linux containers install them cleanly via `apt` (`libpango-1.0-0`, `libpangocairo-1.0-0`, `libcairo2`, `libgdk-pixbuf-2.0-0`, `libffi-dev`).

---

## 2. Monorepo Folder Structure

```text
PhotoStudio_ERP/
├── .gitignore
├── README.md
├── docs/
│   ├── 01-product-prd.md
│   ├── 02-multi-tenant-architecture.md
│   ├── 03-subscription-entitlements.md
│   ├── 04-security-compliance.md
│   ├── 05-mvp-roadmap.md
│   ├── 06-folder-structure-and-conventions.md
│   └── 07-database-schema.md
├── backend/
│   ├── .env.example
│   ├── .env                       # Local secrets ONLY (gitignored — never commit!)
│   ├── alembic.ini
│   ├── requirements.txt           # Core DB/migration/test dependencies (expanded in P1)
│   ├── app/
│   │   ├── core/                  # Config, Argon2id/EdDSA JWT, CSRF, guards, audit, storage, WeasyPrint, errors, responses, logging
│   │   ├── db/                    # SQLAlchemy 2.0 Base, sync SessionLocal + tenant guards, centralized MVP models, Alembic migrations/
│   │   │   ├── base.py
│   │   │   ├── session.py
│   │   │   ├── models/            # control_plane.py, tenant_plane.py (23 MVP tables)
│   │   │   └── migrations/
│   │   │       ├── env.py
│   │   │       ├── script.py.mako
│   │   │       └── versions/      # Initial MySQL 8.0+ schema & plan seed migration
│   │   ├── middleware/            # Request ID, security headers, CORS, centralized exception handlers
│   │   └── modules/               # 13 MVP domain modules ONLY (no Phase 2+ folders!)
│   │       ├── auth/              # Register, login, refresh rotation, logout, password reset, MFA
│   │       ├── tenants/           # Tenant registry model & onboarding lifecycle helpers
│   │       ├── super_admin/       # /api/v1/admin/* control plane (SUPER_ADMIN aud + MFA)
│   │       ├── dashboard/         # /api/v1/dashboard/* owner KPI summaries
│   │       ├── customers/         # /api/v1/customers/* CRM-lite (no customer login)
│   │       ├── services/          # /api/v1/services/* packages & print items (no inventory stock)
│   │       ├── bookings/          # /api/v1/bookings/* shoots, calendar, conflict warnings, convert
│   │       ├── orders/            # /api/v1/orders/* deliverables & linear status workflow
│   │       ├── invoices/          # /api/v1/invoices/* tax calc, issue, void, credit note, A4/Thermal print & PDF
│   │       ├── payments/          # /api/v1/payments/* studio ledger, advances, allocations, refunds, dues
│   │       ├── reports/           # /api/v1/reports/* basic/advanced reports & neutralized CSV export
│   │       ├── subscriptions/     # /api/v1/billing/* & /api/v1/webhooks/saas/* (SaaS billing, Razorpay-ready)
│   │       └── settings/          # /api/v1/settings/* studio profile, GST/FY prefixes, logo & UPI QR uploads
│   └── tests/
│       ├── unit/                  # Pure calc, JWT, entitlement resolver, CSV neutralization tests
│       ├── integration/           # Real MySQL 8.0+ migrations, quota race, billing webhooks
│       └── security/              # Cross-tenant A-vs-B IDOR, spoof headers, missing-tenant_id guards, SVG upload, XSS print tests
└── frontend/
    ├── .env.example
    └── src/
        ├── api/                   # Axios instance, Bearer + single-flight refresh interceptor, error normalizer
        ├── components/            # Shared UI primitives (Button, Input, Modal, Table, Badge, ConfirmDialog, PrintShell)
        ├── layouts/               # AuthLayout, StudioLayout, SuperAdminLayout
        ├── modules/               # Mirrors backend 13 MVP modules (JavaScript .js / .jsx only)
        │   ├── auth/
        │   ├── tenants/
        │   ├── super_admin/
        │   ├── dashboard/
        │   ├── customers/
        │   ├── services/
        │   ├── bookings/
        │   ├── orders/
        │   ├── invoices/
        │   ├── payments/
        │   ├── reports/
        │   ├── subscriptions/
        │   └── settings/
        ├── routes/                # React Router tree, ProtectedRoute, SuperAdminRoute, EntitlementGate (UX only!)
        ├── hooks/                 # Shared React hooks (useAuth, useEntitlements, useDebounce, useToast)
        └── utils/                 # INR/paise formatters, IST date helpers, validation helpers, safe constants
```

### Module-to-API Prefix Mapping

| Module Folder | Backend API Prefix | Plane / Audience | Notes |
| :--- | :--- | :--- | :--- |
| `auth` | `/api/v1/auth/*` + `/api/v1/admin/auth/*` | Public / Auth | Single owner signup/login + separate MFA admin login |
| `tenants` | Internal + `/api/v1/tenants/me` | Tenant (`photostudio-studio`) | Read-only tenant metadata; writes via `settings` or `super_admin` |
| `super_admin` | `/api/v1/admin/*` | Control (`photostudio-admin`) | MFA required; manual SaaS activations & overrides |
| `subscriptions` | `/api/v1/billing/*` + `/api/v1/webhooks/saas/{provider}` | Tenant / Webhook | **SaaS Billing ONLY** — never touches studio `invoices`/`payments` |
| `settings` | `/api/v1/settings/*` | Tenant | Profile, GST/tax, FY series prefixes, logo/UPI QR upload, print defaults |
| `dashboard` | `/api/v1/dashboard/*` | Tenant | Daily collections, dues, upcoming shoots, order counts |
| `customers` | `/api/v1/customers/*` | Tenant | CRM-lite (zero login credentials) |
| `services` | `/api/v1/services/*` | Tenant | Services, packages, print products (no inventory counts) |
| `bookings` | `/api/v1/bookings/*` | Tenant | Shoots, calendar range, soft conflicts, convert to order |
| `orders` | `/api/v1/orders/*` | Tenant | Deliverable pipeline, optional `booking_id` |
| `invoices` | `/api/v1/invoices/*` | Tenant | Studio billing, GST calc, issue/void/CN, A4 & 58/80mm print + WeasyPrint PDF |
| `payments` | `/api/v1/payments/*` | Tenant | Customer payment ledger, advances, allocations, refunds, receipts |
| `reports` | `/api/v1/reports/*` | Tenant | Basic/advanced reports, plan-gated CSV exports |

---

## 3. Internal Module Layout Convention

When module code starts (Prompt 4+ / P1–P12), follow one predictable shape inside every module — never put DB queries in routers or business logic in React components:

### Backend Module (`backend/app/modules/<module>/`)
```text
<module>/
├── __init__.py
├── router.py        # FastAPI APIRouter, HTTP parsing, policy dependencies, returns standard envelope
├── schemas.py       # Pydantic v2 request/response DTOs (extra="forbid", camelCase alias generator)
├── models.py        # SQLAlchemy 2.0 Declarative ORM models (composite FKs, tenant_id, version)
├── service.py       # Domain rules, state machines, tax math, audit emission, transaction orchestration
├── repository.py    # Pure SQLAlchemy queries expecting an active tenant-bound Session
└── dependencies.py  # Optional module-specific FastAPI Depends() helpers
```

### Frontend Module (`frontend/src/modules/<module>/`)
```text
<module>/
├── api.js           # Axios calls for this module only (no React hooks here)
├── pages/           # Route-level views (*Page.jsx)
├── components/      # Module-scoped UI components (*.jsx)
├── hooks/           # Module-specific data hooks (use*.js)
└── index.js         # Public barrel exports for src/routes/
```

**Frontend JavaScript Rules (NOT TypeScript):**
- Use `.js` for utilities/API/hooks and `.jsx` for React components/pages.
- **No `.ts` or `.tsx` files** in `/frontend`.
- Keep concise JSDoc comments on API helper inputs/outputs and shared `components/`.
- Store JWT access tokens **in memory** inside the Auth provider/Axios module — **never** in `localStorage` or `sessionStorage`.
- `EntitlementGate` in `src/routes/` or UI components is strictly for UX (hiding/locking menus & showing upgrade prompts); backend enforces every rule.

---

## 4. Coding, Naming & Formatting Conventions

| Domain | Convention | Example |
| :--- | :--- | :--- |
| Python files, functions, vars | `snake_case` (PEP 8, Ruff formatted, 100-char line limit) | `issue_invoice()`, `usage_counters` |
| Python classes / Pydantic DTOs / SQLAlchemy models | `PascalCase` | `InvoiceCreateRequest`, `Customer` |
| JS files (utils/hooks/api) | `camelCase.js` (`use*.js` for hooks) | `formatInr.js`, `useEntitlements.js` |
| React components / pages | `PascalCase.jsx` | `InvoicePrintPreview.jsx`, `BookingsPage.jsx` |
| DB tables | `snake_case`, **plural** | `customers`, `services`, `subscription_invoices` |
| DB columns | `snake_case` (`_minor` BIGINT money, `_bps` INT tax rate, `_at` DATETIME(6) UTC) | `grand_total_minor`, `tax_rate_bps`, `issued_at` |
| DB constraints / indexes | `pk_`, `fk_`, `uq_`, `ix_`, `ck_` prefix | `uq_users_single_owner_per_tenant` |
| REST URL paths | `/api/v1/`, lowercase `kebab-case`, plural nouns | `/api/v1/bookings/{id}/convert-to-order` |
| JSON request/response keys | `camelCase` via Pydantic v2 `alias_generator=to_camel`, `populate_by_name=True` | `grandTotalMinor`, `expectedVersion` |
| Feature keys & Error codes | `snake_case` features; `SCREAMING_SNAKE_CASE` error codes | `export_csv`, `ENTITLEMENT_NOT_IN_PLAN` |
| Env vars | `SCREAMING_SNAKE_CASE` (`VITE_*` prefix strictly public on frontend) | `DATABASE_URL`, `VITE_API_BASE_URL` |
| Money math | **Zero `float`!** Integer paise (`BIGINT`) + Python `Decimal` (`ROUND_HALF_UP`) only during intermediate calc | `₹1,250.50` → `125050` |
| Fiscal year (India default) | April 1 – March 31 derived in tenant timezone (`Asia/Kolkata`) | `INV/2026-27/0001`, `SAAS/2026-27/0001` |

---

## 5. SQLAlchemy 2.0 Sync Session & Tenant Guard Pattern

Standard rule across the entire backend: **ONE DB pattern — Clean Sync SQLAlchemy 2.0 (`PyMySQL`)**. Never mix `AsyncSession` and `Session` in the same repo.

- FastAPI route handlers that access MySQL are declared with plain **`def`** (not `async def`) so FastAPI automatically runs them on its bounded worker threadpool without blocking the event loop.
- Configure `SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)`.
- **Tenant-scoped DB access MUST enter `tenant_session(tenant_id)`** (implemented in `app/db/session.py`):
  - Sets `session.info["tenant_id"] = validated_tenant_uuid` and mirrors to a `ContextVar`.
  - Global `do_orm_execute` listener injects `with_loader_criteria(TenantScopedMixin, ...)` on `SELECT` and enforces `.where(tenant_id == tid)` on ORM bulk `UPDATE`/`DELETE`.
  - Global `before_flush` listener stamps `tenant_id` on `new` rows (rejecting mismatched IDs) and blocks `tenant_id` mutations or foreign `dirty`/`deleted` rows.
- **Fail-Closed Rule:** Accessing any `TenantScopedMixin` table without `tenant_session(tenant_id)` or explicit audited `control_plane_session()` raises `TenantContextMissingError` before SQL executes.
- **Control-Plane / Auth Lookup Rule:** Only dedicated, tightly audited auth, billing, and `super_admin` helpers call `control_plane_session()`. Routine `super_admin` endpoints never query `customers` or `invoices`.

---

## 6. Standard API Response Envelope & Error Handling

### 6.1 Success Envelopes
All JSON responses (except binary PDF/CSV streams and `204` where applicable) follow the contract defined in [02-multi-tenant-architecture.md §7.2](02-multi-tenant-architecture.md#72-standard-envelopes):

```json
{
  "success": true,
  "data": { "id": "0195f2c4-..." },
  "meta": { "requestId": "req_01J..." }
}
```

Paginated lists add `meta.pagination`: `{ "limit": 25, "nextCursor": "...", "hasMore": true }`.

### 6.2 Centralized FastAPI Exception Handling
All domain errors inherit from a single base class `AppError(status_code, code, message, details=None)` registered in `app/middleware/`:
- `ValidationError` (Pydantic `RequestValidationError`) → `400 VALIDATION_ERROR` (strip internal field tracebacks; return clean `{ field, issue }` list).
- `AuthenticationError` → `401 UNAUTHENTICATED` / `TOKEN_EXPIRED`.
- `EntitlementError` → `403 ENTITLEMENT_NOT_IN_PLAN` / `QUOTA_EXCEEDED` / `SUBSCRIPTION_READ_ONLY` / `TENANT_SUSPENDED`.
- `NotFoundError` → `404 RESOURCE_NOT_FOUND` (used for both missing rows and foreign-tenant UUIDs).
- `ConflictError` → `409 CONFLICT` / `STALE_VERSION` / `DUPLICATE_KEY`.
- `BusinessRuleError` → `422 BUSINESS_RULE_VIOLATION`.
- `RateLimitError` → `429 RATE_LIMITED` (with `Retry-After` header).
- Unhandled `Exception` → logged with full traceback + `requestId`, returns generic `500 INTERNAL_ERROR` (**never** leak SQL text, file paths, or stack traces).

### 6.3 Axios Frontend Contract
- Single Axios instance (`src/api/client.js`) with `baseURL = import.meta.env.VITE_API_BASE_URL`, `withCredentials: true` (for HttpOnly refresh cookie), and `X-Requested-With: PhotoStudioERP`.
- Response interceptor handles `401 TOKEN_EXPIRED` using a **single-flight refresh lock** so parallel failing requests trigger **exactly one** `POST /api/v1/auth/refresh` (preventing false refresh-token reuse breaches across simultaneous API calls!).
- If refresh fails → clear in-memory access token and redirect to `/login`.

---

## 7. Alembic Migration Conventions

1. **Single Linear Head:** Never merge conflicting branches with dual Alembic heads without resolving cleanly (`alembic heads` must output 1 head in CI).
2. **File Naming:** `<YYYYMMDD>_<HHMM>_<short_snake_description>.py` (configured in `alembic.ini` once initialized in Prompt 3).
3. **Database Role Separation:** Production runs migrations **only** with `MIGRATION_DATABASE_URL` (`migration_owner` user). FastAPI runtime connects **only** with `DATABASE_URL` (`app_runtime` least-privilege user — never `root`!). **Never call `Base.metadata.create_all()` in application startup!**
4. **Mandatory MySQL Tenant-Plane Block:** Every migration creating a tenant-plane table MUST include:
   - `ENGINE=InnoDB`, `DEFAULT CHARSET=utf8mb4`, `COLLATE=utf8mb4_unicode_ci`
   - `tenant_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL` referencing `tenants(id)` (`ON DELETE RESTRICT`)
   - `UNIQUE KEY uq_<table>_tenant_id_id (tenant_id, id)`
   - Composite `FOREIGN KEY (tenant_id, <ref>_id) REFERENCES <parent>(tenant_id, id) ON DELETE RESTRICT`
   - InnoDB `CHECK` constraints for valid enums, non-negative money, tax bps `0..10000`, positive quantities
   - Least-privilege `GRANT` checklist in prod (omit `DELETE` on financial/audit tables!).
5. **Reversibility & Safety:** Write clean `downgrade()` for local rollback; note MySQL DDL is not fully transactional across tables (implicit commit per DDL), so test both `upgrade` and `downgrade` on a disposable local DB before shipping.

---

## 8. Testing & Git Conventions

- **Test Pyramid:**
  - `backend/tests/unit/`: GST/tax math, April–March FY boundaries, EdDSA JWT verification, CSV formula neutralization, entitlement precedence.
  - `backend/tests/integration/`: real MySQL 8.0+ test DB (never SQLite — SQLite lacks InnoDB composite FK/CHECK/charset parity and `SELECT ... FOR UPDATE` row locking!).
  - `backend/tests/security/`: Tenant A vs. Tenant B isolation tests, missing-`tenant_id` fail-closed guard tests, header/body `tenant_id` spoofing, refresh reuse revocation, cross-`aud` rejection, SVG upload block, XSS print/PDF payloads.
- **Tooling Standards (Installed When Implementation Begins):**
  - Backend: `pytest`, `ruff` (lint + format), `pip-audit` / `osv-scanner`.
  - Frontend: `eslint`, `prettier`, `npm audit`.
  - Git: `gitleaks` / pre-commit secret scan.
- **Branches & Commits:** Conventional Commits (`docs:`, `feat(bookings):`, `fix(invoices):`, `sec(auth):`, `mig:`). Keep PRs scoped to one priority/slice.
