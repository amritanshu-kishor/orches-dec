"""Verify integrity, readability, schemas, and SHA-256 checksums of the challenge dataset.

Usage:
    python scripts/dataset_integrity_check.py --dataset-dir dataset
    python scripts/dataset_integrity_check.py --dataset-dir dataset --json-out docs/audit/integrity_manifest.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

EXPECTED_DATABASES: tuple[str, ...] = (
    "ab_tests.sqlite",
    "ad_limits.sqlite",
    "ads.sqlite",
    "case_scopes.sqlite",
    "delivery_report.sqlite",
    "outcome_reports.sqlite",
    "secondary_reports.sqlite",
    "video_segment_metrics.sqlite",
)

EXPECTED_CSVS: tuple[str, ...] = (
    "marketing_requests.csv",
    "sample_marketing_requests.csv",
    "sample_output.csv",
    "output.csv",
)

EXPECTED_DOCS: tuple[str, ...] = ("output_json.md",)

EXPECTED_BRIEF_COUNT = 30

OUTPUT_CSV_HEADER: list[str] = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


@dataclass(frozen=True)
class FileChecksum:
    """Size and SHA-256 digest for a single dataset file."""

    relative_path: str
    size_bytes: int
    sha256: str


@dataclass
class DatabaseCheck:
    """Read-only verification result for a single SQLite database."""

    filename: str
    exists: bool
    integrity_ok: bool
    tables: dict[str, int] = field(default_factory=dict)
    error: str | None = None


@dataclass
class CsvCheck:
    """Verification result for a single CSV file."""

    filename: str
    exists: bool
    headers: list[str] = field(default_factory=list)
    row_count: int = 0
    error: str | None = None


@dataclass
class IntegrityReport:
    """Complete Stage 0 dataset integrity report."""

    dataset_dir: str
    databases: list[DatabaseCheck] = field(default_factory=list)
    csvs: list[CsvCheck] = field(default_factory=list)
    brief_count: int = 0
    media_file_count: int = 0
    missing_media_refs: list[str] = field(default_factory=list)
    traversal_media_refs: list[str] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)
    checksums: list[FileChecksum] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Return True if all integrity checks passed without errors."""
        if self.missing_files or self.missing_media_refs or self.traversal_media_refs:
            return False
        if self.brief_count != EXPECTED_BRIEF_COUNT:
            return False
        if any(
            not db.exists or not db.integrity_ok or db.error for db in self.databases
        ):
            return False
        return not any(not csv_item.exists or csv_item.error for csv_item in self.csvs)


