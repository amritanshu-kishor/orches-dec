# Submission Artifact Matrix

Maps every deliverable required by [`SUBMISSION.md`](../../SUBMISSION.md) and [`README.md`](../../README.md) to its repository source path, current status, and packaging boundary.

**Important:** The repository is **not yet submission-ready** because Stage 1+ agent, evaluator, and full-run outputs have not been implemented yet.

## 1. Top-Level Submission Uploads

| Upload Artifact | Source Path | Current Status | Packaging Notes |
| --- | --- | --- | --- |
| `output.csv` | `./output.csv` (generated at repo root) | **Generated at runtime (Stage 1+)** | Must be produced by running `python3 code/main.py` against `dataset/marketing_requests.csv` (500 rows). Blank template is at `dataset/output.csv`. |
| `code.zip` | Packaged from `code/` contents | **Generated at packaging time (Stage 1+)** | Archive contents of `code/` so `evaluation/evaluation.md` and `evaluation/usage_report.md` sit at the root of `code.zip`. |
| `chat_transcript.zip` | `./log.txt` + `./agent-trace.zip` | **Partially available / generated at packaging time** | `log.txt` exists and is maintained append-only; `agent-trace.zip` is exported at submission time per `agent_trace_instructions.md`. |

## 2. Contents Inside `code.zip` (per `SUBMISSION.md`)

| Required Component | Exact Source Path | Current Status |
| --- | --- | --- |
| Runnable agent entry point | `code/main.py` | **Starter placeholder (0 bytes)** — pending Stage 1+ |
| Solution package & backend | `code/backend/` | **Foundation only (`__init__.py`)** — pending Stage 1+ |
| Evaluator entry point | `code/evaluation/main.py` | **Starter placeholder (0 bytes)** — pending Stage 1+ |
| Per-case evaluator verdicts | `code/evaluation/evaluation.md` | **Starter placeholder (0 bytes)** — populated by Stage 1+ eval run |
| Full-run token & cost report | `code/evaluation/usage_report.md` | **Starter placeholder (0 bytes)** — populated by Stage 1+ full run |
| Prompts | `code/prompts/` | **Pending Stage 1+** (not created yet) |
| Runtime configuration template | `code/config/` / `.env.example` | **Pending Stage 1+** (exclude `.env` with secrets) |
| Dependency manifest | `code/pyproject.toml` | **Available** |
| Solution README | `code/README.md` | **Available (Stage 0)** — update with final run command & reproducibility notes in Stage 1+ |
| Scored agent traces | `code/` (per `SUBMISSION.md`) | **Pending Stage 1+** |

## 3. Development-Only Files (DO NOT Include in `code.zip`)

These files belong in the GitHub development repository (or locally) and **must be excluded** when staging `code.zip`:
- `dataset/` (supplied kickoff inputs — excluded per `SUBMISSION.md`)
- `docs/audit/*` and `docs/implementation_handoffs/*` (Stage 0/hygiene documentation)
- `scripts/*` (`dataset_integrity_check.py`, `dataset_audit.py`)
- `code/tests/*` (development-only pytest suite; optional to exclude when staging `code.zip`)
- `.venv/`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `*.egg-info/`, `.git/`, `.env`, `log.txt`, `output.csv`, `*.zip`
