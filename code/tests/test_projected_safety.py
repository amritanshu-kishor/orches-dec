from collections.abc import Iterator

import pytest

from backend.agent import Agent, Trace, verify
from backend.domain import Plan, State
from backend.store import Store
from evaluation.checks import check


@pytest.fixture(scope="module")
def archive() -> Iterator[Store]:
    store = Store()
    try:
        yield store
    finally:
        store.close()


@pytest.fixture(scope="module")
def plans(archive: Store) -> dict[str, Trace]:
    agent = Agent(archive)
    return {
        case_id: agent.run(archive.cases[case_id], "projected-safety-test")
        for case_id in ("case_293", "case_442", "case_643", "case_54")
    }


def assert_rejected(
    archive: Store, trace: Trace, plan: Plan, verify_error: str, evaluation_error: str
) -> None:
    with pytest.raises(ValueError, match=verify_error):
        verify(trace.evidence, plan)
    # Keep the trace and output consistent so the evaluator must check source evidence.
    changed_trace = trace.model_copy(update={"plan": plan})
    assert evaluation_error in check(archive, trace.evidence.request, changed_trace, plan)


@pytest.mark.parametrize(
    ("case_id", "outcomes", "counts"),
    [("case_293", 20, [(3, 20), (1, 20)]), ("case_442", 17, [(1, 12), (1, 18)])],
)
def test_signed_menu_forecasts_are_valid(
    archive: Store,
    plans: dict[str, Trace],
    case_id: str,
    outcomes: int,
    counts: list[tuple[int, int]],
) -> None:
    trace = plans[case_id]
    verify(trace.evidence, trace.plan)
    assert check(archive, trace.evidence.request, trace, trace.plan) == []
    funded = [m for m in trace.plan.decision_metrics_json if m.decision == "funded"]
    assert sum(m.projected_outcomes or 0 for m in funded) == outcomes
    assert [(m.secondary.numerator, m.secondary.denominator) for m in funded] == counts


@pytest.mark.parametrize("case_id", ["case_293", "case_442", "case_643", "case_54"])
@pytest.mark.parametrize("claims_pass", [False, True])
def test_reject_100_percent_secondary_mutation(
    archive: Store, plans: dict[str, Trace], case_id: str, claims_pass: bool
) -> None:
    trace = plans[case_id]
    changed = []
    for row in trace.plan.decision_metrics_json:
        if row.decision == "funded":
            # Preserve the status, denominator, spend and primary projection.
            secondary = row.secondary.model_copy(
                update={
                    "numerator": row.secondary.denominator,
                    "value": 100,
                    "meets_limit": claims_pass,
                }
            )
            row = row.model_copy(update={"secondary": secondary})
        changed.append(row)
    plan = trace.plan.model_copy(update={"decision_metrics_json": changed})
    fixed_menu = "fixed booking options" in trace.evidence.request.question
    expected = "fixed-menu secondary forecast mismatch" if fixed_menu else "review"
    assert_rejected(
        archive, trace, plan, expected if fixed_menu else "secondary constraint", expected
    )


@pytest.mark.parametrize(("case_id", "market_cap"), [("case_293", False), ("case_442", True)])
def test_unsafe_funded_options_fail_despite_safe_reported_rates(
    archive: Store, plans: dict[str, Trace], case_id: str, market_cap: bool
) -> None:
    trace = plans[case_id]
    by_ad = {a.ad_variant_id: a for a in trace.plan.allocations_json}
    # Seattle alone has 3/20 uninstalls. Pairing it with the $60 Boston standalone
    # brings the rollout to 4/40, but Seattle still breaches the local 12% cap.
    selected = ["ad_13", "ad_12"] if market_cap else ["ad_13"]
    allocations = [by_ad[ad].model_copy(update={"allocation_usd": 60.0}) for ad in selected]
    metrics = []
    for row in trace.plan.decision_metrics_json:
        if row.secondary.status == State.FORECAST:
            if row.ad_variant_id not in selected:
                continue
            metrics.append(
                row.model_copy(
                    update={
                        "quote_usd": 60.0,
                        "secondary": row.secondary.model_copy(
                            update={
                                "value": 0.0,
                                "numerator": 0,
                                "denominator": 20,
                                "meets_limit": True,
                            }
                        ),
                    }
                )
            )
        else:
            metrics.append(row)
    plan = trace.plan.model_copy(
        update={
            "allocations_json": allocations,
            "unallocated_budget_usd": 120 - 60 * len(allocations),
            "decision_metrics_json": metrics,
        }
    )
    constraint = "market" if market_cap else "rollout"
    error = f"fixed-menu {constraint} secondary constraint"
    assert_rejected(archive, trace, plan, error, error)


def test_bundle_leg_cannot_be_mixed_with_a_standalone_booking(
    archive: Store, plans: dict[str, Trace]
) -> None:
    trace = plans["case_442"]
    allocations = [
        a if a.ad_variant_id == "ad_13" else a.model_copy(update={"allocation_usd": 60.0})
        for a in trace.plan.allocations_json
    ]
    plan = trace.plan.model_copy(
        update={"allocations_json": allocations, "unallocated_budget_usd": 18}
    )
    assert_rejected(archive, trace, plan, "allocations do not match", "unsigned fixed-menu booking")


@pytest.mark.parametrize("duplicate", [False, True])
def test_each_funded_menu_booking_requires_one_secondary_projection(
    archive: Store, plans: dict[str, Trace], duplicate: bool
) -> None:
    trace = plans["case_442"]
    rows = trace.plan.decision_metrics_json.copy()
    index = next(i for i, row in enumerate(rows) if row.secondary.status == State.FORECAST)
    if duplicate:
        rows.append(rows[index])
    else:
        rows.pop(index)
    plan = trace.plan.model_copy(update={"decision_metrics_json": rows})
    assert_rejected(
        archive, trace, plan, "fixed-menu forecast coverage", "fixed-menu forecast coverage"
    )
