"""Service for generating safe CSV and report exports protected against formula injection."""

import csv
import io
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import CustomerRecord, Dataset, ProcessingReport, ValidationIssue
from app.services.report_service import SCORE_FORMULA_DESCRIPTION, generate_or_update_report


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Any) -> str:
    """Prevent spreadsheet formula injection (CSV injection) on exported cell values."""
    text = "" if value is None else str(value)
    if text and text[0] in FORMULA_PREFIXES:
        return f"'{text}"
    return text


def _mapped_headers(dataset: Dataset) -> tuple[list[str], list[str]]:
    """Return (source_columns, export_headers) applying schema_mapping when set."""
    source_cols = list(dataset.original_columns)
    mapping = dataset.schema_mapping or {}
    export_headers = [mapping.get(col, col) for col in source_cols]
    return source_cols, export_headers


def export_cleaned_csv(dataset: Dataset, db: Session) -> str:
    """Generate sanitized CSV text containing valid, non-excluded customer records."""
    records = list(
        db.scalars(
            select(CustomerRecord)
            .where(CustomerRecord.dataset_id == dataset.id)
            .order_by(CustomerRecord.row_number.asc())
        ).all()
    )
    source_cols, export_headers = _mapped_headers(dataset)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([sanitize_csv_cell(h) for h in export_headers])

    for rec in records:
        row_dict = rec.cleaned_data if rec.cleaned_data is not None else rec.raw_data
        if row_dict.get("__excluded__") is True or not rec.is_valid:
            continue
        writer.writerow([sanitize_csv_cell(row_dict.get(col, "")) for col in source_cols])

    return output.getvalue()


def export_invalid_csv(dataset: Dataset, db: Session) -> str:
    """Generate sanitized CSV text for invalid or excluded records with error details."""
    records = list(
        db.scalars(
            select(CustomerRecord)
            .where(CustomerRecord.dataset_id == dataset.id)
            .order_by(CustomerRecord.row_number.asc())
        ).all()
    )
    issues = list(
        db.scalars(
            select(ValidationIssue).where(ValidationIssue.dataset_id == dataset.id)
        ).all()
    )

    issues_by_record: dict[int, list[str]] = {}
    for issue in issues:
        if issue.severity == "error":
            issues_by_record.setdefault(issue.record_id, []).append(
                f"{issue.column_name}:{issue.issue_type}"
            )

    source_cols, export_headers = _mapped_headers(dataset)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["row_number", *[sanitize_csv_cell(h) for h in export_headers], "validation_errors"])

    for rec in records:
        row_dict = rec.cleaned_data if rec.cleaned_data is not None else rec.raw_data
        is_excluded = row_dict.get("__excluded__") is True
        if rec.is_valid and not is_excluded:
            continue
        reasons = issues_by_record.get(rec.id, [])
        if is_excluded and "excluded_by_cleaning_rule" not in reasons:
            reasons.append("excluded_by_cleaning_rule")
        writer.writerow(
            [
                rec.row_number,
                *[sanitize_csv_cell(row_dict.get(col, "")) for col in source_cols],
                sanitize_csv_cell("; ".join(reasons)),
            ]
        )

    return output.getvalue()


def export_report_json(dataset: Dataset, db: Session) -> str:
    """Generate downloadable JSON data quality report."""
    report: ProcessingReport | None = dataset.report
    if report is None:
        report = generate_or_update_report(dataset, db)

    payload = {
        "dataset_id": dataset.id,
        "filename": dataset.filename,
        "status": dataset.status,
        "total_records": report.total_records,
        "valid_records": report.valid_records,
        "invalid_records": report.invalid_records,
        "duplicate_records": report.duplicate_records,
        "missing_values_count": report.missing_values_count,
        "issues_by_category": report.issues_by_category,
        "operations_summary": report.operations_summary,
        "quality_score": report.quality_score,
        "score_formula": SCORE_FORMULA_DESCRIPTION,
        "generated_at": report.generated_at.isoformat(),
    }
    return json.dumps(payload, indent=2)

