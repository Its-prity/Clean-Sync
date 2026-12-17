# CleanSync — Customer Data Cleaning & Onboarding Platform

> **Tagline:** *From messy data to meaningful data.*

CleanSync is a full-stack web application that helps teams upload raw customer CSV files, map inconsistent column headers to a standardized schema, detect data quality issues non-destructively, preview and apply cleaning transformations, review deterministic quality scores, and export formula-safe datasets.

---

## Problem Statement

Businesses frequently receive customer records from spreadsheets, CRM exports, and partner forms with inconsistent formatting:
- Missing values (`""`, `"N/A"`, `"null"`),
- Duplicate customer records,
- Invalid email addresses and malformed phone numbers,
- Leading/trailing or excessive internal whitespace,
- Inconsistent text casing and mixed date formats.

Manual cleanup in spreadsheets is slow, repetitive, and error-prone. CleanSync makes customer data onboarding transparent, auditable, and repeatable.

---

## Features

- **Live Analytics Dashboard:** Aggregates real counts from the database (uploaded datasets, records processed, valid/invalid/duplicate counts, average quality score, and recent activity).
- **Validated CSV Upload & Preview:** Validates file extension, size limits, binary payloads, encoding (`UTF-8` / `Latin-1`), and duplicate/empty headers; preserves the original file intact and previews the first 20 rows.
- **Explicit Schema Mapping:** Maps source headers (e.g., `customer_name`, `mail_id`, `mobile_no`) to CleanSync standard fields (`full_name`, `email`, `phone`, `signup_date`, `country`) with conflict validation—never silently guessing unrelated columns.
- **7-Category Data Quality Analysis:** Detects missing values, duplicate records, invalid emails, invalid/messy phone numbers, whitespace issues, inconsistent casing, and invalid/inconsistent date formats with row numbers and suggested corrections.
- **Preview-First Cleaning Engine:** Displays a before/after diff preview before modifying anything; confirms updates into `cleaned_data` while keeping `raw_data` immutable.
- **Deterministic Data Quality Score & Reports:** Computes a transparent 0–100 quality score directly from database validation counts.
- **Formula-Safe Exports & Data Lifecycle:** Exports cleaned CSV, invalid records CSV (with error reasons), and JSON reports protected against spreadsheet formula injection (`=`, `+`, `-`, `@`, `\t`, `\r`), plus full cascade deletion (`DELETE /api/datasets/{id}`).

---

## Technology Stack

- **Frontend:** HTML5, CSS3, Vanilla JavaScript (ES Modules, `fetch` API, responsive layout)
- **Backend:** Python, FastAPI, Pandas, Pydantic (`pydantic-settings`)
- **Database:** SQLite (initial MVP) via SQLAlchemy ORM, structured for seamless PostgreSQL migration
- **Testing & Tooling:** Pytest, FastAPI `TestClient` (`httpx`), Postman / Swagger UI (`/docs`), Git & GitHub

---

## Architecture Overview

CleanSync uses a clean layered backend architecture separated from a static Vanilla JS frontend:

```text
frontend/ (HTML5 + CSS3 + Vanilla JS)
   │  fetch() REST calls (JSON, multipart/form-data, CSV downloads)
   ▼
backend/app/
   ├── api/        -> HTTP route handlers, status codes, FastAPI dependencies
   ├── schemas/    -> Pydantic request/response contracts
   ├── services/   -> Business logic (CSV parsing, analysis, cleaning, scoring, export)
   ├── models/     -> SQLAlchemy ORM entities
   └── database/   -> Engine, session management, SQLite FK pragma & PostgreSQL readiness
```

See [docs/architecture.md](docs/architecture.md) for the full system diagram, data lifecycle flow, and security controls.

---

## Database Design

CleanSync persists 5 relational tables in SQLAlchemy:

1. **`datasets`**: Stores uploaded file metadata, safe UUID storage filename, row/column counts, original headers, JSON `schema_mapping`, lifecycle `status`, and timestamps.
2. **`customer_records`**: Stores each row (`row_number` unique per dataset), immutable `raw_data` (JSON), optional `cleaned_data` (JSON), `is_valid`, `is_duplicate`, and `duplicate_group_id`.
3. **`validation_issues`**: Stores each detected issue (`row_number`, `column_name`, `issue_type`, `severity`, `original_value`, `suggested_value`, `is_resolved`).
4. **`cleaning_operations`**: Audit log of user-confirmed cleaning steps, parameters, and `affected_rows_count`.
5. **`processing_reports`**: Stores aggregated counts, `issues_by_category`, `operations_summary`, and `quality_score` (`0 <= score <= 100`).

