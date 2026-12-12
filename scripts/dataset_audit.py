"""Systematic Stage 0 audit of SQLite schemas, relationships, CSVs, briefs, temporal semantics, and media.

Usage:
    python scripts/dataset_audit.py --dataset-dir dataset --out-json docs/audit/audit_summary.json
"""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from dataset_integrity_check import (
    EXPECTED_DATABASES,
    open_sqlite_readonly,
    resolve_safe_media_path,
)


def inspect_sqlite_schemas(dataset_dir: Path) -> dict[str, Any]:
    """Inspect tables, columns, indexes, foreign keys, DDL, and sample rows for all 8 SQLite DBs."""
    schemas: dict[str, Any] = {}
    for db_name in EXPECTED_DATABASES:
        db_path = dataset_dir / db_name
        conn = open_sqlite_readonly(db_path)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.cursor()
            master_rows = cur.execute(
                "SELECT name, type, sql FROM sqlite_master "
                "WHERE type IN ('table', 'index', 'view') AND name NOT LIKE 'sqlite_%' "
                "ORDER BY type, name;"
            ).fetchall()
            tables: dict[str, Any] = {}
            for row in master_rows:
                if row["type"] != "table":
                    continue
                tname = str(row["name"])
                quoted = '"' + tname.replace('"', '""') + '"'
                cols = [
                    dict(r)
                    for r in cur.execute(f"PRAGMA table_info({quoted});").fetchall()
                ]
                fks = [
                    dict(r)
                    for r in cur.execute(
                        f"PRAGMA foreign_key_list({quoted});"
                    ).fetchall()
                ]
                idxs = []
                for idx_row in cur.execute(f"PRAGMA index_list({quoted});").fetchall():
                    idx_dict = dict(idx_row)
                    idx_name = str(idx_dict["name"])
                    q_idx = '"' + idx_name.replace('"', '""') + '"'
                    idx_cols = [
                        dict(r)
                        for r in cur.execute(f"PRAGMA index_info({q_idx});").fetchall()
                    ]
                    idx_dict["columns"] = idx_cols
                    idxs.append(idx_dict)
                count_row = cur.execute(f"SELECT COUNT(*) FROM {quoted};").fetchone()
                row_count = int(count_row[0]) if count_row else 0
                sample_rows = [
                    dict(r)
                    for r in cur.execute(f"SELECT * FROM {quoted} LIMIT 3;").fetchall()
                ]
                tables[tname] = {
                    "ddl": row["sql"],
                    "row_count": row_count,
                    "columns": cols,
                    "foreign_keys": fks,
                    "indexes": idxs,
                    "sample_rows": sample_rows,
                }
            schemas[db_name] = {
                "size_bytes": db_path.stat().st_size,
                "tables": tables,
            }
        finally:
            conn.close()
    return schemas


def inspect_csvs(dataset_dir: Path) -> dict[str, Any]:
    """Inspect headers, row counts, null counts, and distributions for all dataset CSVs."""
    results: dict[str, Any] = {}
    for csv_name in (
        "marketing_requests.csv",
        "sample_marketing_requests.csv",
        "sample_output.csv",
        "output.csv",
    ):
        path = dataset_dir / csv_name
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            headers = list(reader.fieldnames or [])
            rows = list(reader)

        null_counts = {h: 0 for h in headers}
        for row in rows:
            for h in headers:
                val = row.get(h)
                if val is None or val == "":
                    null_counts[h] += 1

        summary: dict[str, Any] = {
            "headers": headers,
            "row_count": len(rows),
            "null_counts": null_counts,
        }

        if "case_id" in headers and rows:
            case_ids = [r["case_id"] for r in rows]
            summary["unique_case_ids"] = len(set(case_ids))
            summary["duplicate_case_ids"] = len(case_ids) - len(set(case_ids))

        if (
            csv_name in {"marketing_requests.csv", "sample_marketing_requests.csv"}
            and rows
        ):
            for col in (
                "objective",
                "primary_metric",
                "secondary_metric",
                "secondary_operator",
                "request_type",
                "currency",
            ):
                if col in headers:
                    summary[f"dist_{col}"] = dict(Counter(r[col] for r in rows))
            if "as_of" in headers:
                dates = sorted(r["as_of"] for r in rows if r["as_of"])
                summary["as_of_range"] = [dates[0], dates[-1]] if dates else []
            if "budget_usd" in headers:
                budgets = [float(r["budget_usd"]) for r in rows if r["budget_usd"]]
                summary["budget_usd_range"] = (
                    [min(budgets), max(budgets)] if budgets else []
                )
            if "campaign_id" in headers:
                summary["unique_campaigns"] = len({r["campaign_id"] for r in rows})

        results[csv_name] = summary

    # Verify sample_output matches sample_marketing_requests by case_id
    with (dataset_dir / "sample_marketing_requests.csv").open(
        "r", encoding="utf-8", newline=""
    ) as h1:
        sample_req_ids = [r["case_id"] for r in csv.DictReader(h1)]
    with (dataset_dir / "sample_output.csv").open(
        "r", encoding="utf-8", newline=""
    ) as h2:
        sample_out_ids = [r["case_id"] for r in csv.DictReader(h2)]
    results["sample_case_id_match"] = {
        "exact_set_match": set(sample_req_ids) == set(sample_out_ids),
        "exact_order_match": sample_req_ids == sample_out_ids,
        "missing_in_output": sorted(set(sample_req_ids) - set(sample_out_ids)),
        "extra_in_output": sorted(set(sample_out_ids) - set(sample_req_ids)),
    }
    return results


