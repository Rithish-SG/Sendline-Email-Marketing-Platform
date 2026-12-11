# Sendline — Email Marketing Automation Platform

**Task ID:** `PY-AT-001` · **Student Code:** `DAS-AT-001`  
**Stack:** Python 3.13 / Flask 3.1 · SQLAlchemy 2.0 + Flask-Migrate (Alembic) · MySQL 8.x · Jinja2 + Bootstrap 5 + Chart.js · Flask-Mail · Pytest

Sendline is a consent-first B2B email marketing automation application featuring account-scoped subscriber management, CSV import validation, login-free unsubscribe handling, audience segmentation, sanitized starter and custom email templates, test-mode-guarded campaign delivery, open/click telemetry with accuracy caveats, reporting with CSV export, and multi-step automation sequences.

---

## 1. Prerequisites

- Python `3.10+` (verified on `Python 3.13.14`)
- MySQL `8.x` (optional SQLite local development fallback is enabled automatically when `DATABASE_URL` is omitted from `.env`)
- An SMTP relay or local catch-all test SMTP server (e.g., Mailpit / MailHog) for live email inspection; by default `.env.example` sets `MAIL_SUPPRESS_SEND=true` and `DEFAULT_TEST_MODE=true`.

---

## 2. Installation & Environment Setup

```powershell
# 1. Create and activate virtual environment
python -m venv .venv

# 2. Install dependencies (using python -m pip works even when pip.exe is restricted by policy)
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Copy environment template and edit secrets/DB URI
Copy-Item .env.example .env
```

> **Windows App Control Note:** `requirements.txt` pins `SQLAlchemy>=2.0.36,<2.1` so pure-Python wheels work on Windows hosts where unsigned `.pyd` Cython binaries are blocked by Application Control policies (`SQLAlchemy 2.0.59` pure-Python wheel).

### Key Environment Variables (`.env`)

| Variable | Description | Default |
| :--- | :--- | :--- |
| `SECRET_KEY` | Flask session & CSRF signing secret (required >= 32 chars, non-placeholder in production) | Dev fallback in development only |
| `APP_BASE_URL` | Absolute base URL for email unsubscribe & tracking links (`https://...` required in production) | `http://localhost:5000` |
| `DATABASE_URL` | MySQL 8.x SQLAlchemy URI (`mysql+pymysql://user:pass@host:3306/sendline_db?charset=utf8mb4`) | Falls back to `sqlite:///instance/sendline_dev.db` |
| `TEST_DATABASE_URL` | Isolated test database URI for `pytest` | `sqlite:///:memory:` |
| `MAIL_SERVER` / `MAIL_PORT` | SMTP host & port | `localhost` / `1025` |
| `MAIL_USERNAME` / `MAIL_PASSWORD` | SMTP credentials (never commit to Git) | Empty |
| `MAIL_SUPPRESS_SEND` | Suppress actual socket delivery in dry/local testing | `true` |
| `DEFAULT_TEST_MODE` | Redirects outgoing campaign/sequence mail to test inbox on new accounts | `true` |
| `DEFAULT_TEST_INBOX` | Default safety redirect address | `qa-inbox@example.com` |

---

## 3. Database Setup (MySQL 8.x & Alembic Migrations)

### Option A — MySQL 8.x via Alembic (Recommended)
1. Create the database in MySQL 8.x:
   ```sql
   CREATE DATABASE sendline_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```
2. Set `DATABASE_URL` in `.env` (e.g., `mysql+pymysql://root:your_password@localhost:3306/sendline_db?charset=utf8mb4`).
3. Verify connectivity and run migrations:
   ```powershell
   .venv\Scripts\python.exe -m flask --app run.py db-status
   .venv\Scripts\python.exe -m flask --app run.py db upgrade
   ```

### Option B — Direct MySQL Import via `database.sql`
Import the complete 16-table MySQL 8.x schema and synthetic sample records:
```bash
mysql -u root -p < database.sql
```
*(After importing `database.sql`, run `.venv\Scripts\python.exe scripts/seed_demo.py` or register a fresh user so password hashes are generated dynamically.)*

---

## 4. Running the Application & Workers

```powershell
# Seed clearly synthetic @example.com demo data (user: demo_user / pass: DemoPass123!)
.venv\Scripts\python.exe scripts/seed_demo.py

# Start the Flask web application
.venv\Scripts\python.exe run.py
```

