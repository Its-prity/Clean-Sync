"""Tests for preview-first cleaning, normalization rules, and raw data immutability."""

from pathlib import Path
from sqlalchemy import select

from app.models.entities import CustomerRecord


def test_cleaning_preview_never_modifies_database_and_raw_data_stays_immutable(test_env):
    client = test_env["client"]
    session_factory = test_env["session_factory"]
    upload_dir: Path = test_env["upload_dir"]

    csv_bytes = (
        b"full_name,email,phone,signup_date\n"
        b"  alice smith ,ALICE@EXAMPLE.COM,(987) 654-3210,12/05/2025\n"
        b"BOB JONES,bob@example.com,+91 98765-43210,2025/05/14\n"
        b"Alice Smith,alice@example.com,9876543210,2025-05-12\n"
        b",missing@example.com,123,bad-date\n"
    )
    up = client.post("/api/upload", files={"file": ("clean_test.csv", csv_bytes, "text/csv")})
    ds_id = up.json()["dataset"]["id"]

    # Step 1: Preview only
    prev = client.post(
        f"/api/datasets/{ds_id}/clean",
        json={
            "trim_whitespace": True,
            "normalize_casing": True,
            "standardize_email": True,
            "normalize_phone": True,
            "normalize_dates": True,
            "handle_missing": "keep",
            "remove_duplicates": True,
            "preview_only": True,
        },
    )
    assert prev.status_code == 200
    prev_data = prev.json()
    assert prev_data["applied"] is False
    assert prev_data["affected_rows_count"] >= 3

    # Verify DB cleaned_data is still None and dataset status is not 'cleaned'
    with session_factory() as db:
        records = list(
            db.scalars(
                select(CustomerRecord)
                .where(CustomerRecord.dataset_id == ds_id)
                .order_by(CustomerRecord.row_number.asc())
            ).all()
        )
        assert all(r.cleaned_data is None for r in records)
        assert records[0].raw_data["full_name"] == "  alice smith "

    # Step 2: Confirm & apply cleaning
    apply_res = client.post(
        f"/api/datasets/{ds_id}/clean",
        json={
            "trim_whitespace": True,
            "normalize_casing": True,
            "standardize_email": True,
            "normalize_phone": True,
            "normalize_dates": True,
            "handle_missing": "fill_default",
            "missing_fill_value": "Not Provided",
            "remove_duplicates": True,
            "preview_only": False,
        },
    )
    assert apply_res.status_code == 200
    apply_data = apply_res.json()
    assert apply_data["applied"] is True
    assert apply_data["status"] == "cleaned"
    assert apply_data["quality_score"] is not None

    # Verify raw_data AND disk file stayed untouched while cleaned_data updated
    with session_factory() as db:
        records = list(
            db.scalars(
                select(CustomerRecord)
                .where(CustomerRecord.dataset_id == ds_id)
                .order_by(CustomerRecord.row_number.asc())
            ).all()
        )
        assert records[0].raw_data["full_name"] == "  alice smith "
        assert records[0].raw_data["email"] == "ALICE@EXAMPLE.COM"
        assert records[0].cleaned_data["full_name"] == "Alice Smith"
        assert records[0].cleaned_data["email"] == "alice@example.com"
        assert records[0].cleaned_data["phone"] == "9876543210"
        assert records[0].cleaned_data["signup_date"] == "2025-05-12"
        # Leading '+' preserved for international format without inventing digits
        assert records[1].cleaned_data["phone"] == "+919876543210"
        # Missing value filled per user option
        assert records[3].cleaned_data["full_name"] == "Not Provided"
        # Short invalid phone ('123') was NOT padded with fake digits
        assert records[3].cleaned_data["phone"] == "123"
        # Duplicate row flagged for exclusion
        assert records[2].cleaned_data.get("__excluded__") is True

    saved_files = list(upload_dir.glob("*.csv"))
    assert len(saved_files) == 1
    assert saved_files[0].read_bytes() == csv_bytes

