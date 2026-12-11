# Sendline — Milestone Progress Checklist

**Task ID:** `PY-AT-001` · **Student Code:** `DAS-AT-001`

## Phase Status Overview

| Phase | Milestone | Status | Test Coverage |
| :--- | :--- | :--- | :--- |
| **Phase 1** | Architecture, 16-table MySQL 8.x schema, UI design system & layout preview | **Completed & Approved** | Design & schema reviewed |
| **Phase 2** | Project scaffold, Alembic migrations, design system CSS/shell, Auth & Settings | **Completed & Tested** | `8/8` pytest cases passing (`tests/test_phase2_auth_settings.py`) |
| **Phase 3** | Subscribers, consent tracking, CSV import, public unsubscribe & Segments | **Completed & Tested** | `5/5` pytest cases passing (`tests/test_phase3_subscribers_segments.py`; `13/13` total) |
| **Phase 4** | Email templates, starter library, HTML sanitization & sandboxed preview | **Completed & Tested** | `3/3` pytest cases passing (`tests/test_phase4_templates.py`; `16/16` total) |
| **Phase 5** | Campaigns, audience preview, test send, SMTP delivery & scheduler | **Completed & Tested** | `4/4` pytest cases passing (`tests/test_phase5_campaigns.py`; `20/20` total) |
| **Phase 6** | Tracking pixel/links, live DB Dashboard, Campaign Reports & CSV export | **Completed & Tested** | `2/2` pytest cases passing (`tests/test_phase6_analytics.py`; `22/22` total) |
| **Phase 7** | Automation sequences MVP, demo seeder, `database.sql`, QA & README | **Completed & Tested** | `3/3` pytest cases passing (`tests/test_phase7_automations_and_qa.py`; `25/25` baseline) |
| **Hardening** | Production `SECRET_KEY` & `APP_BASE_URL` checks, URL builder, scheduler redirect fix & clean submission bundle | **Completed & Tested** | `6/6` pytest cases passing (`tests/test_production_readiness.py`; **`31/31` total**) |

---

## Feature-Level Breakdown

### Completed & Tested (Phase 2)
- [x] Python 3.13 virtual environment (`.venv`) + pure-Python SQLAlchemy 2.0.59 compatibility fix (`SQLAlchemy>=2.0.36,<2.1` for Windows App Control)
- [x] `config.py`, `.env.example`, `.gitignore`, `app/__init__.py`, `app/extensions.py`
- [x] `User` and `UserSettings` models (`app/models/user.py`) with `PKType` (`BIGINT` on MySQL / `INTEGER` on SQLite)
- [x] Flask-Migrate / Alembic initialization and initial migration (`migrations/versions/8929276a51b1_initial_users_and_user_settings_schema.py`)
- [x] Design system (`tokens.css`, `components.css`, `app.css`, `app.js`) and responsive app shell (`layouts/base.html`, `layouts/auth.html`, `components/macros.html`)
- [x] Registration, Sign-in (username or email, open-redirect protection), CSRF-protected POST Sign-out
- [x] Settings page (`/settings`): Sender Identity & Compliance Address, Delivery Safety (`test_mode_enabled` default True + `test_recipient_email` validation) & Tracking toggles, Password change, read-only Environment/SMTP diagnostics
- [x] Overview (`/`) grounded in real DB state (`0` baseline + live Delivery Readiness checks, zero fake metrics)
- [x] Custom `403`, `404`, `500` error pages

### Completed & Tested (Phase 3)
- [x] `Subscriber`, `Segment`, and `SubscriberSegment` models (`app/models/subscriber.py`) + Alembic migration `5e0d33766dd3`
- [x] Account-scoped `(user_id, email)` and `(user_id, name)` uniqueness + strict cross-account 404 isolation
- [x] Subscribers CRUD (`/subscribers`, `/subscribers/new`, `/subscribers/<id>/edit`, `/subscribers/<id>/status`, `/subscribers/<id>/delete`) with search, status filter, segment filter, sorting, and pagination
- [x] Bounded UTF-8 CSV import (`/subscribers/import`) + downloadable sample template + opt-in attestation + intra-file/DB deduplication + unsubscribed preservation + formula-injection-safe CSV export (`/subscribers/export.csv`)
- [x] Public login-free one-click unsubscribe (`/unsubscribe/<token>`) immediately blocking future campaign eligibility
- [x] Segments CRUD (`/segments`, `/segments/new`, `/segments/<id>`, `/segments/<id>/edit`, `/segments/<id>/delete`) + multi-select subscriber assignment and member removal
- [x] Overview dashboard connected to live DB active subscriber and segment counts + active sidebar navigation

