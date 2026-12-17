"""Tests for CSV upload validation, parsing, leading-zero preservation, and preview."""

from pathlib import Path


def test_upload_valid_csv_preserves_leading_zeros_and_raw_file(test_env):
    client = test_env["client"]
    upload_dir: Path = test_env["upload_dir"]

    csv_bytes = (
        b"full_name,email,phone\n"
        b"Alice,alice@example.com,0987654321\n"
        b"Bob,bob@example.com,+1 212-555-0199\n"
    )
    res = client.post("/api/upload", files={"file": ("customers.csv", csv_bytes, "text/csv")})
    assert res.status_code == 201
    payload = res.json()
    assert payload["dataset"]["filename"] == "customers.csv"
    assert payload["dataset"]["row_count"] == 2
    assert payload["dataset"]["column_count"] == 3
    assert payload["preview_rows"][0]["phone"] == "0987654321"

    saved_files = list(upload_dir.glob("*.csv"))
    assert len(saved_files) == 1
    assert saved_files[0].read_bytes() == csv_bytes


def test_upload_rejects_non_csv_extension(test_env):
    client = test_env["client"]
    res = client.post("/api/upload", files={"file": ("notes.txt", b"a,b\n1,2\n", "text/plain")})
    assert res.status_code == 400
    assert "Only .csv files" in res.json()["detail"]


def test_upload_rejects_empty_file(test_env):
    client = test_env["client"]
    res = client.post("/api/upload", files={"file": ("empty.csv", b"", "text/csv")})
    assert res.status_code == 400
    assert "empty" in res.json()["detail"].lower()


def test_upload_rejects_binary_file_with_csv_extension(test_env):
    client = test_env["client"]
    res = client.post(
        "/api/upload",
        files={"file": ("fake.csv", b"\x89PNG\r\n\x1a\n\x00\x00\x00", "text/csv")},
    )
    assert res.status_code == 400
    assert "binary" in res.json()["detail"].lower()


def test_upload_rejects_header_only_csv(test_env):
    client = test_env["client"]
    res = client.post("/api/upload", files={"file": ("headers_only.csv", b"name,email\n", "text/csv")})
    assert res.status_code == 400


def test_upload_rejects_file_exceeding_size_limit(test_env):
    client = test_env["client"]
    oversized = b"name,email\n" + (b"Alice,alice@example.com\n" * 60000)
    res = client.post("/api/upload", files={"file": ("big.csv", oversized, "text/csv")})
    assert res.status_code == 413


def test_upload_rejects_duplicate_column_headers(test_env):
    client = test_env["client"]
    csv_bytes = b"email,email\nalice@example.com,alice2@example.com\n"
    res = client.post("/api/upload", files={"file": ("dup_headers.csv", csv_bytes, "text/csv")})
    assert res.status_code == 400
    assert "Duplicate column header" in res.json()["detail"]


def test_preview_respects_limit_parameter(test_env):
    client = test_env["client"]
    rows = "\n".join([f"User {i},user{i}@example.com,987654321{i % 10}" for i in range(25)])
    csv_bytes = f"full_name,email,phone\n{rows}\n".encode("utf-8")

    up = client.post("/api/upload", files={"file": ("many.csv", csv_bytes, "text/csv")})
    ds_id = up.json()["dataset"]["id"]

    prev = client.get(f"/api/datasets/{ds_id}/preview?limit=15")
    assert prev.status_code == 200
    assert len(prev.json()["preview_rows"]) == 15
    assert prev.json()["row_count"] == 25

