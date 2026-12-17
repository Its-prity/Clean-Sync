"""Service for validating, parsing, storing, and previewing uploaded CSV files."""

import csv
import io
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import CustomerRecord, Dataset


def _decode_csv_bytes(raw_bytes: bytes) -> str:
    """Decode uploaded bytes as UTF-8 (with BOM) or Latin-1, rejecting binary payloads."""
    if b"\x00" in raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file appears to be binary, not a valid CSV text file.",
        )

    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unable to decode file text. Please upload a UTF-8 or Latin-1 encoded CSV.",
    )


def _parse_csv_dataframe(csv_text: str) -> pd.DataFrame:
    """Parse CSV text with Pandas while keeping all cell values as strings."""
    if not csv_text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded CSV file is empty.",
        )

    # Inspect raw header row before Pandas auto-renames duplicate headers (e.g. 'email.1').
    try:
        raw_headers = next(csv.reader(io.StringIO(csv_text)), None)
    except csv.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed CSV header: {exc}",
        ) from exc

    if not raw_headers:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file contains no readable columns.",
        )

    seen_raw_headers: set[str] = set()
    for idx, raw_col in enumerate(raw_headers):
        header = raw_col.strip()
        if not header:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Column {idx + 1} has an empty header name. All CSV columns must have headers.",
            )
        if header in seen_raw_headers:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Duplicate column header '{header}' found in CSV.",
            )
        seen_raw_headers.add(header)

    try:
        # dtype=str and keep_default_na=False prevent Pandas from stripping leading zeros
        # in phone numbers or converting missing text like 'NA' before our analyzer sees it.
        df = pd.read_csv(io.StringIO(csv_text), dtype=str, keep_default_na=False)
    except pd.errors.EmptyDataError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file contains no readable columns or rows.",
        ) from exc
    except pd.errors.ParserError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed CSV structure: {exc}",
        ) from exc

    if df.empty or len(df.columns) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file must contain a header row and at least one data row.",
        )

    cleaned_headers: list[str] = []
    seen_headers: set[str] = set()
    for idx, col in enumerate(df.columns):
        header = str(col).strip()
        if not header or header.startswith("Unnamed:"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Column {idx + 1} has an empty header name. All CSV columns must have headers.",
            )
        if header in seen_headers:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Duplicate column header '{header}' found in CSV.",
            )
        seen_headers.add(header)
        cleaned_headers.append(header)

    df.columns = cleaned_headers
    return df


async def ingest_csv_upload(
    file: UploadFile,
    db: Session,
    settings: Settings,
) -> tuple[Dataset, list[dict[str, Any]]]:
    """Validate an uploaded CSV, preserve raw file on disk, and persist initial records."""
    original_filename = Path(file.filename or "dataset.csv").name
    if not original_filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are supported.",
        )

    raw_bytes = await file.read()
    file_size = len(raw_bytes)
    if file_size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty (0 bytes).",
        )
    if file_size > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    csv_text = _decode_csv_bytes(raw_bytes)
    df = _parse_csv_dataframe(csv_text)

    settings.upload_path.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid4().hex}.csv"
    stored_path = settings.upload_path / stored_filename
    stored_path.write_bytes(raw_bytes)

    columns = list(df.columns)
    rows = df.to_dict(orient="records")

    dataset = Dataset(
        filename=original_filename,
        stored_filename=stored_filename,
        file_size_bytes=file_size,
        row_count=len(rows),
        column_count=len(columns),
        original_columns=columns,
        schema_mapping=None,
        status="uploaded",
    )
    db.add(dataset)
    db.flush()

    record_objects = [
        CustomerRecord(
            dataset_id=dataset.id,
            row_number=index,
            raw_data=row,
            cleaned_data=None,
            is_valid=True,
            is_duplicate=False,
        )
        for index, row in enumerate(rows, start=1)
    ]
    db.add_all(record_objects)
    db.commit()
    db.refresh(dataset)

    preview_limit = min(settings.MAX_PREVIEW_ROWS, len(rows))
    return dataset, rows[:preview_limit]


def get_dataset_preview(
    dataset: Dataset,
    db: Session,
    limit: int,
    use_cleaned: bool = False,
) -> tuple[list[dict[str, Any]], bool]:
    """Return the first `limit` rows from a dataset without altering stored records."""
    stmt = (
        select(CustomerRecord)
        .where(CustomerRecord.dataset_id == dataset.id)
        .order_by(CustomerRecord.row_number.asc())
        .limit(limit)
    )
    records = list(db.scalars(stmt).all())

    has_cleaned = any(rec.cleaned_data is not None for rec in records)
    actually_uses_cleaned = use_cleaned and has_cleaned
    preview_rows = [
        (rec.cleaned_data if (actually_uses_cleaned and rec.cleaned_data is not None) else rec.raw_data)
        for rec in records
    ]
    return preview_rows, actually_uses_cleaned

