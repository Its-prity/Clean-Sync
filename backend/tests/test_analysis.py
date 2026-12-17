"""Tests for data quality analysis, issue detection, and schema mapping rules."""

from pathlib import Path


SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


def test_analysis_detects_all_seven_issue_categories(test_env):
    client = test_env["client"]
    sample_bytes = (SAMPLE_DIR / "customers_messy.csv").read_bytes()

    up = client.post("/api/upload", files={"file": ("customers_messy.csv", sample_bytes, "text/csv")})
    assert up.status_code == 201
    ds_id = up.json()["dataset"]["id"]

    res = client.post(f"/api/datasets/{ds_id}/analyze")
    assert res.status_code == 200
    data = res.json()

    categories = data["issues_by_category"]
    assert categories["missing_value"] >= 2
    assert categories["duplicate_record"] >= 1
    assert categories["invalid_email"] >= 2
    assert categories["invalid_phone"] >= 3  # '12345', '9999999999', 'abc-phone-123'
    assert categories["whitespace"] >= 2
    assert categories["inconsistent_casing"] >= 1
    assert categories["invalid_date"] >= 1
    assert categories["inconsistent_date_format"] >= 1
    assert 0.0 <= data["quality_score"] <= 100.0


def test_schema_mapping_does_not_auto_assume_unrelated_columns(test_env):
    client = test_env["client"]
    sample_bytes = (SAMPLE_DIR / "customers_alternate_headers.csv").read_bytes()

    up = client.post(
        "/api/upload",
        files={"file": ("customers_alternate_headers.csv", sample_bytes, "text/csv")},
    )
    ds_id = up.json()["dataset"]["id"]

    # Before mapping, mail_id and mobile_no must NOT be guessed as email/phone
    pre_map = client.post(f"/api/datasets/{ds_id}/analyze").json()
    assert pre_map["schema_mapped"] is False
    assert "invalid_email" not in pre_map["issues_by_category"]
    assert "invalid_phone" not in pre_map["issues_by_category"]

    # Now explicitly map columns
    map_res = client.post(
        f"/api/datasets/{ds_id}/map-schema",
        json={
            "mapping": {
                "customer_name": "full_name",
                "mail_id": "email",
                "mobile_no": "phone",
                "joined_on": "signup_date",
                "nation": "country",
            }
        },
    )
    assert map_res.status_code == 200
    assert map_res.json()["status"] == "mapped"

    post_map = client.post(f"/api/datasets/{ds_id}/analyze").json()
    assert post_map["schema_mapped"] is True
    assert post_map["issues_by_category"]["invalid_email"] == 1
    assert post_map["issues_by_category"]["invalid_phone"] == 1
    assert post_map["issues_by_category"]["duplicate_record"] == 1


def test_schema_mapping_validation_errors(test_env):
    client = test_env["client"]
    csv_bytes = b"col_a,col_b\nAlice,alice@example.com\n"
    ds_id = client.post(
        "/api/upload", files={"file": ("small.csv", csv_bytes, "text/csv")}
    ).json()["dataset"]["id"]

    # Duplicate target field
    dup_target = client.post(
        f"/api/datasets/{ds_id}/map-schema",
        json={"mapping": {"col_a": "email", "col_b": "email"}},
    )
    assert dup_target.status_code == 422

    # Unknown source column
    unknown_col = client.post(
        f"/api/datasets/{ds_id}/map-schema",
        json={"mapping": {"nonexistent": "email"}},
    )
    assert unknown_col.status_code == 400

    # Unsupported target field
    bad_target = client.post(
        f"/api/datasets/{ds_id}/map-schema",
        json={"mapping": {"col_a": "favorite_color"}},
    )
    assert bad_target.status_code == 422

