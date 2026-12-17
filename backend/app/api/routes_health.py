"""Health, configuration, and dashboard summary API routes."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.schemas.dataset import (
    STANDARD_SCHEMA_FIELDS,
    DashboardResponse,
    SettingsResponse,
)
from app.services.report_service import SCORE_FORMULA_DESCRIPTION, get_dashboard_summary


router = APIRouter(tags=["System & Dashboard"])


@router.get("/health")
def health_check(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Verify API availability and database connectivity."""
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database": "connected",
    }


@router.get("/settings", response_model=SettingsResponse)
def get_public_settings(settings: Settings = Depends(get_settings)) -> SettingsResponse:
    """Expose non-sensitive configuration and quality scoring details."""
    dialect = "sqlite" if settings.DATABASE_URL.startswith("sqlite") else "postgresql"
    return SettingsResponse(
        app_name=settings.APP_NAME,
        app_env=settings.APP_ENV,
        database_dialect=dialect,
        max_upload_size_mb=settings.MAX_UPLOAD_SIZE_MB,
        max_preview_rows=settings.MAX_PREVIEW_ROWS,
        standard_schema_fields=list(STANDARD_SCHEMA_FIELDS),
        score_formula=SCORE_FORMULA_DESCRIPTION,
    )


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard_stats(db: Session = Depends(get_db)) -> DashboardResponse:
    """Return real-time aggregated dashboard metrics computed from persisted datasets."""
    return DashboardResponse(**get_dashboard_summary(db))

