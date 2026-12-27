# PhotoStudio ERP (Studio Admin Portal)

Multi-tenant SaaS ERP built for independent photography studios (**India-first MVP**: INR, GST CGST/SGST/IGST, April–March FY numbering, UPI QR ready, A4 & 58mm/80mm thermal receipts).

> **Current Phase:** Architecture, security docs, MySQL 8.0+ InnoDB schema (23 MVP tables), SQLAlchemy 2.0 tenant-isolation guards, and initial Alembic migration complete. **No business feature routes/UI exist yet** — next step is Priority 1 (Auth & Foundation API).

## Locked Tech Stack

- **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2.0 (clean sync session + `PyMySQL`), Alembic, Pydantic v2, MySQL 8.0+ (InnoDB, `utf8mb4_unicode_ci`)
- **Frontend:** React.js (JavaScript, not TypeScript), Vite, React Router, Axios (single-flight token refresh interceptor), Tailwind CSS
- **Auth & Security:** Argon2id (`argon2-cffi`), asymmetric JWT (`EdDSA` Ed25519 via `PyJWT[crypto]`), HttpOnly rotated refresh cookie, CSRF Origin/header guard, separate `aud` for `SUPER_ADMIN` vs `STUDIO_OWNER`
- **PDF / Print:** WeasyPrint (Jinja2 HTML/CSS → PDF with SSRF-blocking `url_fetcher`) + browser `@media print` for A4 and `58mm`/`80mm` thermal receipts
- **Pilot SaaS Billing:** Manual NEFT/IMPS/UPI bank-transfer activation + webhook-ready `SaasBillingProvider` (Razorpay-ready)

## Core System Rules

1. **MVP-only scope** (Projects, Quotations, Expenses, Employees, Inventory, Multi-Branch, Marketing & Leads, AI Features, and Shopify are deferred to Phase 2+).
2. **Single Studio Owner login per tenant** in MVP (no staff/employee or customer login portals).
3. **Studio Billing ≠ SaaS Billing** (physically separate tables, numbering series, and API planes).
4. **Backend-enforced entitlements** (never rely on frontend menu hiding).

## Documentation

| Document | Purpose |
| :--- | :--- |
| [docs/01-product-prd.md](docs/01-product-prd.md) | MVP scope, personas, Booking vs Order, Invoice/Print & Payment workflows, Phase 2+ exclusions |
| [docs/02-multi-tenant-architecture.md](docs/02-multi-tenant-architecture.md) | Shared DB + `tenant_id` + 6-layer MySQL isolation, auth flow, Super Admin plane, API conventions |
| [docs/03-subscription-entitlements.md](docs/03-subscription-entitlements.md) | Basic/Advanced/Premium matrix, backend guards, grace/expiry state machine, SaaS billing |
| [docs/04-security-compliance.md](docs/04-security-compliance.md) | Threat model, JWT/refresh rotation, spoofing defense, RBAC, rate limits, audits, upload/PDF security |
| [docs/05-mvp-roadmap.md](docs/05-mvp-roadmap.md) | Build checklists, dependencies, and acceptance criteria for the 12 MVP priorities |
| [docs/06-folder-structure-and-conventions.md](docs/06-folder-structure-and-conventions.md) | Monorepo layout, module mapping, coding/naming rules, sync SQLAlchemy/tenant guards & Alembic standards |
| [docs/07-database-schema.md](docs/07-database-schema.md) | Complete 23-table MySQL 8.0+ InnoDB schema, composite FKs, `CHECK` constraints, paise/FY & isolation design |

## Local Setup

### Prerequisites
- **Python** `3.12+` (compatible with `3.11` / `3.14` local testing)
- **MySQL** `8.0+` (InnoDB, `utf8mb4`; local DB name e.g. `studio_erp` / `Studio_Erp`)
  - *Security Note:* Use `root` for local development **only**. Production MUST use a dedicated least-privilege `app_runtime` MySQL user without `DROP`/`ALTER`/`GRANT` or `DELETE` on financial/audit tables.
- **Node.js** `20+ LTS` & `npm`
- **WeasyPrint OS libraries:**
  - *Linux / Docker:* `apt install libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 libffi-dev`
  - *Windows:* Install GTK3/Pango runtime (via MSYS2) or run the backend inside **WSL2 / Docker**.
- **Optional (staging/multi-worker):** Redis `7+` for distributed rate limiting and entitlement cache.

### Environment Files
```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```
Populate local database credentials and generate a local Ed25519 keypair outside Git (never commit `.env`, `*.pem`, or `*.key` files).

### Backend (DB Migrations & Security Tests Ready)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Run Alembic migrations using MIGRATION_DATABASE_URL
alembic upgrade head
# Run tenant isolation security tests against MySQL
pytest tests\security\test_tenant_isolation.py
```
*(FastAPI server command `uvicorn app.main:app --reload --port 8000` will activate in Priority 1.)*

### Frontend (Available After Priority 1 Scaffolding)
```powershell
cd frontend
npm install
npm run dev
```

## Security Reminder
- Never commit `.env` files, real Ed25519 private keys, Razorpay secrets, or production customer PII.
- Never place backend secrets in `frontend/.env` (`VITE_*` variables are bundled publicly into browser JavaScript).
