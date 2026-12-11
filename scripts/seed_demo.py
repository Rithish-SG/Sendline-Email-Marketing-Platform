"""Idempotent demo dataset seeder using clearly synthetic @example.com records.

Usage:
    .venv/Scripts/python.exe scripts/seed_demo.py
"""

import sys
from datetime import timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app  # noqa: E402
from app.extensions import db
from app.models.automation import (
    AutomationSequence,
    SequenceEmail,
    SequenceEnrollment,
    SequenceExecutionLog,
)
from app.models.base import utc_now
from app.models.campaign import Campaign, CampaignRecipient
from app.models.subscriber import Segment, Subscriber, SubscriberSegment
from app.models.template import EmailTemplate
from app.models.tracking import CampaignClick, CampaignOpen, CampaignTrackedLink
from app.models.user import User, UserSettings
from app.services.starter_templates import ensure_starter_templates_for_user


def seed_demo_data() -> bool:
    """Seed one demo workspace with synthetic sample records. Returns True if created."""
    existing = User.query.filter_by(username="demo_user").first()
    if existing is not None:
        return False

    now = utc_now()
    user = User(
        username="demo_user",
        email="demo@example.com",
        full_name="Demo Operator",
        is_active=True,
    )
    user.set_password("DemoPass123!")
    db.session.add(user)
    db.session.flush()

    settings = UserSettings(
        user_id=user.id,
        sender_name="Northwind Product Updates",
        reply_to_email="replies@example.com",
        company_name="Northwind Software (Sample)",
        physical_address="450 Mission Street, Suite 300, San Francisco, CA 94105",
        test_mode_enabled=True,
        test_recipient_email="demo@example.com",
        track_opens=True,
        track_clicks=True,
    )
    db.session.add(settings)
    db.session.commit()

    ensure_starter_templates_for_user(user.id)
    digest_tpl = EmailTemplate.query.filter_by(
        user_id=user.id, name="Product Monthly Digest"
    ).first()

    seg_updates = Segment(
        user_id=user.id,
        name="Product Updates",
        description="Contacts opted into monthly release digests (sample).",
        is_sample_data=True,
    )
    seg_beta = Segment(
        user_id=user.id,
        name="Early Access",
        description="Customers testing upcoming workflow improvements (sample).",
        is_sample_data=True,
    )
    db.session.add_all([seg_updates, seg_beta])
    db.session.flush()

    sample_contacts = [
        ("alex.rivera@example.com", "Alex", "Rivera", "Northwind Labs", "subscribed", "signup_form"),
        ("priya.nair@example.com", "Priya", "Nair", "Beacon Systems", "subscribed", "signup_form"),
        ("marcus.chen@example.com", "Marcus", "Chen", "Harbor Analytics", "subscribed", "customer_onboarding"),
        ("elena.rostova@example.com", "Elena", "Rostova", "Kestrel Cloud", "subscribed", "product_waitlist"),
        ("devon.brooks@example.com", "Devon", "Brooks", "Oakridge Co", "subscribed", "event_registration"),
        ("sofia.patel@example.com", "Sofia", "Patel", "Veridian Ops", "subscribed", "signup_form"),
        ("liam.oconnor@example.com", "Liam", "O'Connor", "CedarWorks", "unsubscribed", "signup_form"),
        ("hana.sato@example.com", "Hana", "Sato", "Kuroda Tech", "inactive", "manual_verified"),
    ]

    subs: list[Subscriber] = []
    for email, first, last, company, status, source in sample_contacts:
        sub = Subscriber(
            user_id=user.id,
            email=email,
            first_name=first,
            last_name=last,
            company=company,
            status=status,
            consent_source=source,
            consent_granted=True,
            consent_at=now - timedelta(days=14),
            subscribed_at=now - timedelta(days=14),
            unsubscribed_at=(now - timedelta(days=3)) if status == "unsubscribed" else None,
            is_sample_data=True,
        )
        db.session.add(sub)
        subs.append(sub)
    db.session.flush()

    for idx, sub in enumerate(subs):
        db.session.add(SubscriberSegment(subscriber_id=sub.id, segment_id=seg_updates.id))
        if idx < 3:
            db.session.add(SubscriberSegment(subscriber_id=sub.id, segment_id=seg_beta.id))

    # Sent sample campaign with realistic telemetry
    sent_at = now - timedelta(days=2)
    camp_sent = Campaign(
        user_id=user.id,
        template_id=digest_tpl.id if digest_tpl else None,
        segment_id=seg_updates.id,
        audience_type="segment",
        name="December Product Digest (Sample)",
        subject="Monthly product updates from Northwind",
        preheader="Highlights and release notes.",
        sender_name="Northwind Product Updates",
        reply_to="replies@example.com",
        html_body=digest_tpl.html_body if digest_tpl else "<p>Sample digest</p>",
        text_body=digest_tpl.text_body if digest_tpl else "Sample digest",
        status="sent",
        send_mode="test",
        sent_at=sent_at,
        completed_at=sent_at + timedelta(minutes=1),
        total_recipients=8,
        sent_count=6,
        failed_count=0,
        skipped_count=2,
        unique_opens=3,
        total_opens=4,
        unique_clicks=1,
        total_clicks=1,
        is_sample_data=True,
    )
    db.session.add(camp_sent)
    db.session.flush()

    tracked_link = CampaignTrackedLink(
        campaign_id=camp_sent.id,
        original_url="https://example.com/changelog",
        click_count=1,
    )
    db.session.add(tracked_link)
    db.session.flush()

    for idx, sub in enumerate(subs):
        if sub.status == "unsubscribed":
            rec_status = "skipped_unsubscribed"
        elif sub.status != "subscribed":
            rec_status = "skipped_ineligible"
        else:
            rec_status = "sent"

        rec = CampaignRecipient(
            campaign_id=camp_sent.id,
            subscriber_id=sub.id,
            recipient_email=sub.email,
            delivered_to_email="demo@example.com" if rec_status == "sent" else None,
            status=rec_status,
            attempts=1 if rec_status == "sent" else 0,
            sent_at=sent_at if rec_status == "sent" else None,
            first_opened_at=(sent_at + timedelta(hours=2)) if idx in {0, 1, 2} else None,
            open_count=2 if idx == 0 else (1 if idx in {1, 2} else 0),
            first_clicked_at=(sent_at + timedelta(hours=3)) if idx == 0 else None,
            click_count=1 if idx == 0 else 0,
        )
        db.session.add(rec)
        db.session.flush()

        if idx in {0, 1, 2}:
            db.session.add(
                CampaignOpen(
                    campaign_id=camp_sent.id,
                    campaign_recipient_id=rec.id,
                    subscriber_id=sub.id,
                    opened_at=sent_at + timedelta(hours=2),
                    is_proxy_suspected=(idx == 2),
                    user_agent_family="Apple Mail / Proxy" if idx == 2 else "Desktop Browser",
                )
            )
        if idx == 0:
            db.session.add(
                CampaignClick(
                    campaign_id=camp_sent.id,
                    campaign_recipient_id=rec.id,
                    subscriber_id=sub.id,
                    tracked_link_id=tracked_link.id,
                    clicked_at=sent_at + timedelta(hours=3),
                )
            )

    camp_draft = Campaign(
        user_id=user.id,
        template_id=digest_tpl.id if digest_tpl else None,
        segment_id=seg_beta.id,
        audience_type="segment",
        name="Early Access Q1 Roadmap (Sample Draft)",
        subject="Upcoming features for Early Access",
        html_body="<p>Hi {{first_name}}, here is our Q1 roadmap preview.</p>",
        text_body="Hi {{first_name}}, here is our Q1 roadmap preview.",
        status="draft",
        send_mode="test",
        is_sample_data=True,
    )
    db.session.add(camp_draft)

    seq = AutomationSequence(
        user_id=user.id,
        name="Welcome Onboarding Series (Sample)",
        description="Two-step onboarding sequence for new opted-in contacts.",
        trigger_type="subscriber_added",
        status="active",
        is_sample_data=True,
    )
    db.session.add(seq)
    db.session.flush()

    step1 = SequenceEmail(
        sequence_id=seq.id,
        step_order=1,
        delay_value=0,
        delay_unit="minutes",
        subject="Welcome to Northwind, {{first_name}}",
        html_body="<p>Welcome aboard, {{first_name}}. Reply if you have questions.</p>",
        text_body="Welcome aboard, {{first_name}}. Reply if you have questions.",
        is_active=True,
    )
    step2 = SequenceEmail(
        sequence_id=seq.id,
        step_order=2,
        delay_value=2,
        delay_unit="days",
        subject="Quick setup checklist for {{company}}",
        html_body="<p>Hi {{first_name}}, here are 3 setup tips for {{company}}.</p>",
        text_body="Hi {{first_name}}, here are 3 setup tips for {{company}}.",
        is_active=True,
    )
    db.session.add_all([step1, step2])
    db.session.flush()

    enr1 = SequenceEnrollment(
        sequence_id=seq.id,
        subscriber_id=subs[0].id,
        current_step_order=1,
        status="active",
        next_run_at=now + timedelta(days=1),
        enrolled_at=now - timedelta(days=1),
    )
    db.session.add(enr1)
    db.session.flush()
    db.session.add(
        SequenceExecutionLog(
            enrollment_id=enr1.id,
            sequence_email_id=step1.id,
            status="sent",
            delivered_to_email="demo@example.com",
            executed_at=now - timedelta(days=1),
        )
    )

    db.session.commit()
    return True


def main() -> None:
    app = create_app()
    with app.app_context():
        created = seed_demo_data()
        if created:
            print("Seeded demo workspace (username: demo_user / email: demo@example.com).")
        else:
            print("Demo workspace already exists; no changes made.")


if __name__ == "__main__":
    main()
