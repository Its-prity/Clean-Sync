"""Tests for CSV export, formula injection protection, reports, dashboard, and error handling."""

import json
from pathlib import Path


def test_export_protects_against_formula_injection_and_separates_invalid_rows(test_env):
    client = test_env["client"]
    csv_bytes = (
        b"customer_name,mail_id,mobile_no\n"
        b"Alice,alice@example.com,9876543210\n"
        b"=HYPERLINK(\"http://evil.example\"),bad-email,123\n"
        b"+FormulaName,valid@example.com,9123456789\n"
    )
    up = client.post("/api/upload", files={"file": ("inj.csv", csv_bytes, "text/csv")})
    ds_id = up.json()["dataset"]["id"]

    client.post(
        f"/api/datasets/{ds_id}/map-schema",
        json={"mapping": {"customer_name": "full_name", "mail_id": "email", "mobile_no": "phone"}},
    )
    client.post(f"/api/datasets/{ds_id}/clean", json={"preview_only": False})

    cleaned_res = client.get(f"/api/datasets/{ds_id}/export?kind=cleaned")
    assert cleaned_res.status_code == 200
    assert "text/csv" in cleaned_res.headers["content-type"]
    # Mapped standard header names used
    assert "full_name,email,phone" in cleaned_res.text
    # '+' formula prefix sanitized with leading single quote
    assert "'+Formulaname" in cleaned_res.text or "'+FormulaName" in cleaned_res.text
    # Valid Alice row present
    assert "alice@example.com" in cleaned_res.text
    # Invalid row excluded from cleaned CSV
    assert "bad-email" not in cleaned_res.text

    invalid_res = client.get(f"/api/datasets/{ds_id}/export?kind=invalid")
    assert invalid_res.status_code == 200
    assert "validation_errors" in invalid_res.text
    assert "'=hyperlink" in invalid_res.text.lower()
    assert "mail_id:invalid_email" in invalid_res.text

    report_res = client.get(f"/api/datasets/{ds_id}/export?kind=report")
    assert report_res.status_code == 200
    report_json = json.loads(report_res.text)
    assert report_json["total_records"] == 3
    assert report_json["valid_records"] == 2
    assert report_json["invalid_records"] == 1
    assert "score_formula" in report_json


def test_dashboard_metrics_and_cascade_delete(test_env):
    client = test_env["client"]
    upload_dir: Path = test_env["upload_dir"]

    csv_bytes = b"full_name,email,phone\nAlice,alice@example.com,9876543210\n"
    up = client.post("/api/upload", files={"file": ("life.csv", csv_bytes, "text/csv")})
    ds_id = up.json()["dataset"]["id"]
    client.post(f"/api/datasets/{ds_id}/analyze")

    dash = client.get("/api/dashboard").json()
    assert dash["total_datasets"] == 1
    assert dash["total_records_processed"] == 1
    assert dash["valid_records"] == 1

    assert len(list(upload_dir.glob("*.csv"))) == 1

    del_res = client.delete(f"/api/datasets/{ds_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

    # File on disk and DB dataset must both be gone
    assert len(list(upload_dir.glob("*.csv"))) == 0
    assert client.get(f"/api/datasets/{ds_id}").status_code == 404
    assert client.get("/api/dashboard").json()["total_datasets"] == 0


def test_missing_dataset_returns_404_across_endpoints(test_env):
    client = test_env["client"]
    assert client.get("/api/datasets/9999").status_code == 404
    assert client.get("/api/datasets/9999/preview").status_code == 404
    assert client.post("/api/datasets/9999/analyze").status_code == 404
    assert client.post("/api/datasets/9999/clean", json={"preview_only": True}).status_code == 404
    assert client.get("/api/datasets/9999/report").status_code == 404
    assert client.get("/api/datasets/9999/export").status_code == 404
    assert client.delete("/api/datasets/9999").status_code == 404
