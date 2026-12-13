# Campaign processing

The existing POST /decisions accepts one catalog key and publishes standalone history. The existing CLI publishes the official output and a single current evaluation. Browser jobs need validation before confirmation, per-row status and independent history, so the application uses /batches and stores its own run-scoped data in evaluation/history/batches. A batch never advances current_run.json. The service uses a single local API process with two background workers, one case at a time per worker. A repeated submission key retrieves its own job. A new confirmation creates a fresh job.

Upload UTF-8 comma-separated CSV with a header, up to 1 MiB and 500 data rows. Map columns to case_id (client identifier), campaign_id, question, as_of, decision_deadline, budget_usd, objective, success_event, secondary_metric, secondary_operator and secondary_limit_pct. Dates use YYYY-MM-DD. Objectives are cost_per_outcome, max_confirmed_outcomes or net_value. Percent limits are 0–100 with <= or >=. Map outcome_value_usd and incentive_cost_usd where applicable. The challenge preset maps matching names. For a new client ID map evidence_case_id to an existing archive case. Otherwise case_id selects the evidence. Each row needs a matching campaign, outcome and safety metric, and usable historical records by the requested cutoff. This is a request import against the available briefs and evidence. A standalone export of advertising totals cannot supply missing delivery records or verified media.

The batch row retains the client ID and source row. The trace uses the evidence case key for original source joins and the mapped business request for calculation. Upload citations identify the input digest and row. All uploads use the custom results schema even when their headings match the challenge. Built-in sample and scored runs use the exact challenge columns, in catalog order.

## Request validation

Headers are unique and trimmed. Map each column at most once. The server initially matches exact names, accepts up to 64 columns and shows the first five records with up to 250 characters per cell. It keeps original physical line numbers including quoted multiline fields. Bad file structure rejects the file. Duplicate client IDs invalidate every occurrence. A rejected record stays in the validation report, outside the list of submitted cases.

Client IDs have up to 96 ASCII letters, digits, underscores or hyphens and cannot begin with a hyphen. An existing case ID cannot point at another case. Supply a nonnegative budget in dollars with up to two decimal places and a maximum of one billion. The cutoff cannot exceed the evidence case cutoff or decision deadline. The campaign, success event, secondary metric and comparison operator must match the evidence case. A modified net-value request needs its outcome value. Supply the incentive cost if the archive request requires one. The archive must contain deliveries and matching outcome and secondary reports by the cutoff. Individual placements with pending or partial evidence are still subject to the agent and evaluator checks.

## Local JSON API

The Vite proxy adds `/api` in the browser. The paths below are FastAPI paths. Each request has an `X-Request-ID`. A specific job also returns `X-Run-ID`. Validation creates no job.

| Method and path | Request | Response |
| --- | --- | --- |
| POST `/batches/validate` | JSON with `source` of `sample`, `scored` or `upload`. Uploads include `filename`, UTF-8 CSV text in `content` and optional `mapping` from domain field to source header. | Preview, headers, fields, required fields, mapping, missing fields, warnings, valid and invalid counts, rejected rows with errors, input and preview SHA-256 hashes |
| POST `/batches` | Same input plus `confirmed: true`, returned `preview_sha256` and fresh 32-character lowercase hex `submission_id` | 202 with the batch and its `run_id`. Resend the same confirmation on a lost response. A changed preview needs a new key. |
| GET `/batches` | Optional `offset` and `limit` (1–100) | Newest first, with `items`, `total`, `limit`, `offset` |
| GET `/batches/{run_id}` | Run ID | Summary, validation report and per-case results including progress, error, verdict, checks, warnings, source references and trace hash |
| GET `/batches/{run_id}/cases/{case_id}` | Client case ID within run | Verified saved Trace including the plan, evidence, inspections and agent steps |
| POST `/batches/{run_id}/export` | `{}` for all cases or `{"case_ids":["client1"]}` for an uploaded subset | CSV in input order with `X-Content-SHA256` and run-specific download name |

The service returns errors as `{error, code, id}`. Unknown resources return 404, mismatches or unfinished exports 409, oversized request envelopes 413, invalid inputs 422, busy workers 429 and internal failures 503. Poll while pending is positive. Pending includes the in-progress case. A partial run has both completed and failed executions. A completed decision may separately receive a FAIL verdict.

## Evaluation and exports

For reservations with an incentive, `contribution_per_unit` is the signed amount **before** the incentive. Subtract `incentive_cost_usd` once to obtain `net_contribution_per_unit`. The projected net is the whole projected order count times that adjusted amount, less `quote_usd`. Historical `net_per_dollar` uses the historical count and spend with the same adjusted amount. Older reports without the two incentive fields already include the deduction in `contribution_per_unit`. Reopen the newest verified run for the same input and mapping to download the explicit breakdown.

Each worker calls the existing agent, saves the trace, verifies its identity and bytes, then runs the existing evaluator against the saved decision, mapped request and source store. The run status binds the evaluation to each trace digest and correlation ID. The report distinguishes passed check groups, specific failures, unresolved review warnings and processing failures. A processing failure has no verdict. The UI verifies the run header and file digest before download.

The custom CSV contains all submitted rows or the selected subset, including processing failures. Unavailable figures and unissued verdicts stay blank. The nested plan retains the archive key. Join on the outer client ID within the run.

```csv
run_id,input_sha256,row,case_id,evidence_case_id,campaign_id,objective,status,error,allocated_usd,unallocated_usd,verdict,evaluation_errors,plan_json
```

Built-in jobs require all rows to complete and use the official serializer. They cannot export a subset.

```csv
case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
```

## Operating limits

Run on trusted localhost with one API process. Local browser history stores unencrypted inputs, previews, reports and traces until removed by the operator. Digests detect corruption and mismatches. They provide no authentication against a local writer. Interrupted jobs retain completed decisions and mark unfinished cases failed at startup. Start a fresh validated batch to rerun. There is no automatic retry, external evidence ingestion or arbitrary natural-language policy engine. The configured agent's existing scope and optional provider settings still apply.