def compute_sha256(path: Path) -> str:
    """Compute the hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def open_sqlite_readonly(db_path: Path) -> sqlite3.Connection:
    """Open an existing SQLite database strictly in read-only URI mode."""
    resolved = db_path.resolve()
    uri = f"file:{resolved.as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def check_database(db_path: Path) -> DatabaseCheck:
    """Verify a SQLite database opens read-only, passes integrity_check, and list tables."""
    if not db_path.is_file():
        return DatabaseCheck(
            filename=db_path.name,
            exists=False,
            integrity_ok=False,
            error=f"Missing database file: {db_path}",
        )

    try:
        conn = open_sqlite_readonly(db_path)
    except sqlite3.Error as exc:
        return DatabaseCheck(
            filename=db_path.name,
            exists=True,
            integrity_ok=False,
            error=f"Failed to open read-only: {exc}",
        )

    try:
        cur = conn.cursor()
        integrity_row = cur.execute("PRAGMA integrity_check;").fetchone()
        integrity_ok = integrity_row is not None and integrity_row[0] == "ok"

        table_rows = cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        ).fetchall()
        tables: dict[str, int] = {}
        for (table_name,) in table_rows:
            quoted_name = '"' + table_name.replace('"', '""') + '"'
            count_row = cur.execute(f"SELECT COUNT(*) FROM {quoted_name};").fetchone()
            tables[table_name] = int(count_row[0]) if count_row else 0

        if not tables:
            return DatabaseCheck(
                filename=db_path.name,
                exists=True,
                integrity_ok=integrity_ok,
                tables=tables,
                error="Database contains zero user tables.",
            )

        return DatabaseCheck(
            filename=db_path.name,
            exists=True,
            integrity_ok=integrity_ok,
            tables=tables,
            error=None
            if integrity_ok
            else f"PRAGMA integrity_check returned: {integrity_row}",
        )
    except sqlite3.Error as exc:
        return DatabaseCheck(
            filename=db_path.name,
            exists=True,
            integrity_ok=False,
            error=f"SQLite query error: {exc}",
        )
    finally:
        conn.close()


def check_csv(csv_path: Path) -> CsvCheck:
    """Verify a CSV file is readable UTF-8 and inspect its header and row count."""
    if not csv_path.is_file():
        return CsvCheck(
            filename=csv_path.name,
            exists=False,
            error=f"Missing CSV file: {csv_path}",
        )

    try:
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle)
            headers = next(reader, [])
            row_count = sum(1 for _ in reader)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        return CsvCheck(
            filename=csv_path.name,
            exists=True,
            error=f"Failed to read CSV: {exc}",
        )

    if not headers:
        return CsvCheck(
            filename=csv_path.name,
            exists=True,
            error="CSV file has an empty header.",
        )

    if (
        csv_path.name in {"output.csv", "sample_output.csv"}
        and headers != OUTPUT_CSV_HEADER
    ):
        return CsvCheck(
            filename=csv_path.name,
            exists=True,
            headers=headers,
            row_count=row_count,
            error=f"Unexpected output header: {headers}",
        )

    return CsvCheck(
        filename=csv_path.name,
        exists=True,
        headers=headers,
        row_count=row_count,
    )


def resolve_safe_media_path(
    dataset_dir: Path, raw_path: str
) -> tuple[bool, Path | None]:
    """Resolve a media path safely inside dataset_dir, rejecting path traversal."""
    cleaned = raw_path.strip()
    if not cleaned:
        return False, None

    candidate = Path(cleaned)
    if candidate.is_absolute():
        return False, None

    dataset_root = dataset_dir.resolve()
    media_root = (dataset_dir / "media").resolve()

    # Media paths in ads.sqlite may be relative to dataset/ (e.g. 'media/...') or dataset/media/
    target = (dataset_root / candidate).resolve()
    if target == dataset_root or dataset_root not in target.parents:
        return False, None

    if media_root not in target.parents and not target.exists():
        alt = (media_root / candidate).resolve()
        if media_root in alt.parents:
            return True, alt

    return True, target


def check_media_references(dataset_dir: Path) -> tuple[list[str], list[str]]:
    """Verify media_path values in ads.sqlite resolve to existing files inside dataset/."""
    ads_db = dataset_dir / "ads.sqlite"
    if not ads_db.is_file():
        return [], []

    missing: list[str] = []
    traversal: list[str] = []

    conn = open_sqlite_readonly(ads_db)
    try:
        cur = conn.cursor()
        cols = [row[1] for row in cur.execute("PRAGMA table_info(ads);").fetchall()]
        if "media_path" not in cols:
            return [], []

        rows = cur.execute(
            "SELECT DISTINCT media_path FROM ads WHERE media_path IS NOT NULL AND TRIM(media_path) != '';"
        ).fetchall()
        for (raw_field,) in rows:
            for raw_line in str(raw_field).splitlines():
                cleaned = raw_line.strip()
                if not cleaned:
                    continue
                safe, resolved = resolve_safe_media_path(dataset_dir, cleaned)
                if not safe or resolved is None:
                    traversal.append(cleaned)
                elif not resolved.is_file():
                    missing.append(cleaned)
    finally:
        conn.close()

    return missing, traversal


def run_integrity_check(dataset_dir: Path) -> IntegrityReport:
    """Run all Stage 0 dataset integrity checks and collect SHA-256 checksums."""
    report = IntegrityReport(dataset_dir=dataset_dir.as_posix())

    for db_name in EXPECTED_DATABASES:
        db_check = check_database(dataset_dir / db_name)
        report.databases.append(db_check)
        if not db_check.exists:
            report.missing_files.append(db_name)

    for csv_name in EXPECTED_CSVS:
        csv_check = check_csv(dataset_dir / csv_name)
        report.csvs.append(csv_check)
        if not csv_check.exists:
            report.missing_files.append(csv_name)

    for doc_name in EXPECTED_DOCS:
        if not (dataset_dir / doc_name).is_file():
            report.missing_files.append(doc_name)

    briefs_dir = dataset_dir / "campaign_briefs"
    if briefs_dir.is_dir():
        brief_files = sorted(
            p for p in briefs_dir.iterdir() if p.is_file() and p.suffix == ".md"
        )
        report.brief_count = len(brief_files)
    else:
        report.missing_files.append("campaign_briefs/")

    media_dir = dataset_dir / "media"
    if media_dir.is_dir():
        media_files = [p for p in media_dir.rglob("*") if p.is_file()]
        report.media_file_count = len(media_files)
    else:
        report.missing_files.append("media/")

    missing_refs, traversal_refs = check_media_references(dataset_dir)
    report.missing_media_refs = missing_refs
    report.traversal_media_refs = traversal_refs

    all_files = sorted(p for p in dataset_dir.rglob("*") if p.is_file())
    for file_path in all_files:
        rel = file_path.relative_to(dataset_dir).as_posix()
        report.checksums.append(
            FileChecksum(
                relative_path=rel,
                size_bytes=file_path.stat().st_size,
                sha256=compute_sha256(file_path),
            )
        )

    return report


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for dataset integrity verification."""
    parser = argparse.ArgumentParser(
        description="Verify Stage 0 dataset integrity and checksums."
    )
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path("dataset"),
        help="Path to the challenge dataset directory (default: dataset).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write full JSON integrity report and checksums.",
    )
    args = parser.parse_args(argv)

    if not args.dataset_dir.is_dir():
        print(
            f"ERROR: Dataset directory not found: {args.dataset_dir}", file=sys.stderr
        )
        return 1

    report = run_integrity_check(args.dataset_dir)

    print(f"Dataset directory: {report.dataset_dir}")
    print(f"Databases checked: {len(report.databases)}/{len(EXPECTED_DATABASES)}")
    for db in report.databases:
        status = (
            "OK"
            if db.exists and db.integrity_ok and not db.error
            else f"FAIL ({db.error})"
        )
        print(f"  - {db.filename}: {status} | tables={db.tables}")

    print(f"CSVs checked: {len(report.csvs)}/{len(EXPECTED_CSVS)}")
    for csv_item in report.csvs:
        status = (
            "OK"
            if csv_item.exists and not csv_item.error
            else f"FAIL ({csv_item.error})"
        )
        print(f"  - {csv_item.filename}: {status} | rows={csv_item.row_count}")

    print(f"Campaign briefs: {report.brief_count}/{EXPECTED_BRIEF_COUNT}")
    print(f"Media files: {report.media_file_count}")
    print(f"Missing media refs: {len(report.missing_media_refs)}")
    print(f"Unsafe media refs: {len(report.traversal_media_refs)}")
    print(f"Total dataset files hashed: {len(report.checksums)}")

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(report)
        payload["passed"] = report.passed
        args.json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote JSON report to: {args.json_out}")

    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
