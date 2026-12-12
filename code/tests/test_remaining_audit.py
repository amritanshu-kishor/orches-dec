"""Regressions using real archived cases and mutations to generated decisions."""

from collections.abc import Iterator

import pytest

from backend.agent import Agent, Trace
from backend.domain import Plan, State
from backend.experiments import completed
from backend.metrics import measure, poolable
from backend.store import Store
from evaluation.checks import check
from evaluation.recommendation_checks import audit_completed


@pytest.fixture(scope="module")
def archive() -> Iterator[Store]:
    db = Store()
    try:
        yield db
    finally:
        db.close()


def run(db: Store, case_id: str) -> Trace:
    request = db.cases[case_id]
    trace = Agent(db).run(request, "remaining-audit")
    assert check(db, request, trace, trace.plan) == []
    return trace


def findings(db: Store, trace: Trace, plan: Plan) -> list[str]:
    errors = check(db, trace.evidence.request, trace.model_copy(update={"plan": plan}), plan)
    assert "trace/output mismatch" not in errors
    return errors


def test_case_08_reports_sensitivity_without_proposing_a_trial(archive: Store) -> None:
    trace = run(archive, "case_08")
    plan = trace.plan
    assert not any(c.status == "proposed" for c in plan.comparisons_json)
    assert "2/16 (12.5%), so release would fail the limit" in plan.rationale
    assert plan.unallocated_budget_usd == 49
    assert plan.allocations_json[0].allocation_usd == 82
    false_rate = plan.model_copy(update={"rationale": plan.rationale.replace("12.5%", "6.25%")})
    assert "unsupported rationale" in findings(archive, trace, false_rate)
    unasked = next(
        c for c in run(archive, "case_30").plan.comparisons_json if c.status == "proposed"
    )
    with_trial = plan.model_copy(update={"comparisons_json": [*plan.comparisons_json, unasked]})
    assert "sensitivity presented as experiment" in findings(archive, trace, with_trial)


def test_case_30_starter_copy_has_a_qualifying_switch_rule(archive: Store) -> None:
    trace = run(archive, "case_30")
    proposed = next(c for c in trace.plan.comparisons_json if c.status == "proposed")
    assert proposed.arms[0] == "Current ad_137"
    assert "Run the assigned starter tests before submitting" in proposed.arms[1]
    assert any(
        "delivery_486" in c.evidence and proposed.arms[1] in c.proposed_change
        for c in trace.plan.creative_recommendations_json
    )
    assert (
        proposed.decision_rule
        and "one submitted review per eligible developer" in proposed.decision_rule
    )
    assert "starter_review_test_failure_rate <= 16%" in proposed.decision_rule


def test_case_236_uses_played_selector_and_waits_for_destination_clearance(archive: Store) -> None:
    trace = run(archive, "case_236")
    plan = trace.plan
    proposed = next(c for c in plan.comparisons_json if c.status == "proposed")
    assert not plan.allocations_json and plan.unallocated_budget_usd == 130
    assert proposed.arms == ["Current ad_13", "Open on Pickup-time selector at 5.500s."]
    assert {"caption", "destination", "offer", "CTA"} <= set(proposed.held_fixed)
    assert set(trace.inspections["delivery_2097"].segments) <= set(proposed.evidence)
    assert proposed.decision_rule and proposed.decision_rule.startswith(
        "Wait for documented destination clearance"
    )
    rule = proposed.decision_rule.split(". ", 1)[1]
    unapproved = proposed.model_copy(update={"decision_rule": rule})
    unsafe = plan.model_copy(update={"comparisons_json": [unapproved]})
    assert "unsupported switch rule" in findings(archive, trace, unsafe)
    invented = "Open on Pickup-time selector at 12.000s."
    invalid_cue = proposed.model_copy(
        update={"arms": [proposed.arms[0], invented], "varied": [invented]}
    )
    changed = plan.model_copy(update={"comparisons_json": [invalid_cue]})
    assert "unsupported test cue" in findings(archive, trace, changed)


