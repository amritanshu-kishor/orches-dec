# Data Dictionary

All schemas below were verified directly via `sqlite_master` and `PRAGMA table_info` on the read-only SQLite databases in `dataset/`, and by inspecting the UTF-8 CSV headers.

## 1. SQLite Databases

### `ads.sqlite` — Table `ads` (221 rows)
| Column | Type | PK | Nullability / Notes |
| --- | --- | --- | --- |
| `ad_id` | `TEXT` | Yes | Unique ad variant identifier (e.g., `ad_01`) |
| `campaign_id` | `TEXT` | No | Maps to `campaign_01`–`campaign_30` |
| `ad_copy` | `TEXT` | No | Ad body/headline copy |
| `cta` | `TEXT` | No | Call-to-action label |
| `media_path` | `TEXT` | No | Relative path(s) under `dataset/`; 8 null/empty (text-only); 6 newline-separated multi-asset |
| `ad_source` | `TEXT` | No | `'campaign'` (207 rows) or `'peer'` (14 rows) |
| `brand` | `TEXT` | No | Client or peer brand name |

### `case_scopes.sqlite` — Table `case_scopes` (1,239 rows)
| Column | Type | PK | Notes |
| --- | --- | --- | --- |
| `scope_id` | `TEXT` | Yes | Placement/audience scope ID |
| `case_id` | `TEXT` | No | Request ID (`NULL` for 45 peer scopes) |
| `country` | `TEXT` | No | Country code/name |
| `region` | `TEXT` | No | Region/city |
| `audience` | `TEXT` | No | Target audience segment |
| `platform` | `TEXT` | No | Ad platform |
| `channel` | `TEXT` | No | Delivery channel |
| `device` | `TEXT` | No | Device category |
| `os` | `TEXT` | No | Operating system |
| `language` | `TEXT` | No | Audience language setting |
| `age_band` | `TEXT` | No | Target age band |
| `eligible` | `INTEGER` | No | `1` = eligible (726), `0` = ineligible (468), `NULL` = peer scope (45) |
| `max_spend_usd` | `REAL` | No | Scope-level spend cap in USD (nullable) |

### `delivery_report.sqlite` — Table `delivery_report` (2,155 rows)
| Column | Type | PK | Notes |
| --- | --- | --- | --- |
| `delivery_id` | `TEXT` | Yes | Unique delivery record ID |
| `scope_id` | `TEXT` | No | Joins to `case_scopes.scope_id` |
| `delivery_date` | `TEXT` | No | ISO-8601 date of delivery |
| `impressions` | `INTEGER` | No | Impression count |
| `clicks` | `INTEGER` | No | Click count |
| `interactions` | `INTEGER` | No | Interaction count |
| `video_starts` | `INTEGER` | No | Video start count |
| `spend_usd` | `REAL` | No | Spend in USD |
| `ad_id` | `TEXT` | No | Joins to `ads.ad_id` |

### `outcome_reports.sqlite` — Table `outcome_reports` (4,571 rows)
| Column | Type | PK | Notes |
| --- | --- | --- | --- |
| `report_id` | `TEXT` | Yes | Unique report snapshot ID |
| `delivery_id` | `TEXT` | No | Joins to `delivery_report.delivery_id` |
| `event` | `TEXT` | No | Funnel or outcome event name |
| `stage` | `TEXT` | No | Funnel stage |
| `count` | `INTEGER` | No | Event count (`NULL` = pending [62 rows], `0` = confirmed zero [40 rows]) |
| `reported_on` | `TEXT` | No | ISO-8601 report publication date |
| `settles_on` | `TEXT` | No | ISO-8601 settlement date |
| `measurement_definition` | `TEXT` | No | Definition of how the event is measured |

