# Project Report — Sendline Email Marketing Automation Platform

**Task ID:** `PY-AT-001` · **Student Code:** `DAS-AT-001`

---

## 1. Objective
Build a consent-first, multi-user email marketing automation web application using Python/Flask and MySQL 8.x that enables authenticated operators to manage opted-in contacts, organize segments, author sanitized email templates, compose and safely test/send campaigns, measure engagement with transparent accuracy notes, and automate multi-step follow-up sequences.

## 2. Technology Stack
- **Backend:** Python 3.13.14, Flask 3.1.3, Flask-SQLAlchemy 3.1.1, SQLAlchemy 2.0.59, Flask-Migrate 4.1.0 (Alembic), Flask-Login 0.6.3, Flask-WTF 1.3.0, Flask-Mail 0.10.0, Bleach 6.4.0, PyMySQL 1.2.4.
- **Database:** MySQL 8.x target schema (`database.sql` + Alembic `PKType` & `RichTextType` dialect variants supporting SQLite dev/test execution).
- **Frontend:** Server-rendered Jinja2 templates, Bootstrap 5 foundation customized with custom CSS design tokens (`tokens.css`, `components.css`, `app.css`), Chart.js for data-driven charts, and vanilla JavaScript (`app.js`, `charts.js`).
- **Testing:** Pytest 8.4.2 with Flask `test_client()` and isolated `TestingConfig`.

## 3. Core Implemented Features
1. **Authentication & Workspace Settings:** Registration with Werkzeug password hashing, email/username login with open-redirect validation, CSRF-protected POST sign-out, sender identity & physical mailing address compliance configuration, and default-enabled SMTP Test Mode redirection.
2. **Subscribers, Consent & Public Unsubscribe:** Account-scoped subscriber CRUD, search/filter/sort/pagination, required opt-in consent source & attestation, bounded UTF-8 CSV import with intra-file/DB deduplication and preservation of unsubscribed statuses, formula-neutralized CSV export, and login-free `/unsubscribe/<token>`.
3. **Segments:** Named segments scoped per account with SQL-calculated total and eligible member counts and multi-subscriber assignment/removal.
4. **Templates & Safety:** 3 starter templates auto-seeded per account, template CRUD & duplication, `bleach` + `SafeEmailCSSSanitizer` HTML cleaning, plain-text auto-generation, allowlisted `{{token}}` rendering (zero Jinja `render_template_string` SSTI risk), and `<iframe sandbox="">` live preview.
5. **Campaigns, Test Mode & Scheduling:** Campaign builder with template prefill, audience eligibility vs. suppression preview, `[TEST PREVIEW]` test send, explicit confirmation-gated delivery, `test_mode_enabled` redirect enforcement, `uq_campaign_recipient` duplicate-send guard, future UTC scheduling, pause/resume/cancel lifecycle, and `SchedulerService` (`scripts/run_scheduler.py` / `flask run-scheduler` / manual UI trigger).
6. **Tracking & Reporting:** Link click rewriting against pre-registered `CampaignTrackedLink` records (`/t/c/...`), 1×1 GIF open pixel (`/t/o/...`) with coarse proxy classification, Chart.js Dashboard & Campaign Reports, and CSV report export.
7. **Automation Sequences:** Multi-step sequences supporting `subscriber_added`, `segment_joined`, and `manual_enroll` triggers, configurable delays (`minutes`/`hours`/`days`), per-subscriber `SequenceEnrollment` progress, `SequenceExecutionLog` audit trail, and automatic exit on unsubscribe.

## 4. Database Design Summary
The schema spans **16 tables** across 6 Alembic migrations (`users`, `user_settings`, `subscribers`, `segments`, `subscriber_segments`, `email_templates`, `campaigns`, `campaign_recipients`, `campaign_tracked_links`, `campaign_opens`, `campaign_clicks`, `automation_sequences`, `sequence_emails`, `sequence_enrollments`, `sequence_execution_logs`, and `scheduler_runs`). Key improvements over a naive schema include per-user email uniqueness `(user_id, email)`, explicit per-recipient delivery state & error columns with unique `(campaign_id, subscriber_id)`, pre-registered click URLs to prevent open redirects, and step-level enrollment tracking.

## 5. Verification & Outcomes
- **Automated Regression Suite:** `25/25` pytest cases pass across `tests/test_phase2_auth_settings.py` through `tests/test_phase7_automations_and_qa.py`.
- **Key Learning Outcomes:** Designing multi-tenant isolation consistently across queries, balancing realistic email HTML previewing with XSS/SSTI defenses, enforcing consent/unsubscribe invariants across CSV imports and automations, and structuring deterministic background workers with transparent operator diagnostics.