### Completed & Tested (Phase 4)
- [x] `EmailTemplate` model (`app/models/template.py`) + Alembic migration `3af1b0e87e98`
- [x] `SafeEmailCSSSanitizer` & `sanitize_email_html` (`app/services/sanitizer.py`) stripping scripts/event handlers/unsafe URIs while preserving safe inline CSS & allowlisted placeholders (`{{first_name}}`, `{{unsubscribe_url}}`, etc.)
- [x] Safe placeholder interpolation (`render_safe_placeholders`, zero Jinja `render_template_string` SSTI risk) & HTML-to-plain-text extraction (`html_to_plain_text`)
- [x] 3 starter B2B templates (`app/services/starter_templates.py`) auto-seeded on registration and idempotently restorable
- [x] Templates CRUD, duplicate, search/category filter, live server-rendered preview (`/templates/preview-render`), and sandboxed `iframe` preview (`/templates/<id>`) with Desktop/Mobile width & Plain-Text view toggles
- [x] `Templates` activated in sidebar navigation & Dashboard readiness checklist

### Completed & Tested (Phase 5)
- [x] `Campaign`, `CampaignRecipient`, and `SchedulerRun` models (`app/models/campaign.py`) + Alembic migration `f453893428df`
- [x] Explicit `Campaign.recipients` relationship + `uq_campaign_recipient (campaign_id, subscriber_id)` duplicate-send prevention + real per-recipient status/error model
- [x] Mailer service (`app/services/mailer.py`) with Flask-Mail SMTP delivery, mandatory test-mode recipient redirection (`test_mode_enabled`), compliance footer & `List-Unsubscribe` header injection, and partial failure isolation
- [x] Scheduler abstraction (`app/services/scheduler.py`, `scripts/run_scheduler.py`, `flask run-scheduler` CLI, and manual UI trigger)
- [x] Campaigns CRUD, template payload prefill, audience eligibility breakdown, sandboxed preview, test send, explicit confirmation-gated send, future UTC scheduling, pause/resume/cancel, and recipient delivery status table
- [x] `Campaigns` activated in sidebar navigation and live `Campaigns Sent` / `Emails Delivered` / `Recent Campaigns` connected to Overview dashboard

### Completed & Tested (Phase 6)
- [x] `CampaignTrackedLink`, `CampaignOpen`, and `CampaignClick` models (`app/models/tracking.py`) + Alembic migration `2bd7294e85ce`
- [x] Tracking service (`app/services/tracking.py`): link rewriting (`rewrite_tracked_links`), 1×1 GIF pixel injection (`inject_open_tracking_pixel`), privacy-preserving client/proxy classification, and safe pre-registered click redirect verification (blocks open redirects)
- [x] Public tracking endpoints (`/t/o/<token>.gif` and `/t/c/<recipient_token>/<link_token>`) respecting `UserSettings.track_opens` & `track_clicks`
- [x] Live Dashboard analytics (`app/dashboard/routes.py`, `/api/dashboard/performance`, `app/static/js/charts.js`) with real `Est. Open Rate`, `Click Rate`, Chart.js range switching (`7d`/`30d`/`90d`), empty states, and accuracy caveats
- [x] Campaign Reports (`/reports/`, `/reports/campaigns/<id>`, `/reports/campaigns/<id>/export.csv`) with Chart.js outcome breakdown, tracked link stats, recipient filter tabs, and formula-safe CSV export
- [x] `Reports` activated in sidebar navigation

### Completed & Tested (Phase 7)
- [x] `AutomationSequence`, `SequenceEmail`, `SequenceEnrollment`, and `SequenceExecutionLog` models (`app/models/automation.py`) + Alembic migration `113a542aa4ec`
- [x] Automation engine (`app/services/automation.py`) with delay scheduling, `subscriber_added` / `segment_joined` / `manual_enroll` triggers, compliance footer & test-mode enforcement, and automatic unsubscribe exit protection
- [x] Unified `SchedulerService` (`app/services/scheduler.py`, `scripts/run_scheduler.py`, `flask run-scheduler`) executing both due scheduled campaigns and due sequence steps
- [x] Automations UI (`/automations`, `/automations/new`, `/automations/<id>`) with ordered steps builder, template pre-fill, manual enroll, live enrollment progress, and execution log audit
- [x] Idempotent synthetic demo seeder (`scripts/seed_demo.py`, `flask seed-demo`), MySQL 8.x schema + sample dump (`database.sql`), and comprehensive `README.md` with known-limitations & troubleshooting
- [x] All 8 primary navigation items live and verified with zero placeholder links remaining

### Completed & Tested (Production Readiness & Submission Hardening)
- [x] Strict startup validation for production `SECRET_KEY` (rejects empty/default/placeholder/short secrets without revealing secret value)
- [x] `APP_BASE_URL` configuration & HTTPS production validation (`config.py`, `app/__init__.py`, `.env.example`, `README.md`)
- [x] Shared `build_external_url` helper used by `build_external_unsubscribe_url`, `build_external_tracking_open_url`, and `build_external_tracking_click_url` across HTTP request and CLI/scheduler contexts
- [x] Hardened `/automations/run-due` to redirect strictly to `url_for("automations.index")`, ignoring external `Referer` headers
- [x] Verified `.gitignore` exclusions and prepared clean GitHub-ready submission archive (`sendline_submission.zip`)
- [x] Added `tests/test_production_readiness.py` (`6/6` passing, `31/31` total regression suite passing)
