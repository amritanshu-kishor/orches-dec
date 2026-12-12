# Repository Hygiene Audit

**Repository:** `https://github.com/amritanshu-kishor/orches-dec.git` (`origin`, branch `main`)  
**Upstream Reference:** `https://github.com/interviewstreet/hackerrank-orchestrate-december26.git` (`upstream`, commit `44cc3a7`)  
**Audit Date:** 2026-12-12

## 1. Remote & Integrity Verification

- `origin` points to the personal repository `https://github.com/amritanshu-kishor/orches-dec.git`.
- `upstream` points to `https://github.com/interviewstreet/hackerrank-orchestrate-december26.git`.
- `git diff --raw upstream/main HEAD` across all original challenge files (`README.md`, `problem_statement.md`, `SUBMISSION.md`, `AGENTS.md`, `agent_trace_instructions.md`, `code/main.py`, `code/evaluation/*`, and all 132 files in `dataset/`) is **empty**: 100% of original challenge files are byte-for-byte identical to `upstream/main`.

## 2. Complete File Classification (A–G)

### Category A — Required Challenge Files (Tracked, Preserved Unchanged)
- Root docs: `README.md`, `problem_statement.md`, `SUBMISSION.md`, `AGENTS.md`, `agent_trace_instructions.md`
- Dataset (`dataset/`):
  - `marketing_requests.csv` (500 rows), `sample_marketing_requests.csv` (37 rows), `sample_output.csv` (37 rows), `output.csv` (header template), `output_json.md`
  - 8 SQLite databases (`ab_tests.sqlite`, `ad_limits.sqlite`, `ads.sqlite`, `case_scopes.sqlite`, `delivery_report.sqlite`, `outcome_reports.sqlite`, `secondary_reports.sqlite`, `video_segment_metrics.sqlite`)
  - 30 briefs (`dataset/campaign_briefs/*.md`)
  - 88 media files (`dataset/media/**/*.jpg`, `*.mp4`)

### Category B — Solution Foundation & Configuration (Tracked)
- `.gitignore` — excludes `.venv/`, caches, `*.egg-info/`, `.env*`, IDE/OS temp files, `log.txt`, and generated submission artifacts.
- `code/pyproject.toml` — Python 3.10+ project metadata, dependencies, `pytest`, `ruff`, and `mypy` config.
- `code/README.md` — solution setup and check instructions.
- `code/backend/__init__.py` — minimal package marker for Stage 1+ implementation.
- `code/main.py` — original starter entry point (0 bytes, preserved).

### Category C — Required Submission & Evaluation Files
- `code/evaluation/main.py` — original evaluator entry point (0 bytes, preserved, tracked).
- `code/evaluation/evaluation.md` — per-case verdict target (0 bytes, preserved, tracked).
- `code/evaluation/usage_report.md` — token/cost report target (0 bytes, preserved, tracked).
- `log.txt` — append-only development transcript required by `AGENTS.md`; kept locally on disk and excluded from Git tracking via `.gitignore` per `AGENTS.md` (*"Keep the log, staged traces, and generated submission files out of version control."*).

### Category D — Useful Development Documentation (Tracked)
- `dataset/README.md` — documents `dataset/` layout decision.
- `docs/audit/stage_0_dataset_audit.md` — executive Stage 0 audit.
- `docs/audit/data_dictionary.md` — exact SQLite and CSV schemas.
- `docs/audit/relationship_map.md` — verified join graph and orphan checks.
- `docs/audit/temporal_data_audit.md` — `as_of` cutoff, snapshot, and settlement findings.
- `docs/audit/media_inventory.md` — media formats, multi-asset paths, and video segment alignment.
- `docs/audit/open_questions.md` — 5 unresolved business rules for Stage 1.
- `docs/audit/repository_hygiene_audit.md` — this report.
- `docs/audit/submission_artifact_matrix.md` — mapping from dev repo to `SUBMISSION.md` deliverables.
- `docs/implementation_handoffs/stage_0_handoff.md` — Stage 1 handoff for Codex.

### Category E — Development-Only Audit Tooling (Tracked, Excluded from Final `code.zip`)
- `scripts/dataset_integrity_check.py` — read-only integrity & SHA-256 verification script.
- `scripts/dataset_audit.py` — read-only schema, relationship, and temporal audit script.
- `docs/audit/integrity_manifest.json` — SHA-256 baseline used by `code/tests/test_stage0_foundation.py`.
- `code/tests/test_stage0_foundation.py` — Stage 0 pytest validation suite.

### Category F — Temporary / Generated Files (Ignored by `.gitignore`, Not Tracked)
- `.venv/` (~160 MB total with caches), `.mypy_cache/`, `.ruff_cache/`, `code/.pytest_cache/`, `code/.ruff_cache/`, `code/backend/__pycache__/`, `code/tests/__pycache__/`, `scripts/__pycache__/`, `code/campaign_decision_agent.egg-info/`.

### Category G — Unnecessary or Prohibited Files
- **Currently tracked:** **0**.
- **Previously removed before Stage 0 commit (`e2f1301`):**
  - 18 empty-directory placeholder `README.md` files (`code/backend/{api,application,agent,domain,evidence,retrieval,analysis,metrics,decision,tools,output,security}/README.md`, `code/config/README.md`, `code/frontend/README.md`, `code/prompts/README.md`, `docs/architecture/README.md`, `docs/decisions/README.md`, `submission/README.md`) — removed because empty architecture directories should not be populated just to look complete; not required by challenge or solution; zero impact on final ZIP.
  - `docs/audit/audit_summary.json` — removed because it was a large generated dump whose findings are summarized in the audit Markdown reports and regenerated on demand in `tmp_path` by tests; not required by challenge or solution; zero impact on final ZIP.

## 3. Security & Size Summary

- **Secrets:** None committed; `.env` and `.env.*` (except `.env.example`) are ignored.
- **SQLite access:** All audit scripts use `sqlite3.connect("file:...?mode=ro", uri=True)`.
- **Media path safety:** `resolve_safe_media_path` enforces containment inside `dataset/`.
- **Measured workspace size:** ~185.4 MB total (`194,404,998` bytes excluding `.git`), of which ~160.1 MB (`167,910,404` bytes) is ignored `.venv/` and caches. Tracked working-tree content is ~25.3 MB (dominated by original `dataset/` media and SQLite files).
