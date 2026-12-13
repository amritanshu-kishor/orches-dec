# Campaign Decision Control Center (`frontend/`)

React + TypeScript + Vite dashboard connected to the Campaign Decision Agent FastAPI service.

## Features

- **Overview** (`/`) — Backend liveness/readiness, campaign/request counts, latest scored batch status, and recent archived runs.
- **Campaign Processing** (`/processing`) accepts a CSV or built-in request set. Validate, correct the mapping, confirm, follow progress and export results. The linked Campaign Explorer (`/campaigns`) retains the briefs, scoped history, creative gallery and segment timeline.
- **Agent & Decisions** (`/workbench`) opens saved decisions or runs a single catalog request. Review the budget, constraints, media, supporting metrics, comparisons, experiment terms and expandable audit trail.
- **Evaluator** (`/runs`) opens batch reports, checks, warnings, failures and evidence. Use the archive link (`/runs?archive=1`) for standalone and official published runs, Markdown reports, usage and verified downloads.
- **Dual Themes** — `Pitch Black & White` (strict monochrome) and `Charcoal & Beige`, persisted via `localStorage`.

## Setup & Development

1. Start the FastAPI backend from the repository root:

```powershell
.venv\Scripts\python.exe -m uvicorn backend.api:app --app-dir code --host 127.0.0.1 --port 8000
```

2. Install dependencies and start the Vite dev server (proxies `/api` to `http://127.0.0.1:8000`):

```powershell
cd code/frontend
npm install
npm run dev
```

3. Build and quality checks:

```powershell
npm run typecheck
npm run lint
npm run format:check
npm run build
```

See [campaign processing contracts and limitations](../BATCHES.md). Use one API worker and bind to loopback. Set `VITE_BACKEND_ORIGIN` before starting Vite if the API port differs.

### Browser verification

With the API, Vite and local Chrome available, run these commands in `code/frontend`. The tests submit real jobs and leave their results in browser history, including an intentional failure. Use an isolated development checkout when history must stay clean. Set `CDA_BROWSER` to an installed Playwright channel to change browsers.

```powershell
$env:CDA_TEST_URL = "http://127.0.0.1:5173"
$env:CDA_FULL_TEST = "1"
npm test
```

Omit `CDA_FULL_TEST` for just the upload, replay, evaluator, failure and sample-batch workflow.
