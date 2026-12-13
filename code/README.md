# Campaign Decision Agent

See [browser campaign processing](BATCHES.md) for CSV mapping, API contracts, evaluation, isolation from official publication and export formats. The [Control Center setup](frontend/README.md) includes browser test instructions.

Work at the repository root with `code/` beside the original `dataset/`. Read [architecture and policy decisions](ARCHITECTURE.md) for the five business rules, evidence graph, allocation strategy, evaluator boundaries and security, and [SECURITY.md](../SECURITY.md) for SSRF, secret redaction, HTTP header, XSS, and prompt-injection guardrails. Runtime policy rules, brief templates, and edit tables live in `code/config/` and `code/backend/settings.py`, decoupled from the independent verifier under `code/evaluation/`.

On Windows, run [start.bat](../start.bat) from the repository root to load optional `.env` settings and launch both the FastAPI backend (`127.0.0.1:8000`) and React Control Center (`127.0.0.1:5173`).

## From the submission archive

Extract code.zip directly into a new code/ directory next to the supplied dataset/ directory. Keep both request CSVs, the blank output.csv template, sample_output.csv, campaign_briefs/, media/ and all eight SQLite databases in dataset/. Never overwrite the template. The archive bundles repository support files under support/. Copy its contents to the parent of code/ for the foundation tests, documentation and optional Windows launcher. Run commands from that parent.

To evaluate the submitted run without model calls, place the separately submitted output.csv at the repository root. Copy that same file into code/evaluation/traces/<run_id>/ using the ID in code/evaluation/current_run.json. After setup run python code/evaluation/main.py. Use a separate checkout for a new paid run because it publishes a new manifest and CSV. Model availability and rates may change. The evaluator checks recorded assignments, matching controls, outcome windows and test affordability. See ARCHITECTURE.md for comparison rules and limitations.

## Setup

Use Python 3.10 or later. The verified Windows environment used Python 3.14.7. In a fresh PowerShell checkout run

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e "./code[dev]"
```

For an existing uv environment without pip use `uv pip install --python .venv\Scripts\python.exe -e "./code[dev]"` and activate it. POSIX activation uses `source .venv/bin/activate`. Runtime installs may omit the dev extra. The foundation tests also use the repository's `scripts/` and `docs/audit/`.

## Reproduce the scored run

```powershell
# Inject CDA_API_KEY securely in the process environment before running.
$env:CDA_PROVIDER = "chat"
$env:CDA_MODEL = "gpt-4o-mini"
$env:CDA_API_BASE_URL = "https://api.openai.com/v1"
$env:CDA_INPUT_USD_PER_MILLION = "0.15"
$env:CDA_OUTPUT_USD_PER_MILLION = "0.60"
python code/main.py
python code/evaluation/main.py
```

The CLI sends each scored request through the FastAPI route in process. A successful batch publishes root `output.csv` and `code/evaluation/current_run.json`. The manifest identifies the run and records the CSV and trace hashes. The run directory `code/evaluation/traces/<run_id>/` contains the matching CSV, `trace.jsonl` and reports. The evaluator also writes the submission copies at `code/evaluation/evaluation.md` and `code/evaluation/usage_report.md`. Check the exit status, run ID and hashes. Identical inputs can produce identical CSV bytes with distinct run IDs and request correlation IDs. Worked outputs are only read by tests.

## Start the API and run one case

```powershell
python -m uvicorn backend.api:app --app-dir code --host 127.0.0.1 --port 8000
```

From a second PowerShell session at the repository root run

```powershell
$base = "http://127.0.0.1:8000"
$case = Import-Csv dataset/marketing_requests.csv | Select-Object -First 1
$body = @{ case_id = $case.case_id } | ConvertTo-Json
$run = Invoke-RestMethod -Method Post -Uri "$base/decisions" -Body $body -ContentType "application/json"
$run.plan | ConvertTo-Json -Depth 20
```

| Method and path | Result |
|---|---|
| GET /health | Process health |
| GET /ready | Readability of all eight databases |
| GET /campaigns, GET /cases | Campaign index and filtered, paginated case requests |
| GET /campaigns/{campaign_id} | Campaign brief and source file |
| GET /cases/{case_id} | Validated scored or sample request |
| GET /cases/{case_id}/evidence | Case-scoped evidence graph and media descriptors |
| GET /cases/{case_id}/ads/{ad_id}/media/{asset_index} | Original case-linked JPEG or MP4 |
| POST /decisions | Accepts a string `case_id`. Returns plan, evidence, inspections, steps, usage, timestamp, run ID and correlation ID |
| GET /runs, GET /runs/{run_id} | Saved runs and their case indexes |
| GET /runs/{run_id}/cases/{case_id} | Original saved decision trace |
| GET /runs/{run_id}/output.csv | Archived batch CSV |
| GET /evaluation | Returns the current scored run ID and report once that run has been evaluated |
| GET /evaluation?run_id=… | Selected batch report, runtime usage and structured verdicts |

Visit `/docs` for the schemas. Error bodies have `error`, `code` and `id` fields. The `id` matches `X-Request-ID`. HTTP 404 indicates an unknown record or an unavailable current report, 422 an invalid request, 429 a busy service and 503 a processing failure. Use `X-Run-ID` to locate a successful standalone trace in `code/evaluation/history/<run_id>.json`. Batch execution is a controlled CLI operation.

The [Backend–Frontend Integration Audit](../docs/audit/backend_frontend_integration.md) maps the API fields to the four proposed screens and documents the same-origin setup.

## Optional provider

The default `CDA_PROVIDER=local` uses real reports and locally verified visual annotations with zero runtime model calls. For optional OpenAI Chat Completions vision review set `CDA_PROVIDER=chat`, `CDA_MODEL` and `CDA_API_KEY` in the process environment. Use a secret manager and a model supporting images and JSON objects. No dotenv file loads automatically. See [.env.example](.env.example).

The opt-in mode sends the question, observed cue list and one image or sampled frame for the first applicable recommendation. A validated response can select a cue index only. It cannot write citations or affect spending. The selected focus may vary. Provider failures stop the decision. Supply both `CDA_INPUT_USD_PER_MILLION` and `CDA_OUTPUT_USD_PER_MILLION` for a simple uncached cost estimate. When prices are absent, the evaluator computes a documented retrospective cost estimate for recorded OpenAI GPT-4o-mini usage at the above uncached rates (distinct from an invoice). Other missing prices or token counts remain unavailable. Usage excludes development tooling. Provider tests use isolated HTTP responses. For historical provider attribution, the submitted run traces identify OpenAI GPT-4o-mini across 287 calls, though the original endpoint hostname was not retained. Use `CDA_PROVIDER=local` for offline reproduction without model calls. Creative focus and run identifiers can differ.

## Verification

```powershell
python code/main.py --sample
python code/evaluation/main.py --sample
python -m pytest code/tests
python -m ruff check code scripts
python -m mypy --config-file code/pyproject.toml code scripts
```

Sample outputs go to `code/evaluation/samples/`. For restricted temp directories use `python -m pytest code/tests -p no:cacheprovider --basetemp .inspection/pytest-new` with a fresh disposable directory. Tests cover worked sample allocations and metrics, source integrity, policy exceptions, path and SQL safety, API failures, provider boundaries, atomic replacement and corrupted plans. Automated verdicts are local checks. Official scoring is separate.
