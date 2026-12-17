# CleanSync Architecture & Design Notes

## 1. Layered Backend Structure

CleanSync separates HTTP handling, validation contracts, business logic, and persistence:

- **`app/api/`**: Thin FastAPI routers (`routes_health.py`, `routes_datasets.py`) responsible for HTTP status codes, query/path validation, and dependency injection (`get_db`, `get_settings`).
- **`app/schemas/`**: Pydantic v2 models (`dataset.py`) enforcing input/output contracts (e.g., preventing duplicate standard field targets in `SchemaMappingRequest`).
- **`app/services/`**: Pure business logic:
  - `csv_service.py`: Validates file extension, size, binary bytes, encoding, and headers before Pandas parses rows with `dtype=str, keep_default_na=False` so leading zeros in phone numbers are preserved.
  - `analysis_service.py`: Runs non-destructive checks across 7 issue categories without assuming mappings for unrecognized column names.
  - `cleaning_service.py`: Implements a preview-first workflow (`preview_only=True` by default) and writes transformations only to `CustomerRecord.cleaned_data`, keeping `raw_data` and the original disk file intact.
  - `report_service.py`: Calculates the deterministic 0–100 quality score and live dashboard aggregates.
  - `export_service.py`: Escapes leading `=`, `+`, `-`, `@`, `\t`, and `\r` characters to prevent spreadsheet formula injection.
- **`app/models/` & `app/database/`**: SQLAlchemy 2.0 ORM models and session lifecycle, enabling `PRAGMA foreign_keys=ON` for SQLite while keeping standard column types ready for PostgreSQL.

## 2. Entity Relationship Diagram

```mermaid
erDiagram
    DATASETS ||--o{ CUSTOMER_RECORDS : contains
    DATASETS ||--o{ VALIDATION_ISSUES : tracks
    CUSTOMER_RECORDS ||--o{ VALIDATION_ISSUES : has
    DATASETS ||--o{ CLEANING_OPERATIONS : logs
    DATASETS ||--o| PROCESSING_REPORTS : summarizes
```

## 3. Data Lifecycle & Security Controls

1. **Path Safety:** Uploaded files are saved under `UPLOAD_DIR` with generated UUID filenames (`stored_filename`), never using raw user-supplied paths.
2. **Non-Destructive Processing:** Analysis never mutates records; cleaning requires explicit user confirmation (`preview_only=false`), and `raw_data` remains immutable.
3. **Privacy & Cleanup:** Customer cell contents are never logged to stdout. `DELETE /api/datasets/{id}` cascades across all 5 tables and deletes the raw CSV file on disk.
4. **CSV Injection Defense:** Exported CSV cells starting with formula triggers (`=`, `+`, `-`, `@`, `\t`, `\r`) are prefixed with `'`.
