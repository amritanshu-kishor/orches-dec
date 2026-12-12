# Campaign Decision Agent (`code/`)

This directory will hold the Campaign Decision Agent (CDA), evaluator, prompts, configuration, and tests.

## Stage 0 Status

Only the Python project configuration (`pyproject.toml`), directory structure, and Stage 0 utility tests are present. No agent, metric engine, API, or frontend logic is implemented yet.

## Starter Files Preserved

- `main.py` — Challenge entry point (`python3 code/main.py` from repo root)
- `evaluation/main.py` — Evaluator entry point
- `evaluation/evaluation.md` — Per-case evaluator verdicts (populated in later stages)
- `evaluation/usage_report.md` — Token and cost report (populated in later stages)

## Setup & Checks

From the repository root (using the project `.venv`):

```powershell
.venv\Scripts\python.exe -m pytest code/tests
.venv\Scripts\python.exe -m ruff check code scripts
.venv\Scripts\python.exe -m mypy code/backend scripts
```
