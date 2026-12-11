# Sendline — Complete Project & Handover Summary

**Task ID:** `PY-AT-001` · **Student Code:** `DAS-AT-001`  
**Workspace:** `d:\internship\Task 1`  
**Stack:** Python 3.13.14 · Flask 3.1.3 · SQLAlchemy 2.0.59 + Flask-Migrate 4.1.0 (Alembic) · MySQL 8.x (`database.sql`) / SQLite local fallback · Jinja2 + Bootstrap 5 + Chart.js · Flask-Mail 0.10.0 · Bleach 6.4.0 · Pytest 8.4.2

---

## 1. How to Run the Application (Step by Step)

### Quick Start (Local Development — Works Immediately)
The virtual environment (`.venv`), dependencies, database migrations (`113a542aa4ec`), and demo data are already set up in `d:\internship\Task 1`.

1. **Open PowerShell in the project folder:**
   ```powershell
   cd "d:\internship\Task 1"
   ```
2. **Optional — create `.env` if you have not yet:**
   ```powershell
   Copy-Item .env.example .env
   ```
   *(If you leave `DATABASE_URL` unset or keep no `.env`, the app defaults to `instance/sendline_dev.db` SQLite fallback with `MAIL_SUPPRESS_SEND=true` and `DEFAULT_TEST_MODE=true`.)*
3. **Ensure migrations & synthetic demo seed are applied:**
   ```powershell
   .venv\Scripts\python.exe -m flask --app run.py db upgrade
   .venv\Scripts\python.exe scripts/seed_demo.py
   ```
4. **Start the Flask server:**
   ```powershell
   .venv\Scripts\python.exe run.py
   ```
5. **Open in your browser:**
   - Visit `http://127.0.0.1:5000`
   - **Demo Login Credentials:**
     - **Username / Email:** `demo_user` or `demo@example.com`
     - **Password:** `DemoPass123!`
   - Or click **Create an account** on `/auth/register` to start with a clean workspace and 3 auto-seeded starter templates.

### Running with MySQL 8.x
1. Create the MySQL database:
   ```sql
   CREATE DATABASE sendline_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```
2. Edit `.env` and set `DATABASE_URL`:
   ```env
   DATABASE_URL=mysql+pymysql://root:your_password@localhost:3306/sendline_db?charset=utf8mb4
   ```
3. Run Alembic migrations (or import `database.sql` directly into MySQL):
   ```powershell
   .venv\Scripts\python.exe -m flask --app run.py db-status
   .venv\Scripts\python.exe -m flask --app run.py db upgrade
   .venv\Scripts\python.exe scripts/seed_demo.py
   ```

### Running Scheduled Campaigns & Automation Sequences
Scheduled campaigns and delayed automation steps execute deterministically through `SchedulerService`:
- **CLI Worker:**
  ```powershell
  .venv\Scripts\python.exe scripts/run_scheduler.py
  # or:
  .venv\Scripts\python.exe -m flask --app run.py run-scheduler
  ```
- **In-App Controls:** Click **Run due scheduled sends** on `/campaigns/` or **Run due steps now** on `/automations/`.

### Running the Automated Test Suite
```powershell
.venv\Scripts\python.exe -m pytest -v
```

> **Windows Environment Note:** On hosts where `pip.exe` or unsigned `.pyd` extensions are blocked by Windows Application Control, run package/CLI commands through `.venv\Scripts\python.exe -m ...`. `requirements.txt` pins `SQLAlchemy>=2.0.36,<2.1` so pure-Python SQLAlchemy runs without Cython `.pyd` dependencies.

---

## 2. Complete Summary of What Was Built (Phases 1–7)

### Phase 1 — Architecture, MySQL Schema & UI Design System
- Inspected the host environment (`Python 3.13.14`, `git 2.55.0`, pure-Python pip usage, absence of local MySQL binaries).
- Designed a 16-table MySQL 8.x schema resolving handover gaps:
  - Per-account `(user_id, email)` uniqueness on `subscribers` instead of global uniqueness.
  - Dedicated `campaign_recipients` state/error model (`pending`, `sending`, `sent`, `failed`, `skipped_unsubscribed`, `skipped_ineligible`) with `uq_campaign_recipient` duplicate-send prevention.
  - Pre-registered `campaign_tracked_links` preventing open-redirect vulnerabilities.
  - Explicit `sequence_enrollments` and `sequence_execution_logs` for step-by-step automation tracking.
