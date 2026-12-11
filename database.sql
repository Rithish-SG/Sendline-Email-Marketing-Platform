-- ============================================================================
-- Sendline — Email Marketing Automation Platform (PY-AT-001 / DAS-AT-001)
-- MySQL 8.x Schema & Safe Synthetic Demo Seed (No Real Personal Data)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS sendline_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE sendline_db;

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS sequence_execution_logs;
DROP TABLE IF EXISTS sequence_enrollments;
DROP TABLE IF EXISTS sequence_emails;
DROP TABLE IF EXISTS automation_sequences;
DROP TABLE IF EXISTS campaign_clicks;
DROP TABLE IF EXISTS campaign_opens;
DROP TABLE IF EXISTS campaign_tracked_links;
DROP TABLE IF EXISTS campaign_recipients;
DROP TABLE IF EXISTS campaigns;
DROP TABLE IF EXISTS scheduler_runs;
DROP TABLE IF EXISTS email_templates;
DROP TABLE IF EXISTS subscriber_segments;
DROP TABLE IF EXISTS segments;
DROP TABLE IF EXISTS subscribers;
DROP TABLE IF EXISTS user_settings;
DROP TABLE IF EXISTS users;

SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE users (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  username VARCHAR(80) NOT NULL,
  email VARCHAR(255) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  full_name VARCHAR(120) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_users_username (username),
  UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE user_settings (
  user_id BIGINT UNSIGNED NOT NULL,
  sender_name VARCHAR(120) NOT NULL DEFAULT 'Sendline Sender',
  reply_to_email VARCHAR(255) NULL,
  company_name VARCHAR(150) NULL,
  physical_address VARCHAR(255) NULL,
  test_mode_enabled TINYINT(1) NOT NULL DEFAULT 1,
  test_recipient_email VARCHAR(255) NULL,
  track_opens TINYINT(1) NOT NULL DEFAULT 1,
  track_clicks TINYINT(1) NOT NULL DEFAULT 1,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id),
  CONSTRAINT fk_user_settings_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE subscribers (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NOT NULL,
  email VARCHAR(255) NOT NULL,
  first_name VARCHAR(100) NULL,
  last_name VARCHAR(100) NULL,
  company VARCHAR(150) NULL,
  status ENUM('subscribed', 'unsubscribed', 'inactive', 'bounced') NOT NULL DEFAULT 'subscribed',
  consent_source VARCHAR(150) NOT NULL,
  consent_granted TINYINT(1) NOT NULL DEFAULT 1,
  consent_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  unsubscribe_token VARCHAR(64) NOT NULL,
  subscribed_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP,
  unsubscribed_at DATETIME NULL,
  unsubscribe_reason VARCHAR(255) NULL,
  notes TEXT NULL,
  is_sample_data TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_subscribers_user_email (user_id, email),
  UNIQUE KEY uq_subscribers_unsubscribe_token (unsubscribe_token),
  KEY ix_subscribers_user_status (user_id, status),
  KEY ix_subscribers_created (user_id, created_at),
  CONSTRAINT fk_subscribers_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE segments (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NOT NULL,
  name VARCHAR(120) NOT NULL,
  description VARCHAR(500) NULL,
  is_sample_data TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_segments_user_name (user_id, name),
  CONSTRAINT fk_segments_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE subscriber_segments (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  subscriber_id BIGINT UNSIGNED NOT NULL,
  segment_id BIGINT UNSIGNED NOT NULL,
  added_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_sub_seg (subscriber_id, segment_id),
  KEY ix_sub_seg_segment (segment_id),
  CONSTRAINT fk_sub_seg_subscriber FOREIGN KEY (subscriber_id) REFERENCES subscribers (id) ON DELETE CASCADE,
  CONSTRAINT fk_sub_seg_segment FOREIGN KEY (segment_id) REFERENCES segments (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE email_templates (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NOT NULL,
  name VARCHAR(150) NOT NULL,
  category VARCHAR(60) NOT NULL DEFAULT 'general',
  subject VARCHAR(255) NOT NULL,
  preheader VARCHAR(255) NULL,
  html_body MEDIUMTEXT NOT NULL,
  text_body MEDIUMTEXT NOT NULL,
  is_starter TINYINT(1) NOT NULL DEFAULT 0,
  is_sample_data TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_templates_user_name (user_id, name),
  KEY ix_templates_user_category (user_id, category),
  CONSTRAINT fk_templates_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE campaigns (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NOT NULL,
  template_id BIGINT UNSIGNED NULL,
  segment_id BIGINT UNSIGNED NULL,
  audience_type ENUM('all_subscribed', 'segment') NOT NULL DEFAULT 'segment',
  name VARCHAR(180) NOT NULL,
  subject VARCHAR(255) NOT NULL,
  preheader VARCHAR(255) NULL,
  sender_name VARCHAR(120) NULL,
  reply_to VARCHAR(255) NULL,
  html_body MEDIUMTEXT NOT NULL,
  text_body MEDIUMTEXT NOT NULL,
  status ENUM('draft', 'scheduled', 'sending', 'sent', 'paused', 'cancelled', 'failed') NOT NULL DEFAULT 'draft',
  send_mode ENUM('test', 'live') NOT NULL DEFAULT 'test',
  scheduled_at DATETIME NULL,
  sent_at DATETIME NULL,
  completed_at DATETIME NULL,
  total_recipients INT UNSIGNED NOT NULL DEFAULT 0,
  sent_count INT UNSIGNED NOT NULL DEFAULT 0,
  failed_count INT UNSIGNED NOT NULL DEFAULT 0,
  skipped_count INT UNSIGNED NOT NULL DEFAULT 0,
  unique_opens INT UNSIGNED NOT NULL DEFAULT 0,
  total_opens INT UNSIGNED NOT NULL DEFAULT 0,
  unique_clicks INT UNSIGNED NOT NULL DEFAULT 0,
  total_clicks INT UNSIGNED NOT NULL DEFAULT 0,
  is_sample_data TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_campaigns_user_status (user_id, status),
  KEY ix_campaigns_scheduled (status, scheduled_at),
  KEY ix_campaigns_created (user_id, created_at),
  CONSTRAINT fk_campaigns_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT fk_campaigns_template FOREIGN KEY (template_id) REFERENCES email_templates (id) ON DELETE SET NULL,
  CONSTRAINT fk_campaigns_segment FOREIGN KEY (segment_id) REFERENCES segments (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE campaign_recipients (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  campaign_id BIGINT UNSIGNED NOT NULL,
  subscriber_id BIGINT UNSIGNED NOT NULL,
  recipient_email VARCHAR(255) NOT NULL,
  delivered_to_email VARCHAR(255) NULL,
  tracking_token VARCHAR(64) NOT NULL,
  status ENUM('pending', 'sending', 'sent', 'failed', 'skipped_unsubscribed', 'skipped_ineligible') NOT NULL DEFAULT 'pending',
  provider_message_id VARCHAR(255) NULL,
  error_code VARCHAR(64) NULL,
  error_message TEXT NULL,
  attempts INT UNSIGNED NOT NULL DEFAULT 0,
  sent_at DATETIME NULL,
  first_opened_at DATETIME NULL,
  first_clicked_at DATETIME NULL,
  open_count INT UNSIGNED NOT NULL DEFAULT 0,
  click_count INT UNSIGNED NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_campaign_recipient (campaign_id, subscriber_id),
  UNIQUE KEY uq_campaign_recipient_token (tracking_token),
  KEY ix_cr_campaign_status (campaign_id, status),
  CONSTRAINT fk_cr_campaign FOREIGN KEY (campaign_id) REFERENCES campaigns (id) ON DELETE CASCADE,
  CONSTRAINT fk_cr_subscriber FOREIGN KEY (subscriber_id) REFERENCES subscribers (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE campaign_tracked_links (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  campaign_id BIGINT UNSIGNED NOT NULL,
  link_token VARCHAR(64) NOT NULL,
  original_url VARCHAR(2048) NOT NULL,
  click_count INT UNSIGNED NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_ctl_token (link_token),
  KEY ix_ctl_campaign (campaign_id),
  CONSTRAINT fk_ctl_campaign FOREIGN KEY (campaign_id) REFERENCES campaigns (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE campaign_opens (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  campaign_id BIGINT UNSIGNED NOT NULL,
  campaign_recipient_id BIGINT UNSIGNED NOT NULL,
  subscriber_id BIGINT UNSIGNED NOT NULL,
  opened_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  is_proxy_suspected TINYINT(1) NOT NULL DEFAULT 0,
  user_agent_family VARCHAR(80) NULL,
  PRIMARY KEY (id),
  KEY ix_opens_campaign_time (campaign_id, opened_at),
  KEY ix_opens_recipient (campaign_recipient_id),
  CONSTRAINT fk_opens_campaign FOREIGN KEY (campaign_id) REFERENCES campaigns (id) ON DELETE CASCADE,
  CONSTRAINT fk_opens_recipient FOREIGN KEY (campaign_recipient_id) REFERENCES campaign_recipients (id) ON DELETE CASCADE,
  CONSTRAINT fk_opens_subscriber FOREIGN KEY (subscriber_id) REFERENCES subscribers (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE campaign_clicks (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  campaign_id BIGINT UNSIGNED NOT NULL,
  campaign_recipient_id BIGINT UNSIGNED NOT NULL,
  subscriber_id BIGINT UNSIGNED NOT NULL,
  tracked_link_id BIGINT UNSIGNED NOT NULL,
  clicked_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_clicks_campaign_time (campaign_id, clicked_at),
  KEY ix_clicks_recipient (campaign_recipient_id),
  CONSTRAINT fk_clicks_campaign FOREIGN KEY (campaign_id) REFERENCES campaigns (id) ON DELETE CASCADE,
  CONSTRAINT fk_clicks_recipient FOREIGN KEY (campaign_recipient_id) REFERENCES campaign_recipients (id) ON DELETE CASCADE,
  CONSTRAINT fk_clicks_subscriber FOREIGN KEY (subscriber_id) REFERENCES subscribers (id) ON DELETE CASCADE,
  CONSTRAINT fk_clicks_link FOREIGN KEY (tracked_link_id) REFERENCES campaign_tracked_links (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE automation_sequences (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NOT NULL,
  name VARCHAR(150) NOT NULL,
  description VARCHAR(500) NULL,
  trigger_type ENUM('subscriber_added', 'segment_joined', 'manual_enroll') NOT NULL DEFAULT 'subscriber_added',
  trigger_segment_id BIGINT UNSIGNED NULL,
  status ENUM('draft', 'active', 'paused') NOT NULL DEFAULT 'draft',
  is_sample_data TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_seq_user_status (user_id, status),
  CONSTRAINT fk_seq_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT fk_seq_segment FOREIGN KEY (trigger_segment_id) REFERENCES segments (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE sequence_emails (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sequence_id BIGINT UNSIGNED NOT NULL,
  template_id BIGINT UNSIGNED NULL,
  step_order INT UNSIGNED NOT NULL,
  delay_value INT UNSIGNED NOT NULL DEFAULT 0,
  delay_unit ENUM('minutes', 'hours', 'days') NOT NULL DEFAULT 'days',
  subject VARCHAR(255) NOT NULL,
  html_body MEDIUMTEXT NOT NULL,
  text_body MEDIUMTEXT NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_seq_step_order (sequence_id, step_order),
  CONSTRAINT fk_seq_email_sequence FOREIGN KEY (sequence_id) REFERENCES automation_sequences (id) ON DELETE CASCADE,
  CONSTRAINT fk_seq_email_template FOREIGN KEY (template_id) REFERENCES email_templates (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE sequence_enrollments (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sequence_id BIGINT UNSIGNED NOT NULL,
  subscriber_id BIGINT UNSIGNED NOT NULL,
  current_step_order INT UNSIGNED NOT NULL DEFAULT 0,
  status ENUM('active', 'completed', 'paused', 'exited_unsubscribed', 'failed') NOT NULL DEFAULT 'active',
  next_run_at DATETIME NULL,
  enrolled_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  completed_at DATETIME NULL,
  last_error TEXT NULL,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_seq_enrollment (sequence_id, subscriber_id),
  KEY ix_seq_enroll_due (status, next_run_at),
  CONSTRAINT fk_enroll_sequence FOREIGN KEY (sequence_id) REFERENCES automation_sequences (id) ON DELETE CASCADE,
  CONSTRAINT fk_enroll_subscriber FOREIGN KEY (subscriber_id) REFERENCES subscribers (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE sequence_execution_logs (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  enrollment_id BIGINT UNSIGNED NOT NULL,
  sequence_email_id BIGINT UNSIGNED NOT NULL,
  status ENUM('sent', 'failed', 'skipped_unsubscribed', 'skipped_inactive') NOT NULL,
  delivered_to_email VARCHAR(255) NULL,
  error_message TEXT NULL,
  executed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_seq_log_enrollment (enrollment_id, executed_at),
  CONSTRAINT fk_seq_log_enrollment FOREIGN KEY (enrollment_id) REFERENCES sequence_enrollments (id) ON DELETE CASCADE,
  CONSTRAINT fk_seq_log_email FOREIGN KEY (sequence_email_id) REFERENCES sequence_emails (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE scheduler_runs (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NULL,
  trigger_source ENUM('cli_worker', 'manual_ui') NOT NULL,
  campaigns_processed INT UNSIGNED NOT NULL DEFAULT 0,
  sequence_steps_processed INT UNSIGNED NOT NULL DEFAULT 0,
  errors_count INT UNSIGNED NOT NULL DEFAULT 0,
  notes VARCHAR(500) NULL,
  started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  finished_at DATETIME NULL,
  PRIMARY KEY (id),
  CONSTRAINT fk_sched_run_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================================================
-- Safe Synthetic Sample Seed (Tip: prefer `python scripts/seed_demo.py` or
-- `flask --app run.py seed-demo` so password hashes & starter templates are
-- generated dynamically. Below are safe synthetic example records only.)
-- ============================================================================

INSERT INTO users (id, username, email, password_hash, full_name, is_active)
VALUES (1, 'demo_user', 'demo@example.com', 'REPLACE_VIA_SEED_DEMO_SCRIPT', 'Demo Operator', 1);

INSERT INTO user_settings (user_id, sender_name, reply_to_email, company_name, physical_address, test_mode_enabled, test_recipient_email, track_opens, track_clicks)
VALUES (1, 'Northwind Product Updates', 'replies@example.com', 'Northwind Software (Sample)', '450 Mission Street, Suite 300, San Francisco, CA 94105', 1, 'demo@example.com', 1, 1);

INSERT INTO segments (id, user_id, name, description, is_sample_data)
VALUES
  (1, 1, 'Product Updates', 'Contacts opted into monthly release digests (sample).', 1),
  (2, 1, 'Early Access', 'Customers testing upcoming features (sample).', 1);

INSERT INTO subscribers (id, user_id, email, first_name, last_name, company, status, consent_source, consent_granted, unsubscribe_token, is_sample_data)
VALUES
  (1, 1, 'alex.rivera@example.com', 'Alex', 'Rivera', 'Northwind Labs', 'subscribed', 'signup_form', 1, 'sample-unsub-token-001', 1),
  (2, 1, 'priya.nair@example.com', 'Priya', 'Nair', 'Beacon Systems', 'subscribed', 'signup_form', 1, 'sample-unsub-token-002', 1),
  (3, 1, 'liam.oconnor@example.com', 'Liam', 'O''Connor', 'CedarWorks', 'unsubscribed', 'signup_form', 1, 'sample-unsub-token-003', 1);

INSERT INTO subscriber_segments (subscriber_id, segment_id)
VALUES (1, 1), (2, 1), (3, 1), (1, 2);
