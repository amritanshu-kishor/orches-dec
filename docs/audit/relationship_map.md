# Relationship Map

Verified via cross-database join checks in `scripts/dataset_audit.py` across all 500 scored requests, 37 sample requests, 30 campaign briefs, and all 8 SQLite databases.

## 1. Entity-Relationship Overview

```text
marketing_requests.csv / sample_marketing_requests.csv
  ├── campaign_id ──▶ dataset/campaign_briefs/*.md (via **Campaign ID** header; 30/30 matched)
  ├── campaign_id ──▶ ads.campaign_id (207 campaign ads + 14 peer ads)
  └── case_id     ──▶ case_scopes.case_id (1,194 client scopes; 45 peer scopes have case_id = NULL)
                        │
                        ├── scope_id ◀── delivery_report.scope_id (2,155 deliveries)
                        │                  ├── ad_id ──▶ ads.ad_id
                        │                  ├── delivery_id ◀── outcome_reports.delivery_id (4,571)
                        │                  ├── delivery_id ◀── secondary_reports.delivery_id (2,193)
                        │                  ├── delivery_id ◀── ab_tests.delivery_id (210)
                        │                  └── delivery_id ◀── video_segment_metrics.delivery_id (594)
                        │
                        └── (scope_id, ad_id) ◀── ad_limits.(scope_id, ad_id) (792)
```

## 2. Join Key Verification & Orphan Audit

| Join | Left Count | Right Count | Orphans Found | Notes |
| --- | --- | --- | --- | --- |
| `requests.campaign_id` → `campaign_briefs` | 30 | 30 | **0** | Brief filenames are brand slugs; `**Campaign ID**` inside `.md` is the join key |
| `case_scopes.case_id` → `requests.case_id` | 1,239 | 537 | **0** | 45 `case_scopes` rows have `case_id IS NULL` (peer/competitor scopes) |
| `requests.case_id` → `case_scopes.case_id` | 537 | 1,194 | **0** | Every scored and sample request has at least one scope |
| `delivery_report.ad_id` → `ads.ad_id` | 2,155 | 221 | **0** | Clean 100% referential integrity |
| `delivery_report.scope_id` → `case_scopes.scope_id` | 2,155 | 1,239 | **0** | `delivery_report` has no `case_id` column; must join via `case_scopes` |
| `outcome_reports.delivery_id` → `delivery_report.delivery_id` | 4,571 | 2,155 | **0** | Clean 100% referential integrity |
| `secondary_reports.delivery_id` → `delivery_report.delivery_id` | 2,193 | 2,155 | **0** | Clean 100% referential integrity |
| `ad_limits.ad_id` → `ads.ad_id` | 792 | 221 | **0** | 0 null `ad_id`s |
| `ad_limits.scope_id` → `case_scopes.scope_id` | 792 | 1,239 | **0** | 0 null `scope_id`s |
| `ab_tests.delivery_id` → `delivery_report.delivery_id` | 210 | 2,155 | **0** | Composite PK `(comparison_id, arm_id, delivery_id)` |
| `video_segment_metrics.delivery_id` → `delivery_report.delivery_id` | 594 | 2,155 | **0** | All segment metrics link to valid deliveries |

## 3. Important Join Semantics

- **No direct `case_id` on `delivery_report`, `outcome_reports`, `secondary_reports`, `ab_tests`, or `video_segment_metrics`:** All case-scoped filtering must traverse `case_scopes.case_id` → `case_scopes.scope_id` → `delivery_report.scope_id` → `delivery_report.delivery_id`.
- **Peer deliveries:** Because peer `case_scopes` have `case_id IS NULL`, peer benchmarks are linked to a campaign via `ads.campaign_id` and `ads.ad_source = 'peer'`, then `delivery_report.ad_id`.
- **One delivery, multiple snapshots:** `outcome_reports` and `secondary_reports` have 1-to-many snapshot rows per delivery. Always deduplicate by `(delivery_id, event, stage)` or `(delivery_id, metric)` after applying the `as_of` cutoff.