- Established a calm B2B SaaS UI design system (`#F7F7F5` canvas, `#FFFFFF` surfaces, `#0F172A` ink text, `#2563EB` accent, semantic status badges, fixed `240px` desktop sidebar, `< 992px` collapsible mobile drawer).

### Phase 2 — Foundation, Migrations, Shell, Auth & Settings (`8/8` tests)
- Built `create_app()` factory ([app/__init__.py](app/__init__.py)), extensions ([app/extensions.py](app/extensions.py)), environment config ([config.py](config.py)), and `PKType` (`BIGINT` on MySQL / `INTEGER` on SQLite) in [app/models/base.py](app/models/base.py).
- Built `User` and `UserSettings` ([app/models/user.py](app/models/user.py)) with Werkzeug password hashing.
- Implemented registration (`/auth/register`), username/email login with open-redirect protection (`/auth/login`), CSRF-protected `POST` sign-out (`/auth/logout`), and `/settings` (Sender Identity & Physical Address, SMTP Test Mode & Tracking toggles, Password Change, and secret-free Environment/SMTP diagnostics).
- Built reusable design system CSS ([tokens.css](app/static/css/tokens.css), [components.css](app/static/css/components.css), [app.css](app/static/css/app.css)), JS helpers ([app.js](app/static/js/app.js)), layouts ([base.html](app/templates/layouts/base.html), [auth.html](app/templates/layouts/auth.html)), Jinja macros ([macros.html](app/templates/components/macros.html)), and custom `403`/`404`/`500` error pages.

### Phase 3 — Subscribers, Consent, CSV Import, Unsubscribe & Segments (`5/5` tests)
- Created `Subscriber`, `Segment`, and `SubscriberSegment` ([app/models/subscriber.py](app/models/subscriber.py)).
- Implemented subscriber CRUD (`/subscribers/`), search, status/segment filters, sorting, pagination, explicit opt-in consent source & confirmation enforcement, and deactivate/reactivate actions.
- Implemented bounded UTF-8 CSV importer ([app/services/csv_import.py](app/services/csv_import.py)) with size/row caps, opt-in attestation, intra-file & DB deduplication, strict preservation of already-unsubscribed contacts, downloadable sample CSV, and formula-injection-safe CSV export ([app/services/sanitizer.py](app/services/sanitizer.py)).
- Implemented login-free public one-click unsubscribe (`/unsubscribe/<token>`).
- Implemented Segments CRUD (`/segments/`) with SQL-computed total & eligible member counts and multi-subscriber assignment/removal.

### Phase 4 — Email Templates & Safe Preview (`3/3` tests)
- Created `EmailTemplate` ([app/models/template.py](app/models/template.py)) using `MEDIUMTEXT` on MySQL.
- Implemented `sanitize_email_html` & `SafeEmailCSSSanitizer` using `bleach`, `html_to_plain_text` auto-extraction, and `render_safe_placeholders` (allowlisted `{{token}}` substitution with HTML escaping and zero Jinja `render_template_string` SSTI risk).
- Created 3 starter B2B templates ([app/services/starter_templates.py](app/services/starter_templates.py)) auto-seeded on user registration and restorable from `/templates/`.
- Built Templates CRUD (`/templates/`), live server-rendered preview (`/templates/preview-render`), template duplication, and `<iframe sandbox="" srcdoc="...">` Desktop/Mobile & Plain-Text preview.

