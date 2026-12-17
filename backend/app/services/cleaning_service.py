"""Service for previewing and applying user-approved data cleaning transformations."""

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.entities import CleaningOperation, CustomerRecord, Dataset
from app.schemas.dataset import CleanOptionsRequest
from app.services.analysis_service import (
    analyze_phone_number,
    is_missing_value,
    is_valid_email,
    parse_date_to_iso,
    resolve_column_role,
    run_dataset_analysis,
)
from app.services.report_service import generate_or_update_report


def _clean_single_row(
    raw_row: dict[str, Any],
    columns: list[str],
    schema_mapping: dict[str, str] | None,
    options: CleanOptionsRequest,
    is_duplicate: bool,
) -> tuple[dict[str, Any], list[str], bool]:
    """Return (cleaned_row_dict, applied_changes_list, excluded_flag) from raw_row."""
    cleaned = dict(raw_row)
    changes: list[str] = []
    will_exclude = False

    if options.remove_duplicates and is_duplicate:
        will_exclude = True
        changes.append("remove_duplicate")

    for col in columns:
        role = resolve_column_role(col, schema_mapping)
        original_val = "" if cleaned.get(col) is None else str(cleaned.get(col))
        current_val = original_val

        if is_missing_value(current_val):
            if options.handle_missing == "fill_default":
                cleaned[col] = options.missing_fill_value
                if current_val != options.missing_fill_value:
                    changes.append(f"fill_missing:{col}")
            elif options.handle_missing == "exclude_invalid":
                will_exclude = True
                changes.append(f"exclude_missing:{col}")
            continue

        if options.trim_whitespace:
            collapsed = " ".join(current_val.strip().split())
            if collapsed != current_val:
                current_val = collapsed
                changes.append(f"trim_whitespace:{col}")

        if role == "email" and options.standardize_email:
            lowered = current_val.strip().lower()
            if lowered != current_val:
                current_val = lowered
                changes.append(f"standardize_email:{col}")

        elif role == "phone" and options.normalize_phone:
            phone_ok, normalized_phone = analyze_phone_number(current_val)
            if phone_ok and normalized_phone and normalized_phone != current_val:
                current_val = normalized_phone
                changes.append(f"normalize_phone:{col}")

        elif role in ("full_name", "country") and options.normalize_casing:
            titled = current_val.title()
            if titled != current_val:
                current_val = titled
                changes.append(f"normalize_casing:{col}")

        elif role == "signup_date" and options.normalize_dates:
            iso_date = parse_date_to_iso(current_val)
            if iso_date and iso_date != current_val:
                current_val = iso_date
                changes.append(f"normalize_date:{col}")

        cleaned[col] = current_val

    if will_exclude:
        cleaned["__excluded__"] = True

    return cleaned, changes, will_exclude


def execute_cleaning(
    dataset: Dataset,
    options: CleanOptionsRequest,
    db: Session,
    preview_limit: int = 25,
) -> dict[str, Any]:
    """Preview or apply cleaning operations while keeping CustomerRecord.raw_data intact."""
    # Ensure duplicate flags are fresh against raw_data before computing cleaning preview/apply
    run_dataset_analysis(dataset, db, use_cleaned_if_available=False)

    records = list(
        db.scalars(
            select(CustomerRecord)
            .where(CustomerRecord.dataset_id == dataset.id)
            .order_by(CustomerRecord.row_number.asc())
        ).all()
    )

    operation_counts: dict[str, int] = {}
    preview_changes: list[dict[str, Any]] = []
    affected_rows_count = 0
    excluded_rows_count = 0

    proposed_updates: list[tuple[CustomerRecord, dict[str, Any]]] = []

    for record in records:
        cleaned_row, changes, will_exclude = _clean_single_row(
            raw_row=record.raw_data,
            columns=dataset.original_columns,
            schema_mapping=dataset.schema_mapping,
            options=options,
            is_duplicate=record.is_duplicate,
        )

        if changes:
            affected_rows_count += 1
            for ch in changes:
                op_name = ch.split(":")[0]
                operation_counts[op_name] = operation_counts.get(op_name, 0) + 1

            if len(preview_changes) < preview_limit:
                # Hide internal __excluded__ key in UI diff view
                display_after = {k: v for k, v in cleaned_row.items() if k != "__excluded__"}
                preview_changes.append(
                    {
                        "row_number": record.row_number,
                        "before": record.raw_data,
                        "after": display_after,
                        "changes_applied": changes,
                        "will_be_excluded": will_exclude,
                    }
                )

        if will_exclude:
            excluded_rows_count += 1

        proposed_updates.append((record, cleaned_row))

    operations_summary = [
        {"operation_type": op_name, "affected_rows_count": count}
        for op_name, count in operation_counts.items()
    ]

    if options.preview_only:
        return {
            "dataset_id": dataset.id,
            "applied": False,
            "status": dataset.status,
            "affected_rows_count": affected_rows_count,
            "excluded_rows_count": excluded_rows_count,
            "operations_summary": operations_summary,
            "preview_changes": preview_changes,
            "quality_score": None,
        }

    # User explicitly confirmed cleaning: persist cleaned_data without touching raw_data
    for record, cleaned_row in proposed_updates:
        record.cleaned_data = cleaned_row

    db.execute(delete(CleaningOperation).where(CleaningOperation.dataset_id == dataset.id))
    for op_name, count in operation_counts.items():
        db.add(
            CleaningOperation(
                dataset_id=dataset.id,
                operation_type=op_name,
                parameters=options.model_dump(exclude={"preview_only"}),
                affected_rows_count=count,
            )
        )

    dataset.status = "cleaned"
    db.commit()

    # Re-analyze cleaned_data and refresh ProcessingReport
    run_dataset_analysis(dataset, db, use_cleaned_if_available=True)
    report = generate_or_update_report(dataset, db)

    return {
        "dataset_id": dataset.id,
        "applied": True,
        "status": dataset.status,
        "affected_rows_count": affected_rows_count,
        "excluded_rows_count": excluded_rows_count,
        "operations_summary": operations_summary,
        "preview_changes": preview_changes,
        "quality_score": report.quality_score,
    }
