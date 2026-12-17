"""Pydantic schemas for request validation and structured API responses."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


STANDARD_SCHEMA_FIELDS = ("full_name", "email", "phone", "signup_date", "country")


class DatasetSummary(BaseModel):
    """Lightweight dataset metadata for lists and dashboard views."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    file_size_bytes: int
    row_count: int
    column_count: int
    original_columns: list[str]
    schema_mapping: dict[str, str] | None = None
    status: str
    created_at: datetime
    updated_at: datetime


class DatasetDetail(DatasetSummary):
    """Full dataset metadata including latest report metrics if available."""

    quality_score: float | None = None
    valid_records: int | None = None
    invalid_records: int | None = None
    duplicate_records: int | None = None


class PreviewResponse(BaseModel):
    """Preview of the first N rows of a dataset."""

    dataset_id: int
    filename: str
    row_count: int
    column_count: int
    columns: list[str]
    preview_rows: list[dict[str, Any]]
    uses_cleaned_data: bool = False


class UploadResponse(BaseModel):
    """Response returned immediately after a CSV file is uploaded and persisted."""

    message: str
    dataset: DatasetSummary
    preview_rows: list[dict[str, Any]]


class SchemaMappingRequest(BaseModel):
    """Maps uploaded CSV column names to CleanSync standard customer fields."""

    mapping: dict[str, str] = Field(
        ...,
        description="Dictionary of {uploaded_column_name: standard_field_name}",
    )

    @field_validator("mapping")
    @classmethod
    def validate_mapping_values(cls, mapping: dict[str, str]) -> dict[str, str]:
        if not mapping:
            raise ValueError("Schema mapping cannot be empty.")

        cleaned_mapping: dict[str, str] = {}
        seen_targets: set[str] = set()
        for source_col, target_field in mapping.items():
            src = source_col.strip()
            tgt = target_field.strip()
            if not src or not tgt:
                raise ValueError("Column names and target fields must be non-empty.")
            if tgt not in STANDARD_SCHEMA_FIELDS:
                raise ValueError(
                    f"Unsupported target field '{tgt}'. Allowed: {', '.join(STANDARD_SCHEMA_FIELDS)}"
                )
            if tgt in seen_targets:
                raise ValueError(
                    f"Target field '{tgt}' is mapped more than once. Each standard field can only be mapped from one source column."
                )
            seen_targets.add(tgt)
            cleaned_mapping[src] = tgt
        return cleaned_mapping


class SchemaMappingResponse(BaseModel):
    """Confirmation of validated schema mapping."""

    dataset_id: int
    status: str
    schema_mapping: dict[str, str]
    unmapped_columns: list[str]


class ValidationIssueItem(BaseModel):
    """Single detected data quality issue."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    row_number: int
    column_name: str
    issue_type: str
    severity: str
    original_value: str | None = None
    suggested_value: str | None = None
    is_resolved: bool


class AnalysisResponse(BaseModel):
    """Result of running data quality analysis on a dataset."""

    dataset_id: int
    status: str
    total_records: int
    valid_records: int
    invalid_records: int
    duplicate_records: int
    total_issues: int
    issues_by_category: dict[str, int]
    quality_score: float
    schema_mapped: bool
    note: str | None = None
    issues: list[ValidationIssueItem]


class CleanOptionsRequest(BaseModel):
    """User-selected cleaning operations and confirmation flag."""

    trim_whitespace: bool = True
    normalize_casing: bool = True
    standardize_email: bool = True
    normalize_phone: bool = True
    normalize_dates: bool = True
    handle_missing: Literal["keep", "fill_default", "exclude_invalid"] = "keep"
    missing_fill_value: str = Field(default="Unknown", max_length=64)
    remove_duplicates: bool = False
    preview_only: bool = True


class CleanPreviewRow(BaseModel):
    """Before/after comparison for one record during cleaning preview or execution."""

    row_number: int
    before: dict[str, Any]
    after: dict[str, Any]
    changes_applied: list[str]
    will_be_excluded: bool = False


class CleanResponse(BaseModel):
    """Response from previewing or applying cleaning operations."""

    dataset_id: int
    applied: bool
    status: str
    affected_rows_count: int
    excluded_rows_count: int
    operations_summary: list[dict[str, Any]]
    preview_changes: list[CleanPreviewRow]
    quality_score: float | None = None


class ReportResponse(BaseModel):
    """Structured data quality report for a dataset."""

    dataset_id: int
    filename: str
    status: str
    total_records: int
    valid_records: int
    invalid_records: int
    duplicate_records: int
    missing_values_count: int
    issues_by_category: dict[str, int]
    operations_summary: list[dict[str, Any]]
    quality_score: float
    score_formula: str
    generated_at: datetime


class DashboardResponse(BaseModel):
    """Aggregated real-time dashboard statistics computed from the database."""

    total_datasets: int
    total_records_processed: int
    valid_records: int
    invalid_records: int
    duplicate_records: int
    average_quality_score: float
    recent_activities: list[dict[str, Any]]


class SettingsResponse(BaseModel):
    """Non-sensitive configuration details exposed to the Settings page."""

    app_name: str
    app_env: str
    database_dialect: str
    max_upload_size_mb: int
    max_preview_rows: int
    standard_schema_fields: list[str]
    score_formula: str

