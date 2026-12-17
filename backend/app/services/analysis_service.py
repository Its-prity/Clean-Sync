"""Service for non-destructive data quality analysis and shared validation helpers."""

from datetime import datetime
import re
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.entities import CustomerRecord, Dataset, ValidationIssue


MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-"}
EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%d %b %Y",
)


def is_missing_value(value: Any) -> bool:
    """Return True when a cell value represents a missing or null placeholder."""
    if value is None:
        return True
    return str(value).strip().lower() in MISSING_TOKENS


def is_valid_email(value: str) -> bool:
    """Validate standard email syntax."""
    return bool(EMAIL_REGEX.match(value))


def analyze_phone_number(value: str) -> tuple[bool, str | None]:
    """Validate phone number and compute a normalized form without inventing digits.

    Returns (is_valid, normalized_value_or_none).
    """
    stripped = value.strip()
    if not stripped:
        return False, None

    # Allow digits, spaces, hyphens, parentheses, dots, and an optional leading '+'
    if re.search(r"[A-Za-z]", stripped):
        return False, None

    has_leading_plus = stripped.startswith("+")
    digits = re.sub(r"\D", "", stripped)

    if len(digits) < 7 or len(digits) > 15:
        return False, None

    # Reject obviously bogus all-same-digit numbers like 0000000 or 9999999999
    if len(set(digits)) == 1:
        return False, None

    normalized = f"+{digits}" if has_leading_plus else digits
    return True, normalized


def parse_date_to_iso(value: str) -> str | None:
    """Try parsing a date string across common formats and return ISO YYYY-MM-DD."""
    stripped = value.strip()
    for fmt in DATE_FORMATS:
        try:
            parsed = datetime.strptime(stripped, fmt)
            return parsed.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def resolve_column_role(col_name: str, schema_mapping: dict[str, str] | None) -> str | None:
    """Determine standard field role for a column without guessing unrelated names."""
    if schema_mapping:
        return schema_mapping.get(col_name)

    normalized = col_name.strip().lower()
    if normalized in {"full_name", "email", "phone", "signup_date", "country"}:
        return normalized
    return None


def has_inconsistent_casing(value: str) -> bool:
    """Detect ALL CAPS, all lowercase, or erratic mixed casing on names/countries."""
    stripped = " ".join(value.strip().split())
    if not any(ch.isalpha() for ch in stripped):
        return False
    return stripped != stripped.title()