### Phase 5 — Campaigns, Audience Preview, SMTP Test/Live Delivery & Scheduler (`4/4` tests)
- Created `Campaign`, `CampaignRecipient`, and `SchedulerRun` ([app/models/campaign.py](app/models/campaign.py)).
- Built delivery service ([app/services/mailer.py](app/services/mailer.py)) enforcing `UserSettings.test_mode_enabled` redirect by default, injecting sender identity, physical address notice, unsubscribe link, and `List-Unsubscribe` header, skipping unsubscribed/inactive contacts, and isolating per-recipient SMTP errors.
- Built deterministic `SchedulerService` ([app/services/scheduler.py](app/services/scheduler.py), [scripts/run_scheduler.py](scripts/run_scheduler.py), `flask run-scheduler`, and manual UI trigger).
- Built Campaigns CRUD (`/campaigns/`), template payload prefill (`/campaigns/template-payload/<id>`), audience eligibility breakdown, `[TEST PREVIEW]` test send, explicit confirmation-gated delivery, future UTC scheduling, pause/resume/cancel lifecycle, and recipient delivery status table.

### Phase 6 — Tracking, Live Dashboard Analytics & Reports (`2/2` tests)
- Created `CampaignTrackedLink`, `CampaignOpen`, and `CampaignClick` ([app/models/tracking.py](app/models/tracking.py)).
- Built tracking instrumentation ([app/services/tracking.py](app/services/tracking.py)): rewrites campaign links to `/t/c/<recipient_token>/<link_token>` (leaving `/unsubscribe/` unproxied), injects 1×1 GIF pixel (`/t/o/<recipient_token>.gif`), classifies coarse proxy/client families without raw IP harvesting, and validates redirects strictly against pre-registered campaign links (`404` otherwise).
- Connected live DB metrics & Chart.js ([charts.js](app/static/js/charts.js)) to Dashboard (`/`, `/api/dashboard/performance?range=7d|30d|90d`) and built Campaign Reports (`/reports/`, `/reports/campaigns/<id>`, `/reports/campaigns/<id>/export.csv`) with explicit image-blocking & proxy accuracy caveats.

### Phase 7 — Automation Sequences, Demo Seeder, MySQL Dump & Docs (`3/3` tests)
- Created `AutomationSequence`, `SequenceEmail`, `SequenceEnrollment`, and `SequenceExecutionLog` ([app/models/automation.py](app/models/automation.py)).
- Built automation engine ([app/services/automation.py](app/services/automation.py)) supporting `subscriber_added`, `segment_joined`, and `manual_enroll` triggers, ordered steps with configurable delays, test-mode/compliance footer enforcement, and automatic exit (`exited_unsubscribed`) on opt-out.
- Built Automations UI (`/automations/`) with step builder, template prefill, manual enrollment, subscriber progress tracking, and execution log audit.
- Created synthetic demo seeder ([scripts/seed_demo.py](scripts/seed_demo.py)), full MySQL 8.x schema + sample dump ([database.sql](database.sql)), [README.md](README.md), [PROJECT_REPORT.md](PROJECT_REPORT.md), and [PROGRESS.md](PROGRESS.md).

### Production Readiness Hardening (`6/6` tests · `tests/test_production_readiness.py`)
- Updated `config.py` and `app/__init__.py` so `FLASK_ENV=production` refuses to start without an explicit strong `SECRET_KEY` (>= 32 chars, no placeholder/dev values) and an explicit valid `https://` non-localhost `APP_BASE_URL` (with trailing slashes normalized).
- Updated `build_external_unsubscribe_url()` (`app/services/mailer.py`) and `build_external_tracking_open_url()` / `build_external_tracking_click_url()` (`app/services/tracking.py`) to share `build_external_url()`, using `APP_BASE_URL` consistently in both HTTP request and CLI/scheduler contexts.
- Hardened `/automations/run-due` (`app/automations/routes.py`) to redirect directly to `url_for("automations.index")`, rejecting external `Referer` redirects.
- Updated `.env.example`, `.gitignore`, and `README.md`, and generated a clean GitHub-ready submission archive (`sendline_submission.zip`) excluding `.venv/`, `instance/`, `__pycache__/`, `.pytest_cache/`, `*.pyc`, `*.db`, and `.env`.

---

## 3. Database Migrations History (`migrations/versions/`)

