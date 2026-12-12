"""Claims can fail even when the generated plan and its trace agree."""

from collections.abc import Iterator

import pytest

from backend.agent import Agent, Trace
from backend.domain import Plan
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
        key: agent.run(archive.cases[key], "claims-test")
        for key in ("case_01", "case_30", "case_32", "case_236")
    }


def problems(archive: Store, original: Trace, changed: Plan) -> list[str]:
    trace = original.model_copy(update={"plan": changed})
    findings = check(archive, original.evidence.request, trace, changed)
    assert "trace/output mismatch" not in findings
    return findings


@pytest.mark.parametrize("case_id", ["case_01", "case_32"])
def test_source_backed_report_passes(archive: Store, plans: dict[str, Trace], case_id: str) -> None:
    trace = plans[case_id]
    assert problems(archive, trace, trace.plan) == []


@pytest.mark.parametrize("mutation", ["unrelated", "appended", "incorrect budget"])
def test_evaluator_rejects_unsupported_rationale(
    archive: Store, plans: dict[str, Trace], mutation: str
) -> None:
    trace = plans["case_01"]
    plan = trace.plan
    factual = plan.rationale
    changed = {
        "unrelated": "Generic unrelated statement.",
        "appended": factual + " Every participant bought a sandwich.",
        "incorrect budget": factual.replace(f"Hold ${plan.unallocated_budget_usd:g}", "Hold $999"),
    }[mutation]
    assert changed != factual
    assert "unsupported rationale" in problems(
        archive, trace, plan.model_copy(update={"rationale": changed})
    )


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        ({"source": "imaginary.sqlite"}, "citation source"),
        ({"detail": "Every participant bought a sandwich."}, "citation detail"),
    ],
)
def test_valid_source_id_does_not_authorize_fake_citation(
    archive: Store, plans: dict[str, Trace], mutation: dict[str, str], expected: str
) -> None:
    trace = plans["case_01"]
    refs = trace.plan.evidence_refs_json.copy()
    index = next(i for i, ref in enumerate(refs) if ref.source == "outcome_reports.sqlite")
    refs[index] = refs[index].model_copy(update=mutation)
    changed = trace.plan.model_copy(update={"evidence_refs_json": refs})
    assert expected in problems(archive, trace, changed)


@pytest.mark.parametrize("case_id", ["case_01", "case_32"])
def test_evaluator_rejects_unsupported_causal_claim(
    archive: Store, plans: dict[str, Trace], case_id: str
) -> None:
    trace = plans[case_id]
    comparisons = trace.plan.comparisons_json.copy()
    index = next(i for i, c in enumerate(comparisons) if c.status == "analyzed")
    original = comparisons[index]
    assert original.finding
    if case_id == "case_01":
        finding = original.finding + " The green button caused a 1000% lift."
    else:
        finding = original.finding.split("Use placement results only.")[0] + (
            "The comparison isolates the tested served media in this audience."
        )
    comparisons[index] = original.model_copy(update={"finding": finding})
    changed = trace.plan.model_copy(update={"comparisons_json": comparisons})
    assert "unsupported causal claim" in problems(archive, trace, changed)


def test_arm_numbers_need_the_underlying_report_citation(
    archive: Store, plans: dict[str, Trace]
) -> None:
    trace = plans["case_01"]
    comparisons = trace.plan.comparisons_json.copy()
    index = next(i for i, c in enumerate(comparisons) if c.status == "analyzed")
    original = comparisons[index]
    source = next(s.report_id for s in trace.evidence.reviews if s.report_id in original.evidence)
    comparisons[index] = original.model_copy(
        update={"evidence": [i for i in original.evidence if i != source]}
    )
    changed = trace.plan.model_copy(update={"comparisons_json": comparisons})
    assert "arm evidence links" in problems(archive, trace, changed)


@pytest.mark.parametrize(
    ("field", "suffix"),
    [
        ("reference", " The video shows a green CTA."),
        ("proposed_change", " The green CTA tripled sales."),
    ],
)
def test_evaluator_rejects_fabricated_creative_detail(
    archive: Store, plans: dict[str, Trace], field: str, suffix: str
) -> None:
    trace = plans["case_01"]
    creative = trace.plan.creative_recommendations_json.copy()
    creative[0] = creative[0].model_copy(update={field: getattr(creative[0], field) + suffix})
    changed = trace.plan.model_copy(update={"creative_recommendations_json": creative})
    assert "creative support" in problems(archive, trace, changed)


def test_unpriced_requested_follow_up_and_creative_cannot_be_dropped(
    archive: Store, plans: dict[str, Trace]
) -> None:
    trace = plans["case_01"]
    assert any(
        x.status == "proposed" and x.estimated_cost_usd is None for x in trace.plan.comparisons_json
    )
    changed = trace.plan.model_copy(
        update={
            "creative_recommendations_json": [],
            "comparisons_json": [x for x in trace.plan.comparisons_json if x.status == "analyzed"],
        }
    )
    assert {"missing requested creative recommendation", "missing requested follow-up test"} <= set(
        problems(archive, trace, changed)
    )


def test_fabricated_trial_claim_rejected_even_if_the_creative_matches_the_proposal(
    archive: Store, plans: dict[str, Trace]
) -> None:
    trace = plans["case_01"]
    comparisons = trace.plan.comparisons_json.copy()
    index = next(i for i, c in enumerate(comparisons) if c.status == "proposed")
    original = comparisons[index]
    edit = "Lead with ‘The green button caused a 1000% lift.’"
    comparisons[index] = original.model_copy(
        update={"arms": [original.arms[0], edit], "varied": [edit]}
    )
    creative = [
        c.model_copy(update={"proposed_change": c.proposed_change.replace(original.arms[1], edit)})
        for c in trace.plan.creative_recommendations_json
    ]
    changed = trace.plan.model_copy(
        update={"comparisons_json": comparisons, "creative_recommendations_json": creative}
    )
    assert "unsupported test premise" in problems(archive, trace, changed)


@pytest.mark.parametrize("case_id", ["case_30", "case_236"])
def test_existing_explicit_requests_with_omitted_tests_are_flagged(
    archive: Store, plans: dict[str, Trace], case_id: str
) -> None:
    trace = plans[case_id]
    assert problems(archive, trace, trace.plan) == []
    omitted = trace.plan.model_copy(
        update={
            "comparisons_json": [c for c in trace.plan.comparisons_json if c.status != "proposed"],
        }
    )
    assert "missing requested follow-up test" in problems(archive, trace, omitted)