def run_dataset_analysis(
    dataset: Dataset,
    db: Session,
    use_cleaned_if_available: bool = True,
) -> dict[str, Any]:
    """Analyze every record in a dataset non-destructively and persist ValidationIssues."""
    stmt = (
        select(CustomerRecord)
        .where(CustomerRecord.dataset_id == dataset.id)
        .order_by(CustomerRecord.row_number.asc())
    )
    records = list(db.scalars(stmt).all())

    # Clear prior issues before recording fresh analysis results
    db.execute(delete(ValidationIssue).where(ValidationIssue.dataset_id == dataset.id))

    schema_mapping = dataset.schema_mapping
    detected_issues: list[ValidationIssue] = []
    issues_by_category: dict[str, int] = {}

    def add_issue(
        record: CustomerRecord,
        column_name: str,
        issue_type: str,
        severity: str,
        original_value: str | None,
        suggested_value: str | None,
    ) -> None:
        issues_by_category[issue_type] = issues_by_category.get(issue_type, 0) + 1
        detected_issues.append(
            ValidationIssue(
                dataset_id=dataset.id,
                record_id=record.id,
                row_number=record.row_number,
                column_name=column_name,
                issue_type=issue_type,
                severity=severity,
                original_value=original_value,
                suggested_value=suggested_value,
                is_resolved=False,
            )
        )

    # Identify which source column (if any) plays the 'email' role for duplicate grouping
    email_source_col: str | None = None
    for col in dataset.original_columns:
        if resolve_column_role(col, schema_mapping) == "email":
            email_source_col = col
            break

    seen_keys: dict[tuple[str, ...], list[CustomerRecord]] = {}
    error_record_ids: set[int] = set()

    for record in records:
        row_data = (
            record.cleaned_data
            if (use_cleaned_if_available and record.cleaned_data is not None)
            else record.raw_data
        )
        # Skip rows explicitly marked excluded after cleaning
        if row_data.get("__excluded__") is True:
            record.is_valid = False
            continue

        record.is_duplicate = False
        record.duplicate_group_id = None

        for col in dataset.original_columns:
            raw_val = "" if row_data.get(col) is None else str(row_data.get(col))
            role = resolve_column_role(col, schema_mapping)

            # 1. Missing value check
            if is_missing_value(raw_val):
                add_issue(
                    record,
                    col,
                    "missing_value",
                    "error",
                    raw_val if raw_val != "" else None,
                    None,
                )
                error_record_ids.add(record.id)
                continue

            # 2. Leading/trailing or excessive internal whitespace check
            trimmed = raw_val.strip()
            collapsed = " ".join(trimmed.split())
            if raw_val != collapsed:
                add_issue(
                    record,
                    col,
                    "whitespace",
                    "warning",
                    raw_val,
                    collapsed,
                )

            # 3. Role-specific checks (only when mapped or exact standard name)
            if role == "email":
                candidate_email = trimmed.lower()
                if not is_valid_email(candidate_email):
                    add_issue(record, col, "invalid_email", "error", raw_val, None)
                    error_record_ids.add(record.id)
                elif raw_val != candidate_email:
                    add_issue(
                        record,
                        col,
                        "inconsistent_casing",
                        "warning",
                        raw_val,
                        candidate_email,
                    )

            elif role == "phone":
                phone_ok, normalized_phone = analyze_phone_number(trimmed)
                if not phone_ok:
                    add_issue(record, col, "invalid_phone", "error", raw_val, None)
                    error_record_ids.add(record.id)
                elif normalized_phone and trimmed != normalized_phone:
                    add_issue(
                        record,
                        col,
                        "inconsistent_phone_format",
                        "warning",
                        raw_val,
                        normalized_phone,
                    )

            elif role in ("full_name", "country"):
                if has_inconsistent_casing(collapsed):
                    add_issue(
                        record,
                        col,
                        "inconsistent_casing",
                        "warning",
                        raw_val,
                        collapsed.title(),
                    )

            elif role == "signup_date":
                iso_date = parse_date_to_iso(trimmed)
                if iso_date is None:
                    add_issue(record, col, "invalid_date", "error", raw_val, None)
                    error_record_ids.add(record.id)
                elif trimmed != iso_date:
                    add_issue(
                        record,
                        col,
                        "inconsistent_date_format",
                        "warning",
                        raw_val,
                        iso_date,
                    )

        # Build duplicate detection key
        if email_source_col and not is_missing_value(row_data.get(email_source_col)):
            email_key = str(row_data.get(email_source_col)).strip().lower()
            dedup_key = ("email", email_key)
        else:
            dedup_key = tuple(
                str(row_data.get(c, "")).strip().lower() for c in dataset.original_columns
            )

        if any(part != "" for part in dedup_key):
            seen_keys.setdefault(dedup_key, []).append(record)

    # 4. Duplicate record detection
    dup_group_counter = 0
    duplicate_rows_count = 0
    for group_records in seen_keys.values():
        if len(group_records) > 1:
            dup_group_counter += 1
            group_id = f"dup-{dup_group_counter}"
            primary_col = email_source_col or dataset.original_columns[0]
            for idx, rec in enumerate(group_records):
                rec.duplicate_group_id = group_id
                if idx > 0:
                    rec.is_duplicate = True
                    duplicate_rows_count += 1
                    error_record_ids.add(rec.id)
                    rec_data = (
                        rec.cleaned_data
                        if (use_cleaned_if_available and rec.cleaned_data is not None)
                        else rec.raw_data
                    )
                    add_issue(
                        rec,
                        primary_col,
                        "duplicate_record",
                        "error",
                        str(rec_data.get(primary_col, "")),
                        f"Duplicate of row {group_records[0].row_number}",
                    )

    for record in records:
        row_data = (
            record.cleaned_data
            if (use_cleaned_if_available and record.cleaned_data is not None)
            else record.raw_data
        )
        if row_data.get("__excluded__") is True:
            record.is_valid = False
        else:
            record.is_valid = record.id not in error_record_ids

    db.add_all(detected_issues)
    if dataset.status != "cleaned":
        dataset.status = "analyzed"
    db.commit()

    return {
        "records": records,
        "issues": detected_issues,
        "issues_by_category": issues_by_category,
        "duplicate_records": duplicate_rows_count,
        "schema_mapped": bool(schema_mapping),
    }