### Scheduled Campaigns & Automation Sequences Worker
Scheduled campaigns and delayed automation sequence steps run through `SchedulerService` via either:
- **CLI / Cron / Windows Task Scheduler:**
  ```powershell
  .venv\Scripts\python.exe -m flask --app run.py run-scheduler
  # or:
  .venv\Scripts\python.exe scripts/run_scheduler.py
  ```
- **In-App Operator Trigger:** Click **"Run due scheduled sends"** on `/campaigns/` or **"Run due steps now"** on `/automations/`. Every execution logs a row in `scheduler_runs`.

---

## 5. Running Automated Tests

All tests execute against an isolated `TestingConfig` database (`TEST_DATABASE_URL`, defaulting to in-memory SQLite):

```powershell
.venv\Scripts\python.exe -m pytest -v
```

---

## 6. Project Structure

```text
app/
├── __init__.py             # App factory, blueprints, error handlers, CLI commands
├── extensions.py           # SQLAlchemy, Migrate, LoginManager, CSRFProtect, Mail
├── models/                 # 16 SQLAlchemy models (User, Subscriber, Segment, Template, Campaign, Tracking, Automation)
├── auth/                   # Register, login, POST logout, settings & diagnostics
├── dashboard/              # Overview metrics & /api/dashboard/performance
├── subscribers/            # Subscriber CRUD, CSV import/export, public /unsubscribe/<token>
├── segments/               # Segment CRUD & subscriber assignment
├── email_templates/        # Template CRUD, starter seeding, live sanitized preview
├── campaigns/              # Campaign builder, audience preview, test send, send, schedule
├── automations/            # Multi-step sequences, delays, enrollment progress & logs
├── analytics/              # Open/click tracking endpoints, reports & CSV export
└── services/               # csv_import, sanitizer, starter_templates, mailer, tracking, scheduler, automation
migrations/                 # Alembic migration revisions
scripts/                    # seed_demo.py and run_scheduler.py
tests/                      # Module-by-module pytest suites (Phases 2–7)
database.sql                # MySQL 8.x schema DDL + safe synthetic sample records
```

---

## 7. Production Configuration, Security & Known Limitations

- **Production Startup Guardrails (`FLASK_ENV=production`):** Startup validation refuses to boot unless `DATABASE_URL`, a strong non-placeholder `SECRET_KEY` (>= 32 characters), and a real HTTPS `APP_BASE_URL` (`https://your-real-domain.com`, non-localhost) are explicitly configured in the environment.
- **Consent & Unsubscribe:** Adding or importing contacts requires documented `consent_source` and opt-in attestation. CSV imports never silently re-subscribe `unsubscribed` contacts. Every outgoing campaign and sequence email injects sender identity, physical address notice, `List-Unsubscribe` header, and a login-free `/unsubscribe/<token>` link using `APP_BASE_URL`.
- **Test Mode Safety:** New accounts default to `test_mode_enabled = True`, rewriting SMTP delivery recipients to the configured test inbox.
- **Template XSS & SSTI Protection:** Campaign and template HTML is sanitized via `bleach` + `SafeEmailCSSSanitizer`, rendered inside sandboxed `<iframe sandbox="" srcdoc="...">` previews, and interpolated via an allowlisted regex placeholder function (never `render_template_string`).
- **CSV Formula Injection Defense:** Exported CSVs prefix cells beginning with `=`, `+`, `-`, `@`, `\t`, or `\r`.
- **Known Limitations (Honest Scope):**
  1. **Background Worker Model:** In environments without Redis/Celery, scheduled campaigns and delayed sequence steps are executed deterministically by running `scripts/run_scheduler.py` (via OS cron/Task Scheduler) or the UI **"Run due..."** controls rather than an always-on daemon.
  2. **Open Tracking Accuracy:** Open metrics rely on a 1×1 tracking pixel (`/t/o/<token>.gif`) and are estimates impacted by client image blocking and privacy proxies (e.g., Apple Mail Privacy Protection, Gmail image caching). Click redirects (`/t/c/...`) are verified server-side against pre-registered campaign links.
  3. **Local MySQL Execution:** The development/test verification in this workspace ran against SQLite fallback + in-memory `TestingConfig` because no local MySQL 8.x binary was installed on the host; Alembic migrations (`PKType` + `RichTextType`) and `database.sql` are authored for MySQL 8.x and require configuring `DATABASE_URL` in `.env` when connecting to a live MySQL instance.