### `secondary_reports.sqlite` — Table `secondary_reports` (2,193 rows)
| Column | Type | PK | Notes |
| --- | --- | --- | --- |
| `report_id` | `TEXT` | Yes | Unique secondary report snapshot ID |
| `delivery_id` | `TEXT` | No | Joins to `delivery_report.delivery_id` |
| `metric` | `TEXT` | No | Secondary metric name |
| `numerator` | `INTEGER` | No | Numerator count (`NULL` = pending [77 rows]) |
| `denominator` | `INTEGER` | No | Denominator count (0 zero-denominator rows observed) |
| `window_days` | `INTEGER` | No | Observation window in days |
| `reported_on` | `TEXT` | No | ISO-8601 report publication date |
| `settles_on` | `TEXT` | No | ISO-8601 settlement date |

### `ad_limits.sqlite` — Table `ad_limits` (792 rows)
| Column | Type | PK | Notes |
| --- | --- | --- | --- |
| `limit_id` | `TEXT` | Yes | Unique limit record ID |
| `scope_id` | `TEXT` | No | Joins to `case_scopes.scope_id` (0 nulls) |
| `ad_id` | `TEXT` | No | Joins to `ads.ad_id` (0 nulls) |
| `max_spend_usd` | `REAL` | No | Ad-in-scope spend limit in USD |
| `remaining_capacity` | `INTEGER` | No | Remaining fulfillment/stock capacity |
| `effective_on` | `TEXT` | No | Date the limit takes effect |
| `reported_on` | `TEXT` | No | Date the limit was reported |
| `reason` | `TEXT` | No | Operational reason for the limit |

### `ab_tests.sqlite` — Table `ab_tests` (210 rows)
| Column | Type | PK | Notes |
| --- | --- | --- | --- |
| `comparison_id` | `TEXT` | PK 1 | Comparison identifier |
| `arm_id` | `TEXT` | PK 2 | Arm identifier within comparison |
| `delivery_id` | `TEXT` | PK 3 | Joins to `delivery_report.delivery_id` |
| `assignment_method` | `TEXT` | No | Randomization/assignment method |
| `changed_element` | `TEXT` | No | Creative or delivery element varied |
| `held_fixed` | `TEXT` | No | Dimensions held constant |
| `reported_on` | `TEXT` | No | Comparison report date |

### `video_segment_metrics.sqlite` — Table `video_segment_metrics` (594 rows)
| Column | Type | PK | Notes |
| --- | --- | --- | --- |
| `segment_report_id` | `TEXT` | Yes | Unique segment report ID |
| `delivery_id` | `TEXT` | No | Joins to `delivery_report.delivery_id` |
| `segment_start_ms` | `INTEGER` | No | Segment start timestamp (ms from video start) |
| `segment_end_ms` | `INTEGER` | No | Segment end timestamp (ms from video start) |
| `playbacks_at_start` | `INTEGER` | No | Playbacks reaching segment start |
| `playbacks_at_end` | `INTEGER` | No | Playbacks reaching segment end |
| `cta_clicks` | `INTEGER` | No | CTA clicks within segment |
| `reported_on` | `TEXT` | No | Report date |

## 2. CSV Files

### `marketing_requests.csv` (500 rows) & `sample_marketing_requests.csv` (37 rows)
Exact 13 columns:
`case_id`, `campaign_id`, `question`, `as_of`, `decision_deadline`, `budget_usd`, `objective`, `success_event`, `outcome_value_usd`, `incentive_cost_usd`, `secondary_metric`, `secondary_operator`, `secondary_limit_pct`

Observed distributions in `marketing_requests.csv` (500 rows, 0 duplicate `case_id`s):
- `objective`: `cost_per_outcome` (418), `net_value` (52), `max_confirmed_outcomes` (30)
- `secondary_operator`: `<=` (490), `>=` (10)
- `as_of`: `2026-01-13` to `2026-12-20`
- `budget_usd`: `120.0` to `215.0`
- `outcome_value_usd`: 464 nulls (populated primarily for `net_value` cases)
- `incentive_cost_usd`: 490 nulls
- `campaign_id`: 30 unique campaigns (`campaign_01`–`campaign_30`)

### `output.csv` (0 rows) & `sample_output.csv` (37 rows)
Exact 8 columns:
`case_id`, `allocations_json`, `unallocated_budget_usd`, `decision_metrics_json`, `creative_recommendations_json`, `comparisons_json`, `evidence_refs_json`, `rationale`
