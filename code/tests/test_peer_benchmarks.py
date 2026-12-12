"""Peer engagement benchmarks require comparable source cohorts and objectives."""

from collections.abc import Iterator
from datetime import timedelta

import pytest

from backend.agent import Agent, Trace
from backend.domain import Goal, Graph, Performance
from backend.provenance import benchmark
from backend.store import Store
from evaluation.checks import check
from evaluation.claim_checks import benchmark_claims


@pytest.fixture(scope="module")
def archive() -> Iterator[Store]:
    store = Store()
    try:
        yield store
    finally:
        store.close()


@pytest.fixture(scope="module")
def cases(archive: Store) -> dict[str, Trace]:
    agent = Agent(archive)
    return {
        key: agent.run(archive.cases[key], "peer-benchmark-test")
        for key in ("case_131", "case_331", "case_601", "case_72", "case_371")
    }


def cohorts(trace: Trace) -> tuple[Performance, Performance]:
    creative = next(
        c for c in trace.plan.creative_recommendations_json if c.element == "peer inspiration"
    )
    client = next(
        m
        for m in trace.plan.decision_metrics_json
        if m.decision == "funded" and m.delivery_ids[0] in creative.evidence
    )
    peer = next(
        m
        for m in trace.plan.decision_metrics_json
        if m.decision == "peer only" and m.delivery_ids[0] in creative.evidence
    )
    return client, peer


def assert_benchmark(
    graph: Graph,
    client: Performance,
    peer: Performance,
    *,
    reason: str | None,
) -> None:
    claim = benchmark(graph, client, peer)
    assert claim in benchmark_claims(graph, client, peer)
    if reason is None:
        assert claim.startswith("Matched 7-day outbound_click per 100 impressions only,")
    else:
        assert claim.startswith("Do not transfer")
        assert reason in claim
        assert "per 100 impressions" not in claim


def test_case_131_blocks_garmin_clicks_for_net_fulfilled_apple_units(
    archive: Store, cases: dict[str, Trace]
) -> None:
    trace = cases["case_131"]
    client, peer = cohorts(trace)
    assert trace.evidence.request.success_event == "net_fulfilled_featured_apple_unit"
    assert_benchmark(trace.evidence, client, peer, reason="fulfilled_garmin_unit")
    creative = trace.plan.creative_recommendations_json.copy()
    index = next(i for i, c in enumerate(creative) if c.element == "peer inspiration")
    assert "Black watch on yellow block" in creative[index].reference
    assert "fulfilled_garmin_unit" in creative[index].proposed_change
    assert check(archive, trace.evidence.request, trace, trace.plan) == []

    # Keep the output and trace consistent while reintroducing the original benchmark.
    idea = creative[index]
    suggestion = idea.proposed_change.split(" Do not transfer", 1)[0]
    creative[index] = idea.model_copy(
        update={
            "proposed_change": suggestion
            + " Matched 7-day outbound_click per 100 impressions only, "
            "2.9523 vs 4.4983. No qualifying-outcome inference."
        }
    )
    changed = trace.plan.model_copy(update={"creative_recommendations_json": creative})
    errors = check(
        archive, trace.evidence.request, trace.model_copy(update={"plan": changed}), changed
    )
    assert "creative support" in errors
    assert "trace/output mismatch" not in errors


@pytest.mark.parametrize("case_id", ["case_331", "case_601"])
def test_confirmed_comparable_peer_has_an_engagement_benchmark(
    archive: Store, cases: dict[str, Trace], case_id: str
) -> None:
    trace = cases[case_id]
    client, peer = cohorts(trace)
    assert_benchmark(trace.evidence, client, peer, reason=None)
    assert check(archive, trace.evidence.request, trace, trace.plan) == []


@pytest.mark.parametrize(
    ("case_id", "reason"),
    [
        ("case_371", "qualified_e_transit_enquiry"),
        ("case_72", "no matched funnel definition and observation window"),
    ],
)
def test_peer_event_or_window_mismatch_blocks_benchmark(
    cases: dict[str, Trace], case_id: str, reason: str
) -> None:
    trace = cases[case_id]
    assert_benchmark(trace.evidence, *cohorts(trace), reason=reason)


@pytest.mark.parametrize("dimension", ["country", "region", "audience", "device", "os", "language"])
def test_matching_outcome_and_window_cannot_override_scope_difference(
    cases: dict[str, Trace], dimension: str
) -> None:
    trace = cases["case_331"]
    client, peer = cohorts(trace)
    graph = trace.evidence
    scope = graph.scopes[peer.scope.scope_id]
    changed = scope.model_copy(update={dimension: "other"})
    graph = graph.model_copy(update={"scopes": graph.scopes | {scope.scope_id: changed}})
    assert_benchmark(
        graph, client, peer, reason="different or unverified audience or delivery scope"
    )


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("shifted funnel window", "no matched funnel definition and observation window"),
        ("outcome pending", "unsettled or unavailable qualifying outcome evidence"),
        ("outcome published after cutoff", "no documented peer qualifying goal"),
        ("missing outcome definition", "no documented peer qualifying goal"),
        ("different documented definition", "different qualifying outcome definitions"),
        ("net-value goal", "unverified comparable peer net-value economics"),
    ],
)
def test_other_comparability_checks_are_independent_of_outcome_name_and_scope(
    cases: dict[str, Trace], change: str, reason: str
) -> None:
    trace = cases["case_331"]
    client, peer = cohorts(trace)
    g = trace.evidence
    client_id = client.delivery_ids[0]
    peer_id = peer.delivery_ids[0]
    event = g.request.success_event
    if change == "net-value goal":
        request = g.request.model_copy(update={"objective": Goal.NET})
        g = g.model_copy(update={"request": request})
    else:
        reports = []
        for report in g.outcomes:
            edits: dict[str, object] = {}
            if report.delivery_id == peer_id and report.stage == "outcome":
                if change == "outcome pending":
                    edits = {"count": None, "settles_on": g.request.as_of + timedelta(days=1)}
                if change == "outcome published after cutoff":
                    edits = {"reported_on": g.request.as_of + timedelta(days=1)}
                if change == "missing outcome definition":
                    edits = {"measurement_definition": None}
            if (
                report.delivery_id == peer_id
                and report.event == "outbound_click"
                and change == "shifted funnel window"
            ):
                edits = {
                    "measurement_definition": (
                        "Paid outbound clicks. Reporting window 2026-11-03 through 2026-11-09."
                    )
                }
            if (
                report.delivery_id == client_id
                and report.event == event
                and change == "different documented definition"
            ):
                edits = {
                    "measurement_definition": (
                        "The first paid app order arrived within two hours of delivery dispatch."
                    )
                }
            reports.append(report.model_copy(update=edits))
        g = g.model_copy(update={"outcomes": reports})
    assert_benchmark(g, client, peer, reason=reason)
