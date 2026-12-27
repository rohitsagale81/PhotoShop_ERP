"""Curated MVP knowledge documents derived strictly from /docs and live MVP rules.

NO Phase 2+ promises (Projects, Quotations, Staff Logins, Inventory, Multi-Branch,
Marketing, AI Business Features, or Shopify are explicitly marked out-of-scope).
"""

from __future__ import annotations

SEED_KNOWLEDGE_DOCS: tuple[dict[str, str], ...] = (
    {
        "title": "PhotoStudio ERP MVP Overview & Scope",
        "category": "product",
        "source_type": "docs",
        "content_text": (
            "PhotoStudio ERP (Studio Admin Portal) is a multi-tenant SaaS application built "
            "specifically for Indian photography studios. MVP uses a single Studio Owner login "
            "per studio workspace (no separate staff, employee, or customer login accounts in MVP). "
            "Included MVP modules are: Dashboard (sales periods Today/Yesterday/Last 7 Days, KPIs, "
            "7-day trend and status breakdown charts, pending dues and 7-day shoot follow-ups), "
            "Customers directory and ledger, Services catalog with HSN/SAC and GST, Bookings "
            "calendar, Orders execution and delivery tracking, GST Invoices with A4/80mm/58mm print "
            "and PDF export, Payments/receipts/refunds, Studio Expenses and estimated profit, Basic "
            "and tier-gated Reports with Daily Cashbook and formula-safe CSV export, redacted Audit "
            "Activity log, Support Tickets desk, SaaS Subscriptions, and Studio Settings. "
            "Phase 2+ modules NOT included in MVP are: Projects, Quotations, Employees/Staff "
            "logins, Inventory, Multi-Branch, Marketing & Leads, AI Business Features, and Shopify "
            "integration."
        ),
    },
    {
        "title": "Subscription Plans & Pricing (Basic, Advanced, Premium)",
        "category": "pricing",
        "source_type": "docs",
        "content_text": (
            "PhotoStudio ERP offers three subscription tiers billed monthly or yearly (plus 18% GST). "
            "Basic (Starter): ₹499 per month or ₹4,990 per year. "
            "Advanced (Growth, recommended): ₹999 per month or ₹9,990 per year. "
            "Premium (Pro Studio): ₹1,999 per month or ₹19,990 per year. "
            "Annual billing saves two months compared to paying monthly. During the pilot phase, "
            "SaaS subscriptions activate via manual bank transfer or UPI verification (Razorpay "
            "webhook-ready architecture is prepared for future automated billing). "
            "Studio customer billing (owner to customer invoices) is strictly separated from SaaS "
            "platform billing (platform to studio subscriptions). "
            "All plan features and monthly quotas are enforced on the backend server. "
            "New approved studios start with a 14-day trial. If a subscription lapses into the "
            "7-day grace period, viewing historical records remains allowed while creating or "
            "editing records is blocked with 403 SUBSCRIPTION_READ_ONLY."
        ),
    },
    {
        "title": "Plan Feature Matrix & Limits",
        "category": "pricing",
        "source_type": "docs",
        "content_text": (
            "Feature access across Basic, Advanced, and Premium plans: "
            "All three plans (Basic, Advanced, Premium) include single Studio Owner login, "
            "Expenses tracking, Support Tickets desk, Dashboard, Customers, Services, Bookings, "
            "Orders, Payments, and A4 tax invoice preview. "
            "Advanced and Premium add 58mm and 80mm thermal receipt printing, PDF invoice downloads, "
            "and deeper customer and service-wise reports. "
            "Premium adds formula-safe CSV exports and custom branding metadata (studio logo and "
            "UPI QR upload metadata). "
            "Monthly usage quotas (bookings_monthly, orders_monthly, invoices_monthly) and total "
            "catalog/customer limits are checked atomically inside database transactions."
        ),
    },
    {
        "title": "India-First GST, INR Paise Math & April-March FY Numbering",
        "category": "gst_fy",
        "source_type": "docs",
        "content_text": (
            "PhotoStudio ERP is built India-first with INR currency stored as exact integer paise "
            "(minor units) to avoid floating-point rounding bugs. Tax calculations use Decimal with "
            "ROUND_HALF_UP precision. "
            "Intra-state studio bills automatically apply CGST + SGST; inter-state bills apply IGST "
            "based on studio settings and customer state code. "
            "Invoice numbering follows the Indian April-March financial year (for example, "
            "INV/2026-27/0042) and locks atomically via document_sequences when an invoice is issued "
            "or finalized. Once issued, tax invoices are immutable: unpaid invoices may be voided "
            "with a mandatory reason, and corrections use Credit Notes rather than deleting issued "
            "tax records. Studio legal name, GSTIN, bank details, and UPI ID are snapshotted onto "
            "each invoice at issue time."
        ),
    },
    {
        "title": "A4, 80mm & 58mm Thermal Print & PDF Architecture",
        "category": "product",
        "source_type": "docs",
        "content_text": (
            "Invoices support sandboxed HTML print previews and server-side PDF export across "
            "three @page presets: standard A4 tax invoices, 80mm thermal counter slips, and 58mm "
            "compact thermal receipts. PDFs are rendered using Jinja2 HTML templates and WeasyPrint "
            "with a strict SSRF-safe url_fetcher that blocks external and private IP fetches and "
            "disables JavaScript execution. A4 preview is available on Basic; 58mm/80mm thermal "
            "receipts and PDF downloads require Advanced or Premium plans. In production Linux "
            "containers, DejaVu/Noto fonts ensure crisp rendering of the Indian Rupee symbol (₹)."
        ),
    },
    {
        "title": "Bookings vs Orders Workflow",
        "category": "product",
        "source_type": "docs",
        "content_text": (
            "PhotoStudio ERP intentionally separates Bookings from Orders. "
            "Bookings represent future scheduled shoots or events (such as weddings, portraits, or "
            "pre-weddings) with multi-item packages, advance vs remaining paise calculation, "
            "reschedule/cancel tracking with mandatory reason, calendar date-range filtering, and "
            "non-blocking soft overlap conflict warnings. "
            "Orders represent actual execution and counter delivery work (for example, 20 Passport "
            "Photos + 1 8x10 Matte Frame) progressing through new, in_progress, ready, delivered, "
            "and cancelled states. Orders can be created standalone or linked directly to a Booking "
            "or Customer."
        ),
    },
    {
        "title": "Approval-Gated Onboarding & First Login",
        "category": "onboarding",
        "source_type": "docs",
        "content_text": (
            "New studios do not get immediate login access after submitting the registration form "
            "on /register. Submitting a signup creates a pending approval request in the database "
            "(HTTP 202 Accepted) with Argon2id-hashed password and issues zero JWT tokens or cookies. "
            "If the applicant tries to log in before review, the API returns 403 "
            "REGISTRATION_PENDING. Only after the Platform Owner reviews and approves the request "
            "are the studio tenant, single STUDIO_OWNER account, trial subscription, document "
            "sequences, and initial settings provisioned atomically—allowing first login. "
            "If a request is rejected, login remains blocked with 403 REGISTRATION_REJECTED and "
            "the safe rejection reason."
        ),
    },
    {
        "title": "Security, Multi-Tenant Isolation & Data Protection",
        "category": "security",
        "source_type": "docs",
        "content_text": (
            "PhotoStudio ERP stores all studios on MySQL 8.0+ InnoDB with strict defense-in-depth "
            "tenant isolation: every tenant-plane table carries tenant_id, composite (tenant_id, id) "
            "foreign keys prevent cross-tenant linking at the database level, and fail-closed "
            "SQLAlchemy ORM query guards enforce tenant scoping automatically. "
            "Client-supplied tenant_id values in headers or query parameters are never trusted and "
            "trigger TENANT_SPOOFING_DETECTED security audits. "
            "Authentication uses Argon2id password hashing, asymmetric EdDSA (Ed25519) JWTs with "
            "strictly separated audiences (photostudio-studio vs photostudio-admin), in-memory "
            "access tokens, rotated HttpOnly refresh cookies with reuse-family revocation, and "
            "CSRF double-submit protection. All sensitive actions write append-only redacted audit "
            "logs."
        ),
    },
    {
        "title": "Studio Expenses, Daily Cashbook, WhatsApp Follow-Ups & Support Desk",
        "category": "product",
        "source_type": "docs",
        "content_text": (
            "Studio Owners can log operating expenses (equipment_purchase, printing_material, "
            "frames_albums, rent, electricity, travel, internet, marketing, maintenance, other) "
            "with vendor name, integer-paise amount and tax, payment mode, and safe non-SVG bill "
            "metadata. Dashboard and Reports automatically compute estimated net profit as net "
            "collections minus expenses. The Daily Cashbook reconciles Cash, UPI, and Bank "
            "collections against expenses for any date. "
            "Pending dues and upcoming 7-day shoots offer one-click WhatsApp (wa.me) reminder links "
            "with no external WhatsApp Business API dependency. Approved owners can raise, reply "
            "to, and close issues directly through the in-app Support Tickets desk."
        ),
    },
    {
        "title": "Frequently Asked Questions (FAQ)",
        "category": "faq",
        "source_type": "docs",
        "content_text": (
            "Can staff or customers log in separately? No, MVP includes a single Studio Owner login "
            "per studio workspace. "
            "Are SVG logo or receipt uploads allowed? No, SVG uploads are blocked for XSS safety; "
            "only safe raster image metadata (PNG, JPG, WebP) within size limits is accepted. "
            "Can I use Dark Mode or change colors inside the portal? Yes, the Studio Owner "
            "dashboard supports Light and Dark mode plus 4 studio color themes saved locally in the "
            "browser without storing tokens or PII. "
            "What languages does the landing assistant support? English (en), Hindi (hi), and "
            "Marathi (mr) with optional browser speech output and voice input where supported. "
            "How do I contact support? Once approved, use the Support Tickets tab inside your "
            "Studio Owner dashboard or the Raise Ticket button in the header."
        ),
    },
)
