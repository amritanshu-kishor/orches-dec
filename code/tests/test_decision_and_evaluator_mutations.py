"""Decision intelligence (KEEP/CHANGE/TEST/HOLD) and evaluator mutation tests."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta

import pytest

from backend import media as backend_media
from backend.agent import Agent, Trace
from backend.domain import Allocation, Comparison, Goal, Plan
from backend.store import Store
from evaluation.checks import check


@pytest.fixture(scope="module")
def archive() -> Iterator[Store]:
    store = Store()
    try:
        yield store
    finally:
        store.close()


def run_case(archive: Store, case_id: str) -> Trace:
    request = archive.cases[case_id]
    trace = Agent(archive).run(request, "mutation-audit")
    source = (
        "sample_marketing_requests.csv" if case_id in archive.samples else "marketing_requests.csv"
    )
    assert check(archive, request, trace, trace.plan, request_source=source) == []
    return trace


def check_mutated(archive: Store, trace: Trace, plan: Plan) -> list[str]:
    request = trace.evidence.request
    source = (
        "sample_marketing_requests.csv"
        if request.case_id in archive.samples
        else "marketing_requests.csv"
    )
    mutated = trace.model_copy(update={"plan": plan})
    errors = check(archive, request, mutated, plan, request_source=source)
    assert "trace/output mismatch" not in errors
    return errors


def test_keep_decisions_preserve_winning_ads_without_unrequested_tests(
    archive: Store,
) -> None:
    # case_28 is a sensitivity question on winning placements: KEEP with zero proposed experiments.
    sensitivity_keep = run_case(archive, "case_28")
    assert sensitivity_keep.plan.allocations_json
    assert sensitivity_keep.plan.comparisons_json == []
    assert sensitivity_keep.plan.creative_recommendations_json == []
    funded_metrics = [
        m for m in sensitivity_keep.plan.decision_metrics_json if m.decision == "funded"
    ]
    assert all(m.adverse_event_rate_pct == 9.5238 for m in funded_metrics)

    # case_41 audits historical attribution and repeats the winning ad without a new test.
    attribution_keep = run_case(archive, "case_41")
    assert [
        (a.ad_variant_id, a.allocation_usd) for a in attribution_keep.plan.allocations_json
    ] == [("ad_147", 135.0)]
    assert not any(c.status == "proposed" for c in attribution_keep.plan.comparisons_json)

    # case_638 explicitly prohibits other asset changes beyond the signed 76% crop.
    cropped_keep = run_case(archive, "case_638")
    assert [(a.ad_variant_id, a.allocation_usd) for a in cropped_keep.plan.allocations_json] == [
        ("ad_71", 150.0)
    ]
    assert not any(c.status == "proposed" for c in cropped_keep.plan.comparisons_json)
    assert any(
        "Keep the caption and CTA, subject to the approved crop." in c.proposed_change
        for c in cropped_keep.plan.creative_recommendations_json
    )


def test_change_vs_keep_and_conditional_test_follow_evidence(archive: Store) -> None:
    # case_196 shifts spend to passing challenger ad_170 without a third caption test.
    challenger_change = run_case(archive, "case_196")
    assert [
        (a.ad_variant_id, a.allocation_usd) for a in challenger_change.plan.allocations_json
    ] == [("ad_170", 160.0)]
    assert not any(c.status == "proposed" for c in challenger_change.plan.comparisons_json)

    # case_85 keeps control ad_97 because challenger ad_174 has pending secondary review.
    pending_challenger = run_case(archive, "case_85")
    assert [
        (a.ad_variant_id, a.allocation_usd) for a in pending_challenger.plan.allocations_json
    ] == [("ad_97", 130.0)]
    assert not any(c.status == "proposed" for c in pending_challenger.plan.comparisons_json)

    # Conditional test triggers only when settled outcomes are 0 (case_55), not pending (case_83).
    settled_zero = run_case(archive, "case_55")
    assert any(c.status == "proposed" for c in settled_zero.plan.comparisons_json)
    pending_zero = run_case(archive, "case_83")
    assert not any(c.status == "proposed" for c in pending_zero.plan.comparisons_json)


def test_hold_decision_withholds_budget_when_constraints_block_every_ad(
    archive: Store,
) -> None:
    for case_id in ("case_13", "case_429", "case_470", "case_513", "case_639"):
        trace = run_case(archive, case_id)
        assert trace.plan.allocations_json == []
        assert trace.plan.unallocated_budget_usd == trace.evidence.request.budget_usd


@pytest.mark.parametrize("case_id", ["case_28", "case_41", "case_85", "case_638"])
def test_evaluator_rejects_unjustified_proposed_experiments(archive: Store, case_id: str) -> None:
    trace = run_case(archive, case_id)
    base_metric = next(m for m in trace.plan.decision_metrics_json if m.decision == "funded")
    fake_trial = Comparison(
        status="proposed",
        comparison_id=None,
        arms=[f"Current {base_metric.ad_variant_id}", "Lead with a fabricated test edit."],
        varied=["Lead with a fabricated test edit."],
        held_fixed=[
            base_metric.market + " audience",
            "placement",
            "offer",
            "destination",
            "CTA",
            "dates",
            "equal arm spend",
            "approved visual cues",
        ],
        decision_rule=(
            f"Randomize distinct eligible users. After settlement switch only if "
            f"{trace.evidence.request.objective.value} "
            f"{'falls' if trace.evidence.request.objective == Goal.COST else 'rises'} for "
            f"{trace.evidence.request.success_event} and "
            f"{trace.evidence.request.secondary_metric} "
            f"{trace.evidence.request.secondary_operator} "
            f"{trace.evidence.request.secondary_limit_pct:g}%. Keep control if inconclusive."
        ),
        evidence=base_metric.evidence,
    )
    mutated = trace.plan.model_copy(
        update={"comparisons_json": [*trace.plan.comparisons_json, fake_trial]}
    )
    errors = check_mutated(archive, trace, mutated)
    expected = {
        "case_28": "sensitivity presented as experiment",
        "case_638": "unapproved creative change",
    }.get(case_id, "unjustified proposed experiment")
    assert expected in errors


def test_evaluator_rejects_missing_recommendations_and_unsafe_allocations(
    archive: Store,
) -> None:
    # Missing requested creative & trial deliverables
    test_trace = run_case(archive, "case_71")
    dropped = test_trace.plan.model_copy(
        update={
            "creative_recommendations_json": [],
            "comparisons_json": [
                c for c in test_trace.plan.comparisons_json if c.status != "proposed"
            ],
        }
    )
    assert {
        "missing requested creative recommendation",
        "missing requested follow-up test",
    } <= set(check_mutated(archive, test_trace, dropped))

    # Unsafe over-budget allocation
    over_alloc = test_trace.plan.allocations_json[0].model_copy(
        update={"allocation_usd": test_trace.evidence.request.budget_usd + 10.0}
    )
    unsafe_budget = test_trace.plan.model_copy(update={"allocations_json": [over_alloc]})
    assert "budget" in check_mutated(archive, test_trace, unsafe_budget)

    # Funding an ineligible / blocked placement instead of HOLD
    hold_trace = run_case(archive, "case_429")
    blocked = next(
        m for m in hold_trace.plan.decision_metrics_json if m.decision == "secondary failed"
    )
    bad_alloc = Allocation(
        ad_variant_id=blocked.ad_variant_id,
        scope=blocked.scope,
        allocation_usd=10.0,
    )
    unsafe_hold = hold_trace.plan.model_copy(
        update={
            "allocations_json": [bad_alloc],
            "unallocated_budget_usd": hold_trace.evidence.request.budget_usd - 10.0,
        }
    )
    assert "eligibility, caps or objective order" in check_mutated(archive, hold_trace, unsafe_hold)


def test_evaluator_rejects_fabricated_citations_and_incorrect_claims(
    archive: Store,
) -> None:
    trace = run_case(archive, "case_41")
    bad_ref = trace.plan.evidence_refs_json[0].model_copy(
        update={"source_id": "fabricated_report_999", "detail": "Invented metric claim."}
    )
    mutated_refs = trace.plan.model_copy(
        update={"evidence_refs_json": [bad_ref, *trace.plan.evidence_refs_json[1:]]}
    )
    assert "citations" in check_mutated(archive, trace, mutated_refs)

    # Incorrect causal claim on a comparison where isolation is not supported
    analyzed = next(c for c in trace.plan.comparisons_json if c.status == "analyzed")
    assert analyzed.finding
    forged_finding = analyzed.finding.replace(
        "Use placement results only. "
        "The design or settlement cannot establish a single creative cause.",
        "The comparison isolates the tested body copy in this audience.",
    )
    mutated_comp = trace.plan.model_copy(
        update={"comparisons_json": [analyzed.model_copy(update={"finding": forged_finding})]}
    )
    assert "unsupported causal claim" in check_mutated(archive, trace, mutated_comp)


def test_evaluator_media_policy_is_independent_of_backend_rules(
    archive: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Even if backend.media.RULES is corrupted in-memory, evaluation independently rejects bad runs.
    trace = run_case(archive, "case_570")
    original = backend_media.RULES["caption-only"]
    monkeypatch.setitem(
        backend_media.RULES,
        "caption-only",
        replace(original, cta="Wrong CTA"),
    )
    assert check(archive, trace.evidence.request, trace, trace.plan) == []
    corrupted_agent_trace = Agent(archive).run(trace.evidence.request, "corrupted-rules")
    assert "asset hash or window" in check(
        archive, trace.evidence.request, corrupted_agent_trace, corrupted_agent_trace.plan
    )

    # Mutating a delivery's date post-cutoff cannot pass evaluation either.
    req = trace.evidence.request
    sample_delivery = next(iter(trace.evidence.deliveries.values()))
    bad_delivery = sample_delivery.model_copy(
        update={"delivery_date": req.as_of + timedelta(days=1)}
    )
    bad_graph = trace.evidence.model_copy(
        update={
            "deliveries": trace.evidence.deliveries | {sample_delivery.delivery_id: bad_delivery}
        }
    )
    bad_trace = trace.model_copy(update={"evidence": bad_graph})
    assert "source graph or cutoff" in check(archive, req, bad_trace, trace.plan)
