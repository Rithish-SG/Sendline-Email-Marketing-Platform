import csv
import io
from dataclasses import dataclass, field

from app.extensions import db
from app.models.subscriber import Segment, Subscriber, SubscriberSegment
from app.models.base import utc_now
from app.services.sanitizer import normalize_email, validate_email_address

MAX_IMPORT_ROWS = 10_000


@dataclass
class ImportSummary:
    total_rows: int = 0
    created: int = 0
    updated: int = 0
    skipped_duplicate: int = 0
    skipped_unsubscribed: int = 0
    invalid_count: int = 0
    segment_assigned: int = 0
    errors: list[str] = field(default_factory=list)


class CsvImportError(ValueError):
    """Raised when uploaded file fails structural or size checks."""


def import_subscribers_from_csv(
    *,
    user_id: int,
    raw_bytes: bytes,
    default_consent_source: str,
    duplicate_mode: str = "skip",
    segment: Segment | None = None,
    max_bytes: int = 5 * 1024 * 1024,
) -> ImportSummary:
    """Parse and import opted-in subscribers from a bounded CSV upload."""
    if not raw_bytes:
        raise CsvImportError("The uploaded CSV file is empty.")
    if len(raw_bytes) > max_bytes:
        limit_mb = max(1, max_bytes // (1024 * 1024))
        raise CsvImportError(f"CSV upload exceeds the {limit_mb} MB size limit.")
    if b"\x00" in raw_bytes[:4096]:
        raise CsvImportError("File appears to contain binary data rather than UTF-8 CSV text.")

    try:
        decoded = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CsvImportError("CSV file must be UTF-8 encoded.") from exc

    reader = csv.DictReader(io.StringIO(decoded, newline=""))
    if not reader.fieldnames:
        raise CsvImportError("CSV file must contain a header row.")

    normalized_headers = [
        (h or "").strip().lower().replace(" ", "_") for h in reader.fieldnames
    ]
    if "email" not in normalized_headers:
        raise CsvImportError("CSV header must include an 'email' column.")

    header_map = dict(zip(reader.fieldnames, normalized_headers))

    # Load user's existing subscribers keyed by lowercase email to check duplicates cleanly
    existing_by_email: dict[str, Subscriber] = {
        sub.email.lower(): sub
        for sub in Subscriber.query.filter_by(user_id=user_id).all()
    }
    existing_segment_member_ids: set[int] = set()
    if segment is not None:
        existing_segment_member_ids = {
            link.subscriber_id
            for link in SubscriberSegment.query.filter_by(segment_id=segment.id).all()
        }

    seen_in_file: set[str] = set()
    summary = ImportSummary()
    now = utc_now()
    created_subscribers: list[Subscriber] = []
    segmented_subscribers: list[Subscriber] = []

    for row_index, raw_row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw_row.values()):
            continue
        if summary.total_rows >= MAX_IMPORT_ROWS:
            raise CsvImportError(f"CSV upload exceeds maximum limit of {MAX_IMPORT_ROWS:,} rows.")
        summary.total_rows += 1

        row = {
            header_map[k]: (v or "").strip()
            for k, v in raw_row.items()
            if k in header_map
        }

        raw_email = normalize_email(row.get("email"))
        try:
            clean_email = validate_email_address(raw_email)
        except ValueError as exc:
            summary.invalid_count += 1
            if len(summary.errors) < 20:
                summary.errors.append(f"Row {row_index}: invalid email ({exc})")
            continue

        if clean_email in seen_in_file:
            summary.skipped_duplicate += 1
            continue
        seen_in_file.add(clean_email)

        first_name = (row.get("first_name") or "")[:100] or None
        last_name = (row.get("last_name") or "")[:100] or None
        company = (row.get("company") or "")[:150] or None
        notes = (row.get("notes") or "")[:1000] or None
        row_source = (row.get("consent_source") or default_consent_source).strip()[:150]

        existing = existing_by_email.get(clean_email)
        if existing is not None:
            # Anti-spam safeguard: never silently reactivate an unsubscribed address via import
            if existing.status == "unsubscribed":
                summary.skipped_unsubscribed += 1
                continue

            if duplicate_mode == "update":
                if first_name is not None:
                    existing.first_name = first_name
                if last_name is not None:
                    existing.last_name = last_name
                if company is not None:
                    existing.company = company
                if notes is not None:
                    existing.notes = notes
                summary.updated += 1
                target_sub = existing
            else:
                summary.skipped_duplicate += 1
                target_sub = existing

            if segment is not None and target_sub.id not in existing_segment_member_ids:
                db.session.add(
                    SubscriberSegment(subscriber_id=target_sub.id, segment_id=segment.id)
                )
                existing_segment_member_ids.add(target_sub.id)
                segmented_subscribers.append(target_sub)
                summary.segment_assigned += 1
            continue

        sub = Subscriber(
            user_id=user_id,
            email=clean_email,
            first_name=first_name,
            last_name=last_name,
            company=company,
            notes=notes,
            status="subscribed",
            consent_source=row_source or default_consent_source,
            consent_granted=True,
            consent_at=now,
            subscribed_at=now,
        )
        db.session.add(sub)
        db.session.flush()
        existing_by_email[clean_email] = sub
        created_subscribers.append(sub)
        summary.created += 1

        if segment is not None:
            db.session.add(SubscriberSegment(subscriber_id=sub.id, segment_id=segment.id))
            existing_segment_member_ids.add(sub.id)
            segmented_subscribers.append(sub)
            summary.segment_assigned += 1

    db.session.commit()
    from app.services.automation import (
        trigger_segment_joined_sequences,
        trigger_subscriber_added_sequences,
    )

    for sub in created_subscribers:
        trigger_subscriber_added_sequences(user_id, sub)
    if segment is not None:
        for sub in segmented_subscribers:
            trigger_segment_joined_sequences(user_id, segment.id, sub)
    return summary
