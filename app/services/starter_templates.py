from app.extensions import db
from app.models.template import EmailTemplate
from app.services.sanitizer import sanitize_email_html

STARTER_TEMPLATES = [
    {
        "name": "Product Monthly Digest",
        "category": "newsletter",
        "subject": "Monthly product updates from {{sender_name}}",
        "preheader": "Highlights, workflow improvements, and upcoming changes.",
        "html_body": """<table width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color: #f7f7f5; padding: 24px 12px; font-family: Arial, sans-serif;">
  <tr>
    <td align="center">
      <table width="600" cellpadding="0" cellspacing="0" border="0" style="max-width: 600px; width: 100%; background-color: #ffffff; border: 1px solid #e2e5e9; border-radius: 6px; padding: 28px;">
        <tr>
          <td>
            <p style="margin: 0 0 8px 0; font-size: 12px; color: #64748b; font-weight: 600;">PRODUCT DIGEST</p>
            <h1 style="margin: 0 0 16px 0; font-size: 20px; line-height: 1.3; color: #0f172a;">What shipped this month</h1>
            <p style="margin: 0 0 14px 0; font-size: 14px; line-height: 1.6; color: #334155;">Hi {{first_name}},</p>
            <p style="margin: 0 0 16px 0; font-size: 14px; line-height: 1.6; color: #334155;">Here is a concise summary of recent improvements designed to make your team's workflow faster and easier to audit.</p>
            <ul style="margin: 0 0 18px 0; padding-left: 20px; font-size: 14px; line-height: 1.6; color: #334155;">
              <li style="margin-bottom: 6px;">Faster audience segmentation and CSV validation.</li>
              <li style="margin-bottom: 6px;">Cleaner delivery diagnostics and bounce visibility.</li>
              <li>Improved reporting accuracy notes and CSV exports.</li>
            </ul>
            <p style="margin: 20px 0;">
              <a href="https://example.com/changelog" style="display: inline-block; padding: 10px 16px; background-color: #2563eb; color: #ffffff; text-decoration: none; border-radius: 6px; font-size: 13px; font-weight: 600;">Read release notes</a>
            </p>
            <p style="margin: 20px 0 0 0; font-size: 13px; color: #475569;">Regards,<br />{{sender_name}}</p>
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>""",
        "text_body": (
            "PRODUCT DIGEST — What shipped this month\n\n"
            "Hi {{first_name}},\n\n"
            "Here is a concise summary of recent improvements:\n"
            "- Faster audience segmentation and CSV validation.\n"
            "- Cleaner delivery diagnostics and bounce visibility.\n"
            "- Improved reporting accuracy notes and CSV exports.\n\n"
            "Read release notes: https://example.com/changelog\n\n"
            "Regards,\n{{sender_name}}"
        ),
    },
    {
        "name": "Welcome & Onboarding Note",
        "category": "onboarding",
        "subject": "Welcome to {{company_name}}, {{first_name}}",
        "preheader": "Three quick steps to get value from your workspace.",
        "html_body": """<table width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color: #f7f7f5; padding: 24px 12px; font-family: Arial, sans-serif;">
  <tr>
    <td align="center">
      <table width="600" cellpadding="0" cellspacing="0" border="0" style="max-width: 600px; width: 100%; background-color: #ffffff; border: 1px solid #e2e5e9; border-radius: 6px; padding: 28px;">
        <tr>
          <td>
            <h1 style="margin: 0 0 14px 0; font-size: 20px; line-height: 1.3; color: #0f172a;">Welcome aboard, {{first_name}}</h1>
            <p style="margin: 0 0 14px 0; font-size: 14px; line-height: 1.6; color: #334155;">Thanks for opting in to updates from {{company_name}}. Over the next few days, we will share practical setup notes rather than noise.</p>
            <div style="margin: 18px 0; padding: 14px 16px; background-color: #f8fafc; border: 1px solid #e2e5e9; border-radius: 6px;">
              <p style="margin: 0 0 6px 0; font-size: 13px; font-weight: 600; color: #0f172a;">Recommended first step</p>
              <p style="margin: 0; font-size: 13px; line-height: 1.5; color: #475569;">Review your workspace checklist and verify your preferred notification settings.</p>
            </div>
            <p style="margin: 18px 0;">
              <a href="https://example.com/getting-started" style="display: inline-block; padding: 10px 16px; background-color: #2563eb; color: #ffffff; text-decoration: none; border-radius: 6px; font-size: 13px; font-weight: 600;">Open onboarding guide</a>
            </p>
            <p style="margin: 16px 0 0 0; font-size: 13px; color: #475569;">Reply directly if you have questions.<br />{{sender_name}}</p>
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>""",
        "text_body": (
            "Welcome aboard, {{first_name}}\n\n"
            "Thanks for opting in to updates from {{company_name}}.\n\n"
            "Recommended first step:\n"
            "Review your workspace checklist and verify your notification settings.\n\n"
            "Open onboarding guide: https://example.com/getting-started\n\n"
            "Reply directly if you have questions.\n{{sender_name}}"
        ),
    },
    {
        "name": "Simple Customer Announcement",
        "category": "announcement",
        "subject": "Important schedule update for {{company}}",
        "preheader": "Clear details on upcoming availability and support hours.",
        "html_body": """<table width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color: #f7f7f5; padding: 24px 12px; font-family: Arial, sans-serif;">
  <tr>
    <td align="center">
      <table width="600" cellpadding="0" cellspacing="0" border="0" style="max-width: 600px; width: 100%; background-color: #ffffff; border: 1px solid #e2e5e9; border-radius: 6px; padding: 28px;">
        <tr>
          <td>
            <h1 style="margin: 0 0 14px 0; font-size: 19px; line-height: 1.35; color: #0f172a;">Scheduled maintenance notice</h1>
            <p style="margin: 0 0 14px 0; font-size: 14px; line-height: 1.6; color: #334155;">Hello {{first_name}},</p>
            <p style="margin: 0 0 14px 0; font-size: 14px; line-height: 1.6; color: #334155;">We are completing routine database upgrades for {{company}} this weekend. No action is required from your team, and no messages will be lost.</p>
            <p style="margin: 0 0 18px 0; font-size: 14px; line-height: 1.6; color: #334155;">You can follow real-time progress at our status page below.</p>
            <p style="margin: 0 0 18px 0;">
              <a href="https://example.com/status" style="color: #2563eb; font-size: 14px; font-weight: 600;">View status page</a>
            </p>
            <p style="margin: 16px 0 0 0; font-size: 13px; color: #475569;">Thank you,<br />{{sender_name}}</p>
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>""",
        "text_body": (
            "Scheduled maintenance notice\n\n"
            "Hello {{first_name}},\n\n"
            "We are completing routine database upgrades for {{company}} this weekend. No action is required from your team.\n\n"
            "Status page: https://example.com/status\n\n"
            "Thank you,\n{{sender_name}}"
        ),
    },
]


def ensure_starter_templates_for_user(user_id: int) -> int:
    """Create starter templates for the user when missing by name; returns count added."""
    existing_names = {
        row[0].lower()
        for row in db.session.query(EmailTemplate.name)
        .filter(EmailTemplate.user_id == user_id)
        .all()
    }
    added = 0
    for item in STARTER_TEMPLATES:
        if item["name"].lower() in existing_names:
            continue
        tpl = EmailTemplate(
            user_id=user_id,
            name=item["name"],
            category=item["category"],
            subject=item["subject"],
            preheader=item["preheader"],
            html_body=sanitize_email_html(item["html_body"]),
            text_body=item["text_body"],
            is_starter=True,
        )
        db.session.add(tpl)
        existing_names.add(item["name"].lower())
        added += 1
    if added:
        db.session.commit()
    return added
