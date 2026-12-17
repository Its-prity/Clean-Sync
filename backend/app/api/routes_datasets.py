"""API routes for CSV upload, preview, schema mapping, analysis, cleaning, reports, and export."""

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.entities import Dataset, ProcessingReport
from app.schemas.dataset import (
    AnalysisResponse,
    CleanOptionsRequest,
    CleanResponse,
    DatasetDetail,
    DatasetSummary,
    PreviewResponse,
    ReportResponse,
    SchemaMappingRequest,
    SchemaMappingResponse,
    UploadResponse,
    ValidationIssueItem,
)
from app.services.analysis_service import run_dataset_analysis
from app.services.cleaning_service import execute_cleaning
from app.services.csv_service import get_dataset_preview, ingest_csv_upload
from app.services.export_service import (
    export_cleaned_csv,
    export_invalid_csv,
    export_report_json,
)
from app.services.report_service import SCORE_FORMULA_DESCRIPTION, generate_or_update_report


router = APIRouter(tags=["Datasets"])


def _get_dataset_or_404(dataset_id: int, db: Session) -> Dataset:
    """Fetch a Dataset by primary key or raise HTTP 404."""
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with id={dataset_id} was not found.",
        )
    return dataset


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UploadResponse:
    """Upload and validate a CSV file, storing original records in SQLite."""
    dataset, preview_rows = await ingest_csv_upload(file=file, db=db, settings=settings)
    return UploadResponse(
        message="CSV uploaded and validated successfully.",
        dataset=DatasetSummary.model_validate(dataset),
        preview_rows=preview_rows,
    )


@router.get("/datasets", response_model=list[DatasetDetail])
def list_datasets(db: Session = Depends(get_db)) -> list[DatasetDetail]:
    """List all uploaded datasets along with their latest report metrics."""
    datasets = list(db.scalars(select(Dataset).order_by(Dataset.updated_at.desc())).all())
    reports = {
        r.dataset_id: r
        for r in db.scalars(select(ProcessingReport)).all()
    }

    results: list[DatasetDetail] = []
    for ds in datasets:
        rep = reports.get(ds.id)
        detail = DatasetDetail.model_validate(ds)
        if rep is not None:
            detail.quality_score = rep.quality_score
            detail.valid_records = rep.valid_records
            detail.invalid_records = rep.invalid_records
            detail.duplicate_records = rep.duplicate_records
        results.append(detail)
    return results


@router.get("/datasets/{dataset_id}", response_model=DatasetDetail)
def get_dataset(dataset_id: int, db: Session = Depends(get_db)) -> DatasetDetail:
    """Retrieve metadata and latest quality summary for a single dataset."""
    dataset = _get_dataset_or_404(dataset_id, db)
    detail = DatasetDetail.model_validate(dataset)
    if dataset.report is not None:
        detail.quality_score = dataset.report.quality_score
        detail.valid_records = dataset.report.valid_records
        detail.invalid_records = dataset.report.invalid_records
        detail.duplicate_records = dataset.report.duplicate_records
    return detail


