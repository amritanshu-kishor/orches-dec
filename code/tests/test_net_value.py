import re
from collections.abc import Iterator
from decimal import Decimal
from fractions import Fraction

import pytest

from backend.agent import Agent, verify
from backend.store import Store
from evaluation.checks import check


@pytest.fixture(scope="module")
def archive() -> Iterator[Store]:
    db = Store()
    try:
        yield db
    finally:
        db.close()


@pytest.mark.parametrize(
    "case_id",
    [
        "case_59",
        "case_145",
        "case_245",
        "case_282",
        "case_291",
        "case_343",
        "case_346",
        "case_470",
        "case_518",
        "case_626",
    ],
)
def test_signed_reservations_deduct_request_incentive(archive: Store, case_id: str) -> None:
    request = archive.scored[case_id]
    assert request.incentive_cost_usd
    trace = Agent(archive).run(request, "net-value-regression")
    plan = trace.plan
    assert check(archive, request, trace, plan) == []
    changed = []
    candidates = 0
    for m in plan.decision_metrics_json:
        if m.quote_usd is None:
            changed.append(m)
            continue
        candidates += 1
        delivery = trace.evidence.deliveries[m.delivery_ids[0]]
        limit = trace.evidence.limit(delivery)
        assert limit and limit.max_spend_usd == m.quote_usd
        gross = re.search(r"Contribution is \$(\d+\.\d+)", limit.reason)
        assert gross and m.qualifying_outcomes is not None
        count = (Fraction(str(limit.max_spend_usd)) * m.qualifying_outcomes) // Fraction(
            str(m.spend_usd)
        )
        adjusted = Decimal(gross[1]) - Decimal(str(request.incentive_cost_usd))
        assert m.projected_outcomes == count
        assert m.contribution_per_unit == float(gross[1])
        assert m.incentive_cost_usd == request.incentive_cost_usd
        assert m.net_contribution_per_unit == float(adjusted)
        assert m.primary.value == float(count * adjusted - Decimal(str(limit.max_spend_usd)))
        historical = m.qualifying_outcomes * adjusted - Decimal(str(m.spend_usd))
        assert m.net_per_dollar == float(round(historical / Decimal(str(m.spend_usd)), 4))
        changed.append(
            m.model_copy(
                update={
                    "primary": m.primary.model_copy(
                        update={
                            "value": float(count * Decimal(gross[1]) - Decimal(str(m.quote_usd)))
                        }
                    ),
                    "net_contribution_per_unit": float(gross[1]),
                    "net_per_dollar": float(
                        round(
                            (m.qualifying_outcomes * Decimal(gross[1]) - Decimal(str(m.spend_usd)))
                            / Decimal(str(m.spend_usd)),
                            4,
                        )
                    ),
                }
            )
        )
    assert candidates == 2
    tampered = plan.model_copy(update={"decision_metrics_json": changed})
    with pytest.raises(ValueError, match="net value or evidence mismatch"):
        verify(trace.evidence, tampered)
    errors = check(archive, request, trace.model_copy(update={"plan": tampered}), tampered)
    assert "primary value" in errors
    assert "incentive-adjusted contribution or historical net per dollar" in errors


@pytest.mark.parametrize(
    ("incentive", "net", "allocated"),
    [(0, 60, 150), (2.99, 0.2, 150), (3, 0, 0), (3.01, -0.2, 0)],
)
def test_reservation_requires_positive_value(
    archive: Store, incentive: float, net: float, allocated: float
) -> None:
    request = archive.scored["case_245"].model_copy(update={"incentive_cost_usd": incentive})
    origin = "custom:boundary"
    trace = Agent(archive).run(request, "net-value-boundary", request_source=origin)
    plan = trace.plan
    row = next(m for m in plan.decision_metrics_json if m.ad_variant_id == "ad_33" and m.quote_usd)
    assert row.primary.value == net
    assert row.decision == ("funded" if allocated else "no positive objective value")
    assert sum(a.allocation_usd for a in plan.allocations_json) == allocated
    assert plan.unallocated_budget_usd == request.budget_usd - allocated
    assert check(archive, request, trace, plan, request_source=origin) == []


def test_evaluator_uses_catalog_when_trace_and_request_omit_incentive(archive: Store) -> None:
    wrong = archive.scored["case_59"].model_copy(update={"incentive_cost_usd": 0.0})
    trace = Agent(archive).run(wrong, "omitted-incentive")
    errors = check(archive, wrong, trace, trace.plan)
    assert "request incentive mismatch" in errors
    assert "primary value" in errors


@pytest.mark.parametrize(
    "field",
    ["contribution_per_unit", "net_contribution_per_unit", "incentive_cost_usd", "net_per_dollar"],
)
def test_reject_each_inconsistent_net_field(archive: Store, field: str) -> None:
    request = archive.scored["case_59"]
    trace = Agent(archive).run(request, "net-fields")
    row, *others = trace.plan.decision_metrics_json
    changed = row.model_copy(update={field: 0.0})
    plan = trace.plan.model_copy(update={"decision_metrics_json": [changed, *others]})
    with pytest.raises(ValueError, match="net value or evidence mismatch"):
        verify(trace.evidence, plan)
    errors = check(archive, request, trace.model_copy(update={"plan": plan}), plan)
    assert "incentive-adjusted contribution or historical net per dollar" in errors
