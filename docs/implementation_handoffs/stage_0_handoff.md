# Stage 0 Handoff — Foundation, Dataset & Audit

**Prepared for:** Stage 1+ Implementation (Codex)  
**Repository:** `https://github.com/interviewstreet/hackerrank-orchestrate-december26.git` (branch `main`, commit `44cc3a7`)

## 1. What Was Created

- **Repository & Environment:** Cloned `hackerrank-orchestrate-december26.git` and created a local `.venv` (Python 3.10+) with `code[dev]` (`pydantic`, `pandas`, `fastapi`, `pytest`, `ruff`, `mypy`, `pandas-stubs`).
- **Project Structure:**
  - `code/pyproject.toml`, `code/README.md`, `code/backend/__init__.py`, `code/tests/test_stage0_foundation.py`.
  - Preserved starter files: `code/main.py`, `code/evaluation/main.py`, `code/evaluation/evaluation.md`, `code/evaluation/usage_report.md`.
  - `scripts/dataset_integrity_check.py` and `scripts/dataset_audit.py`.
  - `docs/audit/` (6 audit reports + `integrity_manifest.json`), `dataset/README.md`, and `.gitignore`.

## 2. Where the Dataset Is Stored

- Retained directly under `dataset/` (NOT moved to `dataset/original/`) so challenge paths in `AGENTS.md`, `README.md`, and `problem_statement.md` remain unbroken.
- Contains 132 files: 8 SQLite DBs, 4 CSVs, `output_json.md`, 30 campaign briefs (`dataset/campaign_briefs/*.md`), and 88 media files (`dataset/media/`).

## 3. How to Run Integrity Checks & Tests

From the repository root:

```powershell
.venv\Scripts\python.exe scripts\dataset_integrity_check.py --dataset-dir dataset
.venv\Scripts\python.exe scripts\dataset_audit.py --dataset-dir dataset --out-json docs\audit\audit_summary.json
.venv\Scripts\python.exe -m pytest code/tests
.venv\Scripts\python.exe -m ruff check code scripts
.venv\Scripts\python.exe -m mypy code/backend scripts
```

## 4. Exact Database Schemas & Join Relationships

- **`marketing_requests.csv`** (500 rows) & **`sample_marketing_requests.csv`** (37 rows): `case_id`, `campaign_id`, `question`, `as_of`, `decision_deadline`, `budget_usd`, `objective`, `success_event`, `outcome_value_usd`, `incentive_cost_usd`, `secondary_metric`, `secondary_operator`, `secondary_limit_pct`.
- **`campaign_briefs/*.md`** (30 files): Brand-slug filenames; join to `campaign_id` via the `**Campaign ID**` line inside each file.
- **`case_scopes.sqlite` (`case_scopes`, 1,239 rows):** PK `scope_id`; joins to `case_id` (45 peer rows have `case_id IS NULL`, `eligible IS NULL`; 726 `eligible=1`; 468 `eligible=0`).
- **`ads.sqlite` (`ads`, 221 rows):** PK `ad_id`; `campaign_id`, `ad_source` (`'campaign'`=207, `'peer'`=14), `media_path` (8 null/empty, 6 newline-separated multi-asset).
- **`delivery_report.sqlite` (`delivery_report`, 2,155 rows):** PK `delivery_id`; joins to `case_scopes.scope_id` and `ads.ad_id` (no `case_id` column).
- **`outcome_reports.sqlite` (`outcome_reports`, 4,571 rows):** PK `report_id`; joins to `delivery_id`; has `reported_on`, `settles_on`, `count`.
- **`secondary_reports.sqlite` (`secondary_reports`, 2,193 rows):** PK `report_id`; joins to `delivery_id`; has `reported_on`, `settles_on`, `numerator`, `denominator`.
- **`ad_limits.sqlite` (`ad_limits`, 792 rows):** PK `limit_id`; joins to `(scope_id, ad_id)`; has `effective_on`, `reported_on`, `max_spend_usd`, `remaining_capacity`.
- **`ab_tests.sqlite` (`ab_tests`, 210 rows):** Composite PK `(comparison_id, arm_id, delivery_id)`; has `reported_on`, `changed_element`, `held_fixed`.
- **`video_segment_metrics.sqlite` (`video_segment_metrics`, 594 rows):** PK `segment_report_id`; joins to `delivery_id`; timestamps in ms.

Zero orphaned references exist across all joins.

## 5. Important Data Semantics & Edge Cases

1. **Snapshot deduplication:** 167 `(delivery_id, event, stage)` groups in `outcome_reports` and 76 `(delivery_id, metric)` groups in `secondary_reports` have up to 3 snapshots. Filter `reported_on <= as_of` first, then take the latest snapshot; never sum snapshots.
2. **Cutoff & settlement:** 54 outcome rows, 71 secondary rows, and 116 ad-limit rows have `reported_on > as_of`. Additionally, 32 outcome rows and 77 secondary rows have `settles_on > as_of`, and 184 ad-limit rows have `effective_on > as_of`.
3. **Null vs. zero:** `outcome_reports.count` has 62 `NULL` (pending) and 40 `0` (confirmed zero) rows.
4. **Multi-asset `media_path`:** Split `ads.media_path` on `\n` and validate containment inside `dataset/` to prevent path traversal.
5. **Sample match:** `sample_output.csv` matches `sample_marketing_requests.csv` 37/37 by `case_id` in exact order.

## 6. Unresolved Business Questions

See [`docs/audit/open_questions.md`](../audit/open_questions.md) for the 5 unresolved policy questions (future `effective_on` limits, unsettled `settles_on > as_of` status/allocation, `net_value` formula, A/B arm pooling rules, and test budget reservation).

## 7. Verified Challenge Constraints

- Entry point: `python3 code/main.py` generating `output.csv` at repository root.
- `output.csv` must have 500 rows matching `marketing_requests.csv` `case_id`s, UTF-8, LF line endings, compact single-line JSON in `_json` columns.
- `code.zip` must contain `evaluation/evaluation.md` (one verdict per scored `case_id`) and `evaluation/usage_report.md`.

## 8. Recommendations for Stage 1

1. Implement `backend/retrieval/` (read-only SQLite + safe media/brief loaders) and `backend/evidence/` (`as_of` cutoff + latest-snapshot selector) first, with unit tests against `sample_marketing_requests.csv`.
2. Resolve the 5 open questions in `open_questions.md` by inspecting `sample_output.csv` for those exact cases.
3. Keep metric computation (`backend/metrics/`) and constraint/budget validation (`backend/decision/`) deterministic, separate from LLM reasoning (`backend/agent/`).

## 9. Tests Executed

`pytest`, `ruff`, and `mypy` results are recorded in `log.txt` and verified passing at Stage 0 completion.
