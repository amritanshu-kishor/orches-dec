# Stage 0 Dataset Audit

**Challenge:** HackerRank Orchestrate — December 2026 (*Are the Campaigns Working?*)  
**Repository:** `https://github.com/interviewstreet/hackerrank-orchestrate-december26.git` (branch `main`, commit `44cc3a7`)  
**Dataset Path:** `dataset/` (retained intact per `AGENTS.md` and `problem_statement.md`)

## 1. Executive Summary

Stage 0 dataset acquisition, integrity verification, and systematic schema/data auditing are **complete**. All 132 files in `dataset/` were fetched cleanly, hashed (SHA-256), and verified read-only. Zero corrupted databases, zero orphaned foreign references, and zero missing media files were found.

### Key Metrics Observed
- **SQLite databases:** 8 / 8 opened read-only and passed `PRAGMA integrity_check` (`ok`).
- **CSV files:** 4 / 4 verified UTF-8 with expected headers:
  - `marketing_requests.csv`: 500 scored requests (`case_id` unique, 0 duplicates), spanning 30 campaigns (`campaign_01`–`campaign_30`).
  - `sample_marketing_requests.csv`: 37 sample requests (`case_id` unique, 0 duplicates).
  - `sample_output.csv`: 37 worked sample plans matching `sample_marketing_requests.csv` 1-to-1 by `case_id` (both set and order).
  - `output.csv`: 0 data rows (header-only template matching the 8-column output contract).
- **Campaign briefs:** 30 / 30 `.md` files in `dataset/campaign_briefs/`, mapping 1-to-1 to `campaign_01`–`campaign_30` via the `**Campaign ID**` field inside each file.
- **Media assets:** 88 / 88 files in `dataset/media/` (60 `.jpg`, 28 `.mp4`). All 213 `ads` rows with a non-empty `media_path` resolve cleanly inside `dataset/media/`, including 6 carousel/multi-asset ads whose `media_path` contains newline-separated paths (`\n`). 8 `ads` rows are text-only (`media_path` is null/empty).

## 2. File & Database Inventory

| Artifact | Count / Rows | Size (Bytes) | Verification Status |
| --- | --- | --- | --- |
| `ab_tests.sqlite` (`ab_tests`) | 210 | 221,184 | `PRAGMA integrity_check` = `ok` |
| `ad_limits.sqlite` (`ad_limits`) | 792 | 184,320 | `PRAGMA integrity_check` = `ok` |
| `ads.sqlite` (`ads`) | 221 | 81,920 | `PRAGMA integrity_check` = `ok` |
| `case_scopes.sqlite` (`case_scopes`) | 1,239 | 217,088 | `PRAGMA integrity_check` = `ok` |
| `delivery_report.sqlite` (`delivery_report`) | 2,155 | 204,800 | `PRAGMA integrity_check` = `ok` |
| `outcome_reports.sqlite` (`outcome_reports`) | 4,571 | 921,600 | `PRAGMA integrity_check` = `ok` |
| `secondary_reports.sqlite` (`secondary_reports`) | 2,193 | 417,792 | `PRAGMA integrity_check` = `ok` |
| `video_segment_metrics.sqlite` (`video_segment_metrics`) | 594 | 106,496 | `PRAGMA integrity_check` = `ok` |
| `marketing_requests.csv` | 500 | 264,084 | Valid UTF-8, 13 columns |
| `sample_marketing_requests.csv` | 37 | 20,306 | Valid UTF-8, 13 columns |
| `sample_output.csv` | 37 | 204,678 | Valid UTF-8, 8 output columns |
| `output.csv` | 0 (header) | 147 | Valid UTF-8, 8 output columns |
| `campaign_briefs/*.md` | 30 | — | All 30 campaigns covered |
| `media/` | 88 | — | 60 `.jpg`, 28 `.mp4`, 0 missing |

Full per-file SHA-256 checksums and byte sizes are recorded in [`integrity_manifest.json`](integrity_manifest.json).

## 3. Important Findings & Data-Quality Observations

1. **Multi-asset `media_path` encoding:** 6 ads (`ad_33`, `ad_36`, `ad_103`, `ad_104`, `ad_106`, `ad_153`) store multiple image paths separated by `\n` in `ads.media_path`. Naive single-path lookup fails on these rows.
2. **Peer scopes use `NULL` `case_id` and `eligible`:** 45 rows in `case_scopes` have `case_id IS NULL` and `eligible IS NULL`. These correspond to peer/competitor benchmark deliveries (`ads.ad_source = 'peer'`, 14 ads). Client scopes have `eligible = 1` (726 rows) or `eligible = 0` (468 rows).
3. **Strict `as_of` cutoff & settlement semantics:**
   - 54 `outcome_reports` rows and 71 `secondary_reports` rows have `reported_on > as_of` and must be excluded.
   - 32 `outcome_reports` rows and 77 `secondary_reports` rows have `settles_on > as_of` (pending settlement).
   - 116 `ad_limits` rows have `reported_on > as_of` and 184 have `effective_on > as_of`.
4. **Successive reporting snapshots:** 167 `(delivery_id, event, stage)` groups in `outcome_reports` and 76 `(delivery_id, metric)` groups in `secondary_reports` contain up to 3 snapshots. Summing across snapshots would double/triple-count outcomes.
5. **Null vs. Zero distinction:** `outcome_reports.count` has 62 `NULL` rows (pending/unreported) and 40 `0` rows (confirmed zero). `secondary_reports.numerator` has 77 `NULL` rows and 0 zero-denominator rows.
6. **Campaign brief filename vs. ID:** Brief filenames use brand slugs (e.g., `amazon.md`), whereas `marketing_requests.csv` uses `campaign_01`–`campaign_30`. The mapping is stored inside each brief's `**Campaign ID**` line.

## 4. Major Risks for Stage 1+

- **Data leakage:** Including `reported_on > as_of` rows or future `ad_limits` will violate the historical cutoff rule.
- **Snapshot double-counting:** Aggregating `outcome_reports` or `secondary_reports` without deduplicating to the latest snapshot `<= as_of` will corrupt metrics.
- **Ineligible / peer budget allocation:** Allocating budget to `eligible = 0` scopes or `ad_source = 'peer'` ads will fail constraint checks.
- **Unresolved business rules:** Several edge cases (see [`open_questions.md`](open_questions.md)) require explicit policy alignment against `sample_output.csv` before Stage 1 implementation.

## 5. Layout Deviation Note

The Stage 0 prompt suggested `dataset/original/`, but `AGENTS.md`, `README.md`, and `problem_statement.md` require `dataset/` at its original paths. Retaining `dataset/` intact avoids breaking challenge tooling and submission expectations.

## 6. Stage 0 Completion Status

**Complete.** All integrity checks, schema audits, relationship checks, temporal audits, media inventories, and Stage 0 utility tests pass.
