# Challenge Dataset

This directory contains the unmodified original dataset from `https://github.com/interviewstreet/hackerrank-orchestrate-december26.git`.

## Layout Decision

The original files are retained directly under `dataset/` (rather than moved into `dataset/original/`) because `problem_statement.md`, `README.md`, and `AGENTS.md` specify `dataset/` as the canonical input path for the challenge. Keeping this layout preserves compatibility with challenge tooling and submission expectations.

## Contents

- `marketing_requests.csv` — 500 scored marketing requests
- `sample_marketing_requests.csv` — 37 sample marketing requests
- `sample_output.csv` — 37 worked sample plans
- `output.csv` — blank submission header template
- `output_json.md` — JSON column schema guide
- `campaign_briefs/` — 30 client campaign briefs (`.md`)
- `media/` — image and video creative assets
- `ab_tests.sqlite`, `ad_limits.sqlite`, `ads.sqlite`, `case_scopes.sqlite`, `delivery_report.sqlite`, `outcome_reports.sqlite`, `secondary_reports.sqlite`, `video_segment_metrics.sqlite` — eight read-only SQLite data stores

Do not modify, rename, or write application code inside `dataset/`.
