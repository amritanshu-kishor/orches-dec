# Open Questions & Unresolved Business Rules

Per Stage 0 scope limits, ambiguous business rules are documented here rather than silently decided. They should be resolved against `dataset/sample_output.csv` and `problem_statement.md` during Stage 1 design.

1. **Future-effective `ad_limits` (`reported_on <= as_of` and `effective_on > as_of`):**
   - 184 rows in `ad_limits` have `effective_on > as_of`. Should a limit reported by `as_of` that takes effect *before* `decision_deadline` constrain today's allocation, or only limits with `effective_on <= as_of`?
2. **Partial-window / unsettled reports (`reported_on <= as_of` and `settles_on > as_of`):**
   - When an arm or placement has preliminary counts reported by `as_of` but `settles_on > as_of`, should it be marked `pending` or `partial_window`, and can any budget be allocated to it or must it be left unallocated?
3. **`net_value` objective formula (`outcome_value_usd`, `incentive_cost_usd`):**
   - Verify against the 2 `net_value` cases in `sample_marketing_requests.csv` / `sample_output.csv` whether `net_value` is `(confirmed_outcomes * outcome_value_usd) - spend_usd - (confirmed_outcomes * incentive_cost_usd)` or another variant.
4. **Pooling across deliveries in `ab_tests`:**
   - `dataset/output_json.md` states: *"If an arm spans several deliveries, identify the deliveries and report the combined result when the evidence supports pooling them."* Exact criteria for when pooling is valid vs. invalid (e.g., heterogeneous scopes or pending arms) should be verified against `sample_output.csv`.
5. **Minimum allocation / test budget reservation:**
   - Confirm how `unallocated_budget_usd` interacts with proposed A/B tests when `problem_statement.md` specifies `unallocated_budget_usd` is calculated from rollout allocations alone, while `comparisons_json` checks `fits_budget` against remaining budget.