Foreign keys use `ON DELETE CASCADE` (with `PRAGMA foreign_keys=ON` enabled on SQLite connections).

---

## Data Quality Scoring Formula

Every quality score is computed deterministically from live database results (never hardcoded or randomized):

```text
Score = max(0, round(100 * (
    0.60 * (valid_records / total_records) +
    0.25 * (1 - duplicate_records / total_records) +
    0.15 * (1 - min(1, total_issues / (total_records * column_count)))
), 2))
```

---

## API Documentation

Interactive OpenAPI/Swagger documentation is available at `http://127.0.0.1:8000/docs` when the server is running.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | API and database health check |
| `GET` | `/api/settings` | Non-sensitive upload limits, schema fields, and scoring formula |
| `GET` | `/api/dashboard` | Real-time aggregated dashboard metrics and recent activity |
| `POST` | `/api/upload` | Upload & validate CSV (`201 Created`) |
| `GET` | `/api/datasets` | List all uploaded datasets and latest report metrics |
| `GET` | `/api/datasets/{dataset_id}` | Get metadata and summary for one dataset |
| `DELETE` | `/api/datasets/{dataset_id}` | Delete dataset, cascade DB records, and remove stored CSV |
| `GET` | `/api/datasets/{dataset_id}/preview` | Preview first `limit` rows (`use_cleaned=false\|true`) |
| `POST` | `/api/datasets/{dataset_id}/map-schema` | Save & validate column-to-schema mapping |
| `POST` | `/api/datasets/{dataset_id}/analyze` | Run non-destructive 7-category quality analysis |
| `POST` | `/api/datasets/{dataset_id}/clean` | Preview (`preview_only: true`) or apply (`preview_only: false`) cleaning |
| `GET` | `/api/datasets/{dataset_id}/report` | Retrieve or generate the dataset's quality report |
| `GET` | `/api/datasets/{dataset_id}/export` | Download `kind=cleaned`, `kind=invalid`, or `kind=report` |

---

## Installation & Local Setup

### 1. Clone the repository

```bash
git clone https://github.com/Its-prity/Clean-Sync.git
cd Clean-Sync
```

### 2. Configure environment variables

Copy `.env.example` to `.env` (optional—sensible defaults are built in):

```powershell
Copy-Item .env.example .env
```

### 3. Create a Python virtual environment & install dependencies

**Windows (PowerShell):**
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
```

### 4. Start the application

**Windows (PowerShell):**
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Open **`http://127.0.0.1:8000/`** in your browser.

---

## Sample Datasets

Two synthetic sample CSVs are provided in `sample_data/`:

1. [`sample_data/customers_messy.csv`](sample_data/customers_messy.csv) — Uses standard headers (`full_name`, `email`, `phone`, `signup_date`, `country`) and demonstrates all 7 quality issue categories plus a formula-injection test row.
2. [`sample_data/customers_alternate_headers.csv`](sample_data/customers_alternate_headers.csv) — Uses custom headers (`customer_name`, `mail_id`, `mobile_no`, `joined_on`, `nation`) to test the **Schema Mapping** workflow.

---

## Testing Instructions

Run the isolated Pytest suite (each test runs against a temporary SQLite DB and temporary upload directory):

```powershell
backend\.venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -v
```

---

## Screenshots

> Add local UI screenshots under `docs/screenshots/` after running the app locally:
> - Dashboard overview (`docs/screenshots/dashboard.png`)
> - Upload & Schema Mapping (`docs/screenshots/upload-mapping.png`)
> - Data Analysis issues table (`docs/screenshots/analysis.png`)
> - Cleaning Preview diff & Reports (`docs/screenshots/cleaning-reports.png`)

---

## Deployment Options

1. **PaaS (Render / Railway / Fly.io):**
   - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (with working directory `backend/`).
   - Set `APP_ENV=production`, `DEBUG=false`, and `DATABASE_URL` in platform environment variables.
2. **PostgreSQL Migration:**
   - Provision a managed PostgreSQL instance (e.g., Render Postgres, Supabase, or Neon).
   - Install `psycopg[binary]` and update `DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/cleansync`.
   - SQLAlchemy models and standard column types are already PostgreSQL-compatible.

---

## Future Improvements

- User authentication & role-based workspace isolation (JWT).
- Alembic database migrations for versioned schema evolution.
- Asynchronous background workers (Celery / RQ) for large CSV files (>50 MB).
- Configurable custom regex validation rules per tenant.