| Revision | Description | Tables Created |
| :--- | :--- | :--- |
| `8929276a51b1` | Initial users & settings | `users`, `user_settings` |
| `5e0d33766dd3` | Subscribers & segments | `subscribers`, `segments`, `subscriber_segments` |
| `3af1b0e87e98` | Email templates | `email_templates` |
| `f453893428df` | Campaigns & scheduler | `campaigns`, `campaign_recipients`, `scheduler_runs` |
| `2bd7294e85ce` | Tracking & analytics | `campaign_tracked_links`, `campaign_opens`, `campaign_clicks` |
| `113a542aa4ec` | Automation sequences (`head`) | `automation_sequences`, `sequence_emails`, `sequence_enrollments`, `sequence_execution_logs` |

---

## 4. Complete Application Routes

| Module | Routes |
| :--- | :--- |
| **Auth & Settings** | `GET/POST /auth/register`, `GET/POST /auth/login`, `POST /auth/logout`, `GET/POST /settings` |
| **Dashboard** | `GET /`, `GET /api/dashboard/performance` |
| **Subscribers & Unsubscribe** | `GET /subscribers/`, `GET/POST /subscribers/new`, `GET/POST /subscribers/<id>/edit`, `POST /subscribers/<id>/status`, `POST /subscribers/<id>/delete`, `GET/POST /subscribers/import`, `GET /subscribers/import/sample.csv`, `GET /subscribers/export.csv`, `GET/POST /unsubscribe/<token>` (public) |
| **Segments** | `GET /segments/`, `GET/POST /segments/new`, `GET /segments/<id>`, `GET/POST /segments/<id>/edit`, `POST /segments/<id>/members/add`, `POST /segments/<id>/members/<sub_id>/remove`, `POST /segments/<id>/delete` |
| **Templates** | `GET /templates/`, `POST /templates/load-starters`, `GET/POST /templates/new`, `GET /templates/<id>`, `GET/POST /templates/<id>/edit`, `POST /templates/preview-render`, `POST /templates/<id>/duplicate`, `POST /templates/<id>/delete` |
| **Campaigns** | `GET /campaigns/`, `GET /campaigns/template-payload/<id>`, `GET/POST /campaigns/new`, `GET /campaigns/<id>`, `GET/POST /campaigns/<id>/edit`, `POST /campaigns/<id>/test-send`, `POST /campaigns/<id>/send`, `POST /campaigns/<id>/schedule`, `POST /campaigns/<id>/pause`, `POST /campaigns/<id>/resume`, `POST /campaigns/<id>/cancel`, `POST /campaigns/<id>/delete`, `POST /campaigns/run-scheduler` |
| **Tracking & Reports** | `GET /t/o/<token>.gif` (public), `GET /t/c/<rec_token>/<link_token>` (public), `GET /reports/`, `GET /reports/campaigns/<id>`, `GET /reports/campaigns/<id>/export.csv` |
| **Automations** | `GET /automations/`, `GET/POST /automations/new`, `GET /automations/<id>`, `GET/POST /automations/<id>/edit`, `POST /automations/<id>/toggle`, `POST /automations/<id>/steps/add`, `POST /automations/<id>/steps/<step_id>/delete`, `POST /automations/<id>/enroll`, `POST /automations/<id>/delete`, `POST /automations/run-due` |

---

## 5. Verification & Remaining Manual Handover Items

- **Automated Test Suite:** `31/31` pytest tests pass across Phases 2–7 and Production Readiness (`tests/test_phase2_auth_settings.py` through `tests/test_phase7_automations_and_qa.py`, plus `tests/test_production_readiness.py`).
- **Pending Manual Tasks for Final Internship Submission:**
  1. Start the app locally (`.venv\Scripts\python.exe run.py`) and capture the **7 genuine browser screenshots** (Dashboard, Subscribers, Segments, Templates, Campaign Creation, Campaign Report, Mobile Layout) and **3–5 minute demo video**.
  2. Configure `DATABASE_URL` in `.env` if you are demonstrating against a live MySQL 8.x server (`flask --app run.py db upgrade` or import `database.sql`).