@pytest.mark.parametrize("case_id", ["case_638", "case_107"])
def test_pooling_requires_disjoint_batches(archive: Store, case_id: str) -> None:
    trace = run(archive, case_id)
    graph = trace.evidence
    combined = next(m for m in trace.plan.decision_metrics_json if len(m.delivery_ids) > 1)
    deliveries = [graph.deliveries[key] for key in combined.delivery_ids]
    assert not poolable(graph, deliveries[:1])
    assert measure(graph, deliveries[:1]).qualifying_outcomes is not None
    if case_id == "case_107":
        assert poolable(graph, deliveries)
        assert combined.qualifying_outcomes == sum(
            measure(graph, [d]).qualifying_outcomes or 0 for d in deliveries
        )
        return
    assert not poolable(graph, deliveries)
    assert combined.qualifying_outcomes is None
    assert [(a.ad_variant_id, a.allocation_usd) for a in trace.plan.allocations_json] == [
        ("ad_71", 150)
    ]
    forged = combined.model_copy(
        update={
            "qualifying_outcomes": sum(
                measure(graph, [d]).qualifying_outcomes or 0 for d in deliveries
            ),
            "secondary": combined.secondary.model_copy(update={"status": State.FINAL}),
        }
    )
    plan = trace.plan.model_copy(
        update={
            "decision_metrics_json": [
                forged if m == combined else m for m in trace.plan.decision_metrics_json
            ]
        }
    )
    errors = findings(archive, trace, plan)
    assert "unsupported arm pooling" in errors
    assert "qualifying count/status" in errors


@pytest.mark.parametrize("defect", ["assignment_method", "held_fixed"])
def test_causal_claim_needs_assignment_and_controls(archive: Store, defect: str) -> None:
    trace = run(archive, "case_71")
    analyzed = next(c for c in trace.plan.comparisons_json if c.status == "analyzed")
    assert analyzed.finding and "isolates the tested served media" in analyzed.finding
    replacement = (
        "Received a randomized share." if defect == "assignment_method" else "Offer may vary."
    )
    arms = trace.evidence.arms.copy()
    arms[0] = arms[0].model_copy(update={defect: replacement})
    graph = trace.evidence.model_copy(update={"arms": arms})
    changed = completed(graph, trace.inspections, trace.plan.decision_metrics_json)[0]
    assert changed.finding and "cannot establish a single creative cause" in changed.finding
    forged = changed.model_copy(
        update={
            "finding": changed.finding.replace(
                "Use placement results only. The design or settlement "
                "cannot establish a single creative cause.",
                "The comparison isolates the tested served media in this audience.",
            )
        }
    )
    assert audit_completed(graph, trace.inspections, trace.plan.decision_metrics_json, forged) == [
        "unsupported causal claim"
    ]


def test_evaluator_rejects_a_forged_media_clearance(archive: Store) -> None:
    trace = run(archive, "case_236")
    inspections = trace.inspections.copy()
    view = inspections["delivery_2097"]
    assert view.clearance_failures == ("unverified destination",)
    inspections["delivery_2097"] = view.model_copy(
        update={"eligible": True, "clearance_failures": ()}
    )
    proposed = next(c for c in trace.plan.comparisons_json if c.status == "proposed")
    assert proposed.decision_rule
    plan = trace.plan.model_copy(
        update={
            "comparisons_json": [
                proposed.model_copy(
                    update={
                        "decision_rule": proposed.decision_rule.split(". ", 1)[1],
                    }
                )
            ]
        }
    )
    changed = trace.model_copy(update={"inspections": inspections, "plan": plan})
    errors = check(archive, trace.evidence.request, changed, plan)
    assert {"asset hash or window", "unsupported switch rule"} <= set(errors)
    assert "trace/output mismatch" not in errors


@pytest.mark.parametrize("field", ["estimated_cost_usd", "available_per_arm", "daily_per_arm"])
def test_evaluator_checks_signed_trial_terms(archive: Store, field: str) -> None:
    trace = run(archive, "case_50")
    trial = next(c for c in trace.plan.comparisons_json if c.status == "proposed")
    assert trial.slots
    slot = trial.slots[0]
    value = getattr(slot, field) + 1
    updates = {field: value} if field == "estimated_cost_usd" else {}
    changed = trial.model_copy(
        update={"slots": [slot.model_copy(update={field: value})], **updates}
    )
    plan = trace.plan.model_copy(
        update={
            "comparisons_json": [changed if c == trial else c for c in trace.plan.comparisons_json]
        }
    )
    assert "quote" in findings(archive, trace, plan)


def test_evaluator_checks_each_fixed_menu_projection_against_source(archive: Store) -> None:
    trace = run(archive, "case_442")
    forecasts = [
        m for m in trace.plan.decision_metrics_json if m.secondary.status == State.FORECAST
    ]
    assert len(forecasts) == 2
    mutated = {}
    for row, delta in zip(forecasts, (1, -1), strict=True):
        assert row.projected_outcomes is not None
        count = row.projected_outcomes + delta
        mutated[row.ad_variant_id] = row.model_copy(
            update={
                "projected_outcomes": count,
                "primary": row.primary.model_copy(update={"value": float(count)}),
            }
        )
    plan = trace.plan.model_copy(
        update={
            "decision_metrics_json": [
                mutated.get(row.ad_variant_id, row) if row in forecasts else row
                for row in trace.plan.decision_metrics_json
            ]
        }
    )
    assert "fixed-menu primary forecast mismatch" in findings(archive, trace, plan)