@router.delete("/datasets/{dataset_id}")
def delete_dataset(
    dataset_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Delete a dataset, all associated DB rows (cascade), and its stored CSV file."""
    dataset = _get_dataset_or_404(dataset_id, db)
    stored_file = settings.upload_path / dataset.stored_filename

    db.delete(dataset)
    db.commit()

    if stored_file.exists():
        stored_file.unlink()

    return {"deleted": True, "dataset_id": dataset_id}


@router.get("/datasets/{dataset_id}/preview", response_model=PreviewResponse)
def preview_dataset(
    dataset_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    use_cleaned: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> PreviewResponse:
    """Return up to `limit` rows for tabular inspection."""
    dataset = _get_dataset_or_404(dataset_id, db)
    rows, uses_cleaned = get_dataset_preview(
        dataset=dataset, db=db, limit=limit, use_cleaned=use_cleaned
    )
    return PreviewResponse(
        dataset_id=dataset.id,
        filename=dataset.filename,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        columns=dataset.original_columns,
        preview_rows=rows,
        uses_cleaned_data=uses_cleaned,
    )


@router.post("/datasets/{dataset_id}/map-schema", response_model=SchemaMappingResponse)
def map_dataset_schema(
    dataset_id: int,
    payload: SchemaMappingRequest,
    db: Session = Depends(get_db),
) -> SchemaMappingResponse:
    """Map uploaded CSV columns to CleanSync standard schema fields."""
    dataset = _get_dataset_or_404(dataset_id, db)
    dataset_columns = set(dataset.original_columns)

    unknown_columns = [col for col in payload.mapping if col not in dataset_columns]
    if unknown_columns:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Mapping references unknown CSV columns: {', '.join(unknown_columns)}",
        )

    dataset.schema_mapping = payload.mapping
    dataset.status = "mapped"
    db.commit()
    db.refresh(dataset)

    unmapped = [col for col in dataset.original_columns if col not in payload.mapping]
    return SchemaMappingResponse(
        dataset_id=dataset.id,
        status=dataset.status,
        schema_mapping=dataset.schema_mapping,
        unmapped_columns=unmapped,
    )


@router.post("/datasets/{dataset_id}/analyze", response_model=AnalysisResponse)
def analyze_dataset(
    dataset_id: int,
    db: Session = Depends(get_db),
) -> AnalysisResponse:
    """Run non-destructive data quality analysis and generate a ProcessingReport."""
    dataset = _get_dataset_or_404(dataset_id, db)
    result = run_dataset_analysis(dataset=dataset, db=db, use_cleaned_if_available=True)
    report = generate_or_update_report(dataset=dataset, db=db)

    note = None
    if not result["schema_mapped"]:
        note = (
            "No explicit schema mapping has been saved yet. Only missing values, whitespace, "
            "duplicates, and exact standard-named columns were checked."
        )

    return AnalysisResponse(
        dataset_id=dataset.id,
        status=dataset.status,
        total_records=report.total_records,
        valid_records=report.valid_records,
        invalid_records=report.invalid_records,
        duplicate_records=report.duplicate_records,
        total_issues=len(result["issues"]),
        issues_by_category=result["issues_by_category"],
        quality_score=report.quality_score,
        schema_mapped=result["schema_mapped"],
        note=note,
        issues=[ValidationIssueItem.model_validate(i) for i in result["issues"]],
    )


@router.post("/datasets/{dataset_id}/clean", response_model=CleanResponse)
def clean_dataset(
    dataset_id: int,
    payload: CleanOptionsRequest,
    db: Session = Depends(get_db),
) -> CleanResponse:
    """Preview or apply user-approved cleaning operations without mutating raw_data."""
    dataset = _get_dataset_or_404(dataset_id, db)
    result = execute_cleaning(dataset=dataset, options=payload, db=db)
    return CleanResponse(**result)


@router.get("/datasets/{dataset_id}/report", response_model=ReportResponse)
def get_dataset_report(dataset_id: int, db: Session = Depends(get_db)) -> ReportResponse:
    """Fetch (or generate if missing) the data quality report for a dataset."""
    dataset = _get_dataset_or_404(dataset_id, db)
    report = dataset.report
    if report is None:
        run_dataset_analysis(dataset=dataset, db=db, use_cleaned_if_available=True)
        report = generate_or_update_report(dataset=dataset, db=db)

    return ReportResponse(
        dataset_id=dataset.id,
        filename=dataset.filename,
        status=dataset.status,
        total_records=report.total_records,
        valid_records=report.valid_records,
        invalid_records=report.invalid_records,
        duplicate_records=report.duplicate_records,
        missing_values_count=report.missing_values_count,
        issues_by_category=report.issues_by_category,
        operations_summary=report.operations_summary,
        quality_score=report.quality_score,
        score_formula=SCORE_FORMULA_DESCRIPTION,
        generated_at=report.generated_at,
    )


@router.get("/datasets/{dataset_id}/export")
def export_dataset(
    dataset_id: int,
    kind: Literal["cleaned", "invalid", "report"] = Query(default="cleaned"),
    db: Session = Depends(get_db),
) -> Response:
    """Download cleaned CSV, invalid records CSV, or JSON quality report."""
    dataset = _get_dataset_or_404(dataset_id, db)
    safe_stem = Path(dataset.filename).stem.replace('"', "")

    if kind == "cleaned":
        content = export_cleaned_csv(dataset=dataset, db=db)
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_stem}_cleaned.csv"'},
        )

    if kind == "invalid":
        content = export_invalid_csv(dataset=dataset, db=db)
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_stem}_invalid.csv"'},
        )

    content = export_report_json(dataset=dataset, db=db)
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_stem}_report.json"'},
    )