def _load_table(
    dataset_dir: Path, db_name: str, table_name: str
) -> list[dict[str, Any]]:
    conn = open_sqlite_readonly(dataset_dir / db_name)
    conn.row_factory = sqlite3.Row
    try:
        quoted = '"' + table_name.replace('"', '""') + '"'
        return [dict(r) for r in conn.execute(f"SELECT * FROM {quoted};").fetchall()]
    finally:
        conn.close()


def inspect_relationships_and_temporal(dataset_dir: Path) -> dict[str, Any]:
    """Audit cross-database join keys, orphan counts, temporal cutoffs, and media references."""
    with (dataset_dir / "marketing_requests.csv").open(
        "r", encoding="utf-8", newline=""
    ) as h:
        scored_reqs = list(csv.DictReader(h))
    with (dataset_dir / "sample_marketing_requests.csv").open(
        "r", encoding="utf-8", newline=""
    ) as h:
        sample_reqs = list(csv.DictReader(h))

    all_reqs = scored_reqs + sample_reqs
    req_by_case = {r["case_id"]: r for r in all_reqs}
    brief_map: dict[str, str] = {}
    for p in sorted((dataset_dir / "campaign_briefs").glob("*.md")):
        text = p.read_text(encoding="utf-8")
        for line in text.splitlines():
            if "**Campaign ID**" in line and "`" in line:
                cid = line.split("`")[1].strip()
                brief_map[cid] = p.name
                break
    brief_ids = set(brief_map.keys())

    ads = _load_table(dataset_dir, "ads.sqlite", "ads")
    scopes = _load_table(dataset_dir, "case_scopes.sqlite", "case_scopes")
    deliveries = _load_table(dataset_dir, "delivery_report.sqlite", "delivery_report")
    outcomes = _load_table(dataset_dir, "outcome_reports.sqlite", "outcome_reports")
    secondaries = _load_table(
        dataset_dir, "secondary_reports.sqlite", "secondary_reports"
    )
    ad_limits = _load_table(dataset_dir, "ad_limits.sqlite", "ad_limits")
    ab_tests = _load_table(dataset_dir, "ab_tests.sqlite", "ab_tests")
    video_segs = _load_table(
        dataset_dir, "video_segment_metrics.sqlite", "video_segment_metrics"
    )

    ad_ids = {r["ad_id"] for r in ads}
    scope_ids = {r["scope_id"] for r in scopes}
    delivery_ids = {r["delivery_id"] for r in deliveries}
    req_case_ids = set(req_by_case.keys())
    req_campaign_ids = {r["campaign_id"] for r in all_reqs}

    scope_by_id = {r["scope_id"]: r for r in scopes}
    deliv_by_id = {r["delivery_id"]: r for r in deliveries}

    def _case_for_scope(scope_id: str | None) -> str | None:
        if not scope_id:
            return None
        sc = scope_by_id.get(scope_id)
        return str(sc["case_id"]) if sc and sc.get("case_id") else None

    def _case_for_delivery(delivery_id: str | None) -> str | None:
        if not delivery_id:
            return None
        d = deliv_by_id.get(delivery_id)
        return _case_for_scope(d.get("scope_id")) if d else None

    # Check campaign_briefs coverage
    missing_briefs = sorted(req_campaign_ids - brief_ids)

    # Check joins
    scope_null_cases = sum(1 for r in scopes if r.get("case_id") is None)
    scope_orphan_cases = sorted(
        {r["case_id"] for r in scopes if r.get("case_id") is not None} - req_case_ids
    )
    scored_without_scopes = sorted(
        {r["case_id"] for r in scored_reqs} - {r["case_id"] for r in scopes}
    )
    sample_without_scopes = sorted(
        {r["case_id"] for r in sample_reqs} - {r["case_id"] for r in scopes}
    )

    deliv_orphan_ads = sorted({r["ad_id"] for r in deliveries} - ad_ids)
    deliv_orphan_scopes = sorted({r["scope_id"] for r in deliveries} - scope_ids)

    outcome_orphan_deliv = sorted({r["delivery_id"] for r in outcomes} - delivery_ids)
    sec_orphan_deliv = sorted({r["delivery_id"] for r in secondaries} - delivery_ids)
    limit_orphan_ads = sorted({r["ad_id"] for r in ad_limits} - ad_ids)
    limit_orphan_scopes = sorted(
        {r["scope_id"] for r in ad_limits if r.get("scope_id")} - scope_ids
    )
    ab_orphan_deliv = sorted({r["delivery_id"] for r in ab_tests} - delivery_ids)
    vseg_orphan_deliv = sorted({r["delivery_id"] for r in video_segs} - delivery_ids)

    # Temporal audit: compare reported_on / settles_on / effective_on / delivery_date against request as_of
    deliv_after_as_of = 0
    for d in deliveries:
        d_cid = _case_for_scope(d.get("scope_id"))
        req = req_by_case.get(d_cid) if d_cid else None
        if (
            req
            and d.get("delivery_date")
            and req.get("as_of")
            and str(d["delivery_date"]) > str(req["as_of"])
        ):
            deliv_after_as_of += 1

    outcomes_reported_after_as_of = 0
    outcomes_settles_after_as_of = 0
    outcomes_count_null = 0
    outcomes_count_zero = 0
    outcomes_per_deliv_event: Counter[tuple[str, str, str]] = Counter()
    for o in outcomes:
        outcomes_per_deliv_event[
            (str(o["delivery_id"]), str(o["event"]), str(o["stage"]))
        ] += 1
        if o.get("count") is None:
            outcomes_count_null += 1
        elif o.get("count") == 0:
            outcomes_count_zero += 1
        o_cid = _case_for_delivery(o.get("delivery_id"))
        req = req_by_case.get(o_cid) if o_cid else None
        if req and req.get("as_of"):
            as_of = str(req["as_of"])
            if o.get("reported_on") and str(o["reported_on"]) > as_of:
                outcomes_reported_after_as_of += 1
            if o.get("settles_on") and str(o["settles_on"]) > as_of:
                outcomes_settles_after_as_of += 1

    sec_reported_after_as_of = 0
    sec_settles_after_as_of = 0
    sec_num_null = 0
    sec_denom_zero = 0
    sec_per_deliv_metric: Counter[tuple[str, str]] = Counter()
    for s in secondaries:
        sec_per_deliv_metric[(str(s["delivery_id"]), str(s["metric"]))] += 1
        if s.get("numerator") is None:
            sec_num_null += 1
        if s.get("denominator") == 0:
            sec_denom_zero += 1
        s_cid = _case_for_delivery(s.get("delivery_id"))
        req = req_by_case.get(s_cid) if s_cid else None
        if req and req.get("as_of"):
            as_of = str(req["as_of"])
            if s.get("reported_on") and str(s["reported_on"]) > as_of:
                sec_reported_after_as_of += 1
            if s.get("settles_on") and str(s["settles_on"]) > as_of:
                sec_settles_after_as_of += 1

    limits_reported_after_as_of = 0
    limits_effective_after_as_of = 0
    for lim in ad_limits:
        lim_cid = _case_for_scope(lim.get("scope_id"))
        req = req_by_case.get(lim_cid) if lim_cid else None
        if req and req.get("as_of"):
            as_of = str(req["as_of"])
            if lim.get("reported_on") and str(lim["reported_on"]) > as_of:
                limits_reported_after_as_of += 1
            if lim.get("effective_on") and str(lim["effective_on"]) > as_of:
                limits_effective_after_as_of += 1

    ab_reported_after_as_of = 0
    for ab in ab_tests:
        ab_cid = _case_for_delivery(ab.get("delivery_id"))
        req = req_by_case.get(ab_cid) if ab_cid else None
        if (
            req
            and req.get("as_of")
            and ab.get("reported_on")
            and str(ab["reported_on"]) > str(req["as_of"])
        ):
            ab_reported_after_as_of += 1

    vseg_reported_after_as_of = 0
    for vs in video_segs:
        vs_cid = _case_for_delivery(vs.get("delivery_id"))
        req = req_by_case.get(vs_cid) if vs_cid else None
        if (
            req
            and req.get("as_of")
            and vs.get("reported_on")
            and str(vs["reported_on"]) > str(req["as_of"])
        ):
            vseg_reported_after_as_of += 1

    # Media audit
    dataset_root = dataset_dir.resolve()
    media_files = sorted(
        p.relative_to(dataset_dir).as_posix()
        for p in (dataset_dir / "media").rglob("*")
        if p.is_file()
    )
    media_ext_counts = Counter(Path(m).suffix.lower() for m in media_files)
    referenced_paths: dict[str, list[str]] = {}
    missing_media: list[dict[str, str]] = []
    multi_asset_ads: list[dict[str, Any]] = []
    for ad in ads:
        raw = ad.get("media_path")
        if raw:
            lines = [ln.strip() for ln in str(raw).splitlines() if ln.strip()]
            if len(lines) > 1:
                multi_asset_ads.append(
                    {"ad_id": str(ad["ad_id"]), "asset_count": len(lines)}
                )
            for line in lines:
                safe, resolved = resolve_safe_media_path(dataset_dir, line)
                if safe and resolved is not None and resolved.is_file():
                    rel = resolved.relative_to(dataset_root).as_posix()
                    referenced_paths.setdefault(rel, []).append(str(ad["ad_id"]))
                else:
                    missing_media.append(
                        {"ad_id": str(ad["ad_id"]), "media_path": line}
                    )

    unreferenced_media = sorted(set(media_files) - set(referenced_paths.keys()))

    return {
        "counts": {
            "scored_requests": len(scored_reqs),
            "sample_requests": len(sample_reqs),
            "campaign_briefs": len(brief_ids),
            "ads": len(ads),
            "case_scopes": len(scopes),
            "delivery_report": len(deliveries),
            "outcome_reports": len(outcomes),
            "secondary_reports": len(secondaries),
            "ad_limits": len(ad_limits),
            "ab_tests": len(ab_tests),
            "video_segment_metrics": len(video_segs),
        },
        "orphans": {
            "missing_briefs_for_requests": missing_briefs,
            "scope_null_cases_peer": scope_null_cases,
            "scope_orphan_cases": len(scope_orphan_cases),
            "scored_without_scopes": len(scored_without_scopes),
            "sample_without_scopes": len(sample_without_scopes),
            "deliv_orphan_ads": len(deliv_orphan_ads),
            "deliv_orphan_scopes": len(deliv_orphan_scopes),
            "outcome_orphan_deliv": len(outcome_orphan_deliv),
            "sec_orphan_deliv": len(sec_orphan_deliv),
            "limit_orphan_ads": len(limit_orphan_ads),
            "limit_orphan_scopes": len(limit_orphan_scopes),
            "ab_orphan_deliv": len(ab_orphan_deliv),
            "vseg_orphan_deliv": len(vseg_orphan_deliv),
        },
        "temporal": {
            "deliveries_after_as_of": deliv_after_as_of,
            "outcomes_reported_after_as_of": outcomes_reported_after_as_of,
            "outcomes_settles_after_as_of": outcomes_settles_after_as_of,
            "outcomes_count_null": outcomes_count_null,
            "outcomes_count_zero": outcomes_count_zero,
            "outcome_groups_with_multiple_snapshots": sum(
                1 for c in outcomes_per_deliv_event.values() if c > 1
            ),
            "max_outcome_snapshots_per_group": max(
                outcomes_per_deliv_event.values(), default=0
            ),
            "sec_reported_after_as_of": sec_reported_after_as_of,
            "sec_settles_after_as_of": sec_settles_after_as_of,
            "sec_numerator_null": sec_num_null,
            "sec_denominator_zero": sec_denom_zero,
            "sec_groups_with_multiple_snapshots": sum(
                1 for c in sec_per_deliv_metric.values() if c > 1
            ),
            "max_sec_snapshots_per_group": max(
                sec_per_deliv_metric.values(), default=0
            ),
            "limits_reported_after_as_of": limits_reported_after_as_of,
            "limits_effective_after_as_of": limits_effective_after_as_of,
            "ab_reported_after_as_of": ab_reported_after_as_of,
            "vseg_reported_after_as_of": vseg_reported_after_as_of,
        },
        "media": {
            "total_media_files": len(media_files),
            "extension_counts": dict(media_ext_counts),
            "ads_with_media_path": sum(1 for a in ads if a.get("media_path")),
            "ads_without_media_path": sum(1 for a in ads if not a.get("media_path")),
            "multi_asset_ads": multi_asset_ads,
            "missing_media_refs": missing_media,
            "unreferenced_media_files_count": len(unreferenced_media),
            "unreferenced_media_files_sample": unreferenced_media[:10],
        },
    }


def main(argv: list[str] | None = None) -> int:
    """Run full Stage 0 dataset audit and write structured JSON summary."""
    parser = argparse.ArgumentParser(description="Run Stage 0 dataset audit.")
    parser.add_argument("--dataset-dir", type=Path, default=Path("dataset"))
    parser.add_argument(
        "--out-json",
        type=Path,
        default=Path("docs/audit/audit_summary.json"),
    )
    args = parser.parse_args(argv)

    summary = {
        "schemas": inspect_sqlite_schemas(args.dataset_dir),
        "csvs": inspect_csvs(args.dataset_dir),
        "relationships_and_temporal": inspect_relationships_and_temporal(
            args.dataset_dir
        ),
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(
        json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(f"Wrote dataset audit summary to: {args.out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
