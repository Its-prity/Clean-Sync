"""Service for calculating deterministic data quality scores, reports, and dashboard metrics."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import (
    CleaningOperation,
    CustomerRecord,
    Dataset,
    ProcessingReport,
    ValidationIssue,
)


SCORE_FORMULA_DESCRIPTION = (
    "Score = max(0, round(100 * (0.60 * (valid / total) "
    "+ 0.25 * (1 - duplicates / total) "
    "+ 0.15 * (1 - min(1, total_issues / (total * columns)))), 2))"
)


def calculate_quality_score(
    total_records: int,
    valid_records: int,
    duplicate_records: int,
    total_issues: int,
    column_count: int,
) -> float:
    """Compute deterministic 0-100 data quality score from actual validation counts."""
    if total_records <= 0:
        return 0.0

    valid_ratio = valid_records / total_records
    dup_ratio = duplicate_records / total_records
    checked_cells = max(1, total_records * max(1, column_count))
    issue_density = min(1.0, total_issues / checked_cells)

    raw_score = 100.0 * (
        0.60 * valid_ratio + 0.25 * (1.0 - dup_ratio) + 0.15 * (1.0 - issue_density)
    )
    return round(max(0.0, min(100.0, raw_score)), 2)


def generate_or_update_report(dataset: Dataset, db: Session) -> ProcessingReport:
    """Generate and persist a ProcessingReport from live database records and issues."""
    records = list(
        db.scalars(
            select(CustomerRecord).where(CustomerRecord.dataset_id == dataset.id)
        ).all()
    )
    issues = list(
        db.scalars(
            select(ValidationIssue).where(ValidationIssue.dataset_id == dataset.id)
        ).all()
    )
    operations = list(
        db.scalars(
            select(CleaningOperation)
            .where(CleaningOperation.dataset_id == dataset.id)
            .order_by(CleaningOperation.created_at.asc())
        ).all()
    )

    total_records = len(records)
    valid_records = sum(1 for r in records if r.is_valid)
    invalid_records = total_records - valid_records
    duplicate_records = sum(1 for r in records if r.is_duplicate)

    issues_by_category: dict[str, int] = {}
    for issue in issues:
        issues_by_category[issue.issue_type] = issues_by_category.get(issue.issue_type, 0) + 1

    missing_values_count = issues_by_category.get("missing_value", 0)

    operations_summary = [
        {
            "operation_type": op.operation_type,
            "affected_rows_count": op.affected_rows_count,
            "parameters": op.parameters or {},
            "created_at": op.created_at.isoformat(),
        }
        for op in operations
    ]

    score = calculate_quality_score(
        total_records=total_records,
        valid_records=valid_records,
        duplicate_records=duplicate_records,
        total_issues=len(issues),
        column_count=dataset.column_count,
    )

    existing_report = db.scalar(
        select(ProcessingReport).where(ProcessingReport.dataset_id == dataset.id)
    )
    if existing_report is None:
        existing_report = ProcessingReport(
            dataset_id=dataset.id,
            total_records=total_records,
            valid_records=valid_records,
            invalid_records=invalid_records,
            duplicate_records=duplicate_records,
            missing_values_count=missing_values_count,
            issues_by_category=issues_by_category,
            operations_summary=operations_summary,
            quality_score=score,
        )
        db.add(existing_report)
    else:
        existing_report.total_records = total_records
        existing_report.valid_records = valid_records
        existing_report.invalid_records = invalid_records
        existing_report.duplicate_records = duplicate_records
        existing_report.missing_values_count = missing_values_count
        existing_report.issues_by_category = issues_by_category
        existing_report.operations_summary = operations_summary
        existing_report.quality_score = score

    db.commit()
    db.refresh(existing_report)
    return existing_report


def get_dashboard_summary(db: Session) -> dict[str, Any]:
    """Compute real-time aggregated statistics across all persisted datasets."""
    datasets = list(
        db.scalars(select(Dataset).order_by(Dataset.updated_at.desc())).all()
    )
    total_datasets = len(datasets)
    total_records_processed = sum(d.row_count for d in datasets)

    valid_records = db.scalar(
        select(func.count(CustomerRecord.id)).where(CustomerRecord.is_valid.is_(True))
    ) or 0
    invalid_records = db.scalar(
        select(func.count(CustomerRecord.id)).where(CustomerRecord.is_valid.is_(False))
    ) or 0
    duplicate_records = db.scalar(
        select(func.count(CustomerRecord.id)).where(CustomerRecord.is_duplicate.is_(True))
    ) or 0

    reports = list(db.scalars(select(ProcessingReport)).all())
    average_quality_score = (
        round(sum(r.quality_score for r in reports) / len(reports), 2)
        if reports
        else 0.0
    )

    report_map = {r.dataset_id: r for r in reports}
    recent_activities = [
        {
            "dataset_id": d.id,
            "filename": d.filename,
            "status": d.status,
            "row_count": d.row_count,
            "quality_score": report_map[d.id].quality_score if d.id in report_map else None,
            "updated_at": d.updated_at.isoformat(),
        }
        for d in datasets[:8]
    ]

    return {
        "total_datasets": total_datasets,
        "total_records_processed": total_records_processed,
        "valid_records": valid_records,
        "invalid_records": invalid_records,
        "duplicate_records": duplicate_records,
        "average_quality_score": average_quality_score,
        "recent_activities": recent_activities,
    }

