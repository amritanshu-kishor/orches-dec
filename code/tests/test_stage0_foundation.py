"""Stage 0 foundation, dataset integrity, and audit validation tests."""

from __future__ import annotations

import importlib
import json
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "dataset"
SCRIPTS_DIR = REPO_ROOT / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dataset_audit  # noqa: E402
import dataset_integrity_check as integrity  # noqa: E402


def test_python_package_imports() -> None:
    """Verify the Stage 0 backend package is importable."""
    pkg = importlib.import_module("backend")
    assert pkg is not None


def test_all_databases_exist_open_readonly_and_have_expected_tables() -> None:
    """Verify all 8 SQLite DBs exist, open read-only, and contain expected tables."""
    expected_tables = {
        "ab_tests.sqlite": "ab_tests",
        "ad_limits.sqlite": "ad_limits",
        "ads.sqlite": "ads",
        "case_scopes.sqlite": "case_scopes",
        "delivery_report.sqlite": "delivery_report",
        "outcome_reports.sqlite": "outcome_reports",
        "secondary_reports.sqlite": "secondary_reports",
        "video_segment_metrics.sqlite": "video_segment_metrics",
    }
    for db_name, table_name in expected_tables.items():
        db_path = DATASET_DIR / db_name
        assert db_path.is_file(), f"Missing database: {db_path}"
        check = integrity.check_database(db_path)
        assert check.exists and check.integrity_ok and check.error is None
        assert table_name in check.tables
        assert check.tables[table_name] > 0


def test_readonly_connection_blocks_writes() -> None:
    """Verify open_sqlite_readonly rejects write operations."""
    conn = integrity.open_sqlite_readonly(DATASET_DIR / "ads.sqlite")
    try:
        try:
            conn.execute("CREATE TABLE should_fail (x INT);")
            raise AssertionError("Expected OperationalError on read-only connection")
        except sqlite3.OperationalError:
            pass
    finally:
        conn.close()


def test_required_csv_headers_and_counts() -> None:
    """Verify all 4 dataset CSVs have expected headers and row counts."""
    report = integrity.run_integrity_check(DATASET_DIR)
    csv_map = {c.filename: c for c in report.csvs}

    assert csv_map["marketing_requests.csv"].row_count == 500
    assert csv_map["sample_marketing_requests.csv"].row_count == 37
    assert csv_map["sample_output.csv"].row_count == 37
    assert csv_map["output.csv"].row_count == 0
    assert csv_map["output.csv"].headers == integrity.OUTPUT_CSV_HEADER
    assert csv_map["sample_output.csv"].headers == integrity.OUTPUT_CSV_HEADER


def test_media_references_and_traversal_guard() -> None:
    """Verify all ads media_path entries resolve safely and traversal is rejected."""
    missing, traversal = integrity.check_media_references(DATASET_DIR)
    assert missing == []
    assert traversal == []

    safe_outside, _ = integrity.resolve_safe_media_path(DATASET_DIR, "../../etc/passwd")
    assert safe_outside is False


def test_integrity_manifest_matches_current_dataset_files() -> None:
    """Verify no original dataset file was modified since Stage 0 manifest generation."""
    manifest_path = REPO_ROOT / "docs" / "audit" / "integrity_manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    recorded = {entry["relative_path"]: entry["sha256"] for entry in manifest["checksums"]}

    for rel_path, expected_sha in recorded.items():
        target = DATASET_DIR / rel_path
        assert target.is_file(), f"Missing dataset file: {rel_path}"
        actual_sha = integrity.compute_sha256(target)
        assert actual_sha == expected_sha, f"Modified dataset file: {rel_path}"


def test_audit_script_completes_cleanly(tmp_path: Path) -> None:
    """Verify dataset_audit.py executes end-to-end and reports zero orphans."""
    out_json = tmp_path / "audit_summary.json"
    rc = dataset_audit.main(["--dataset-dir", str(DATASET_DIR), "--out-json", str(out_json)])
    assert rc == 0
    summary = json.loads(out_json.read_text(encoding="utf-8"))
    orphans = summary["relationships_and_temporal"]["orphans"]
    assert orphans["missing_briefs_for_requests"] == []
    assert orphans["deliv_orphan_ads"] == 0
    assert orphans["deliv_orphan_scopes"] == 0
    assert orphans["outcome_orphan_deliv"] == 0
    assert orphans["sec_orphan_deliv"] == 0
