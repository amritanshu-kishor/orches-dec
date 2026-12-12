# Temporal Data Audit

Audited via `scripts/dataset_audit.py` by joining every timestamped table back to its request's `as_of` cutoff date.

## 1. Cutoff & Temporal Violations Observed

| Table | Date Column Checked | Rows `> as_of` | Handling Rule |
| --- | --- | --- | --- |
| `delivery_report` | `delivery_date` | 0 | All deliveries occurred on or before `as_of` |
| `outcome_reports` | `reported_on` | **54** | **Exclude** — not published by `as_of` |
| `outcome_reports` | `settles_on` | **32** | **Pending settlement** — reported by `as_of` but not yet settled |
| `secondary_reports` | `reported_on` | **71** | **Exclude** — not published by `as_of` |
| `secondary_reports` | `settles_on` | **77** | **Pending settlement** — reported by `as_of` but not yet settled |
| `ad_limits` | `reported_on` | **116** | **Exclude** — limit not yet reported by `as_of` |
| `ad_limits` | `effective_on` | **184** | **Future-effective** — check `effective_on <= as_of` vs planned rollout window |
| `ab_tests` | `reported_on` | 0 | All recorded comparisons reported by `as_of` |
| `video_segment_metrics` | `reported_on` | 0 | All segment metrics reported by `as_of` |

## 2. Successive Reporting Snapshots

- **`outcome_reports`**: **167** `(delivery_id, event, stage)` groups contain multiple snapshots (up to **3** snapshots per group).
- **`secondary_reports`**: **76** `(delivery_id, metric)` groups contain multiple snapshots (up to **3** snapshots per group).
- **Rule:** Never sum across snapshots. Filter to `reported_on <= as_of` first, then select the latest snapshot by `reported_on` (and `report_id` tie-breaker if needed).

## 3. Null vs. Zero & Settlement Semantics

- **`outcome_reports.count`**:
  - `NULL`: **62** rows — represents a pending/unreported count (emit JSON `null` and `status: "pending"` or `"unavailable"`).
  - `0`: **40** rows — represents a confirmed zero measurement (emit numeric `0`).
- **`secondary_reports.numerator` / `denominator`**:
  - `numerator IS NULL`: **77** rows — pending/unreported secondary metric.
  - `denominator == 0`: **0** rows observed in the dataset, though Stage 1+ metric code must still guard against zero denominators (`status: "unavailable"`).
- **Settlement (`settles_on`):** Rows with `reported_on <= as_of` and `settles_on > as_of` represent preliminary/unsettled results whose observation window has not closed by `as_of`.
