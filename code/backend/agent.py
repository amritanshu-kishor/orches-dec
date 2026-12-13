"""Bounded tool orchestration and transaction trace."""

import re
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from uuid import uuid4

from .decision import allocate, cents, options, room, shared
from .domain import Check, Goal, Graph, Plan, Record, Request, State
from .experiments import completed, proposal
from .media import Inspection, inspect
from .metrics import groups, measure
from .provenance import explain, recommendations, references
from .provider import Reviewer, Usage, review_input
from .settings import get_settings
from .store import Store, media


class Stage(str, Enum):
    PLAN = "plan"
    FETCH = "case and parallel report retrieval"
    FOLLOWUP = "check reference and missing evidence"
    INSPECT = "verify creative assets and played windows"
    SOLVE = "calculate, constrain and optimize"
    TEST = "review assigned arms and trial feasibility"
    VERIFY = "check provenance and reconcile"


class Step(Record):
    stage: Stage
    detail: str


class Trace(Record):
    run_id: str
    correlation_id: str
    timestamp: datetime
    steps: list[Step]
    evidence: Graph
    inspections: dict[str, Inspection]
    usage: list[Usage]
    plan: Plan


def verify_fixed_menu(g: Graph, p: Plan) -> None:
    """Match actual bookings to the signed terms before trusting any projected row."""
    r = g.request
    funded = {}
    by_offer = {}
    for allocation in p.allocations_json:
        scope = g.scopes[allocation.scope.scope_id]
        ad_id = allocation.ad_variant_id
        offer = (scope.region or scope.country, ad_id)
        if (
            offer in funded
            or scope.case_id != r.case_id
            or not scope.eligible
            or not any(
                d.scope_id == scope.scope_id and d.ad_id == ad_id for d in g.deliveries.values()
            )
        ):
            raise ValueError("unsupported fixed-menu placement")
        funded[offer] = Decimal(str(allocation.allocation_usd))
        by_offer[offer] = (scope.scope_id, ad_id)
    projected = [
        m
        for m in p.decision_metrics_json
        if m.decision == "funded" or m.secondary.status == State.FORECAST
    ]
    rows = {(m.scope.scope_id, m.ad_variant_id): m for m in projected}
    if len(projected) != len(rows) or rows.keys() != set(by_offer.values()):
        raise ValueError("fixed-menu forecast coverage")
    if not funded:
        return
    if r.secondary_metric != "seven_day_uninstall_rate" or r.secondary_operator != "<=":
        raise ValueError("unsupported fixed-menu secondary constraint")

    matches = [
        package
        for package in options(r)
        if len(package) == len(funded)
        and {(market, ad): price for market, ad, price, *_ in package} == funded
    ]
    if len(matches) != 1:
        raise ValueError("allocations do not match a signed fixed-menu booking")
    package = matches[0]
    market_cap = re.search(r"(\d+)% uninstall cap in every", r.question)
    market_limit = int(market_cap[1]) if market_cap else None
    counts: dict[str, tuple[int, int]] = {}
    for market, _, _, _, uninstalls, installs in package:
        if installs <= 0 or not 0 <= uninstalls <= installs:
            raise ValueError("invalid signed fixed-menu counts")
        bad, total = counts.get(market, (0, 0))
        counts[market] = (bad + uninstalls, total + installs)
    uninstalls = sum(bad for bad, _ in counts.values())
    installs = sum(total for _, total in counts.values())
    if uninstalls * 100 > Decimal(str(r.secondary_limit_pct)) * installs:
        raise ValueError("fixed-menu rollout secondary constraint")
    if market_limit is not None and any(
        bad * 100 > market_limit * total for bad, total in counts.values()
    ):
        raise ValueError("fixed-menu market secondary constraint")

    for market, ad, _, _, uninstalls, installs in package:
        row = rows[by_offer[market, ad]]
        expected = Check(
            name=r.secondary_metric,
            value=round(100 * uninstalls / installs, 4),
            unit="percent",
            status=State.FORECAST,
            operator=r.secondary_operator,
            limit=r.secondary_limit_pct if market_limit is None else float(market_limit),
            meets_limit=None if market_limit is None else True,
            numerator=uninstalls,
            denominator=installs,
            window_days=None,
        )
        if row.decision != "funded" or row.secondary != expected:
            raise ValueError("fixed-menu secondary forecast mismatch")


def verify(g: Graph, p: Plan) -> None:
    refs = {x.source_id for x in p.evidence_refs_json}
    if any(
        not set(ids) <= refs
        for ids in (
            [m.evidence for m in p.decision_metrics_json]
            + [c.evidence for c in p.comparisons_json]
            + [a.evidence for a in p.creative_recommendations_json]
        )
    ):
        raise ValueError("unknown source")
    total = sum(cents(x.allocation_usd) for x in p.allocations_json)
    if cents(g.request.budget_usd) != total + cents(p.unallocated_budget_usd):
        raise ValueError("budget")
    pair, cap = shared(g.request)
    if sum(cents(x.allocation_usd) for x in p.allocations_json if x.ad_variant_id in pair) > cap:
        raise ValueError("shared cap")
    for scope in g.scopes.values():
        spend = sum(
            cents(a.allocation_usd)
            for a in p.allocations_json
            if a.scope.scope_id == scope.scope_id
        )
        if spend and (
            not scope.eligible
            or (scope.max_spend_usd is not None and spend > cents(scope.max_spend_usd))
        ):
            raise ValueError("scope budget")
    fixed_menu = "fixed booking options" in g.request.question
    if fixed_menu:
        verify_fixed_menu(g, p)
    if g.request.objective == Goal.NET and not fixed_menu:
        expected = {(ds[0].scope_id, ds[0].ad_id): measure(g, ds) for ds in groups(g)}
        for m in p.decision_metrics_json:
            row = expected.pop((m.scope.scope_id, m.ad_variant_id), None)
            if row is None or (
                m.primary,
                m.contribution_per_unit,
                m.incentive_cost_usd,
                m.net_contribution_per_unit,
                m.spend_usd,
                m.qualifying_outcomes,
                m.net_per_dollar,
                m.quote_usd,
                m.projected_outcomes,
            ) != (
                row.primary,
                row.contribution_per_unit,
                row.incentive_cost_usd,
                row.net_contribution_per_unit,
                row.spend_usd,
                row.qualifying_outcomes,
                row.net_per_dollar,
                row.quote_usd,
                row.projected_outcomes,
            ):
                raise ValueError("net value or evidence mismatch")
            if m.decision == "funded" and (row.primary.value is None or row.primary.value <= 0):
                raise ValueError("nonpositive net value")
        if expected:
            raise ValueError("missing net-value candidate")
    for a in p.allocations_json:
        m = next(
            x
            for x in p.decision_metrics_json
            if x.ad_variant_id == a.ad_variant_id and x.scope == a.scope and x.decision == "funded"
        )
        if g.ads[m.ad_variant_id].ad_source != "campaign" or cents(a.allocation_usd) > room(g, m):
            raise ValueError("unsupported allocation")
        if not fixed_menu:
            deliveries = [
                d
                for d in g.deliveries.values()
                if d.scope_id == a.scope.scope_id and d.ad_id == a.ad_variant_id
            ]
            if not deliveries:
                raise ValueError("unsupported allocation")
            evidence = measure(g, deliveries).secondary
            if evidence.meets_limit is not True or m.secondary != evidence:
                raise ValueError("secondary constraint or evidence mismatch")


class Agent:
    def __init__(self, db: Store, reviewer: Reviewer | None = None):
        self.db = db
        self.reviewer = reviewer

    def run(
        self,
        r: Request,
        correlation_id: str,
        *,
        run_id: str | None = None,
        request_source: str | None = None,
    ) -> Trace:
        execution_id = run_id or uuid4().hex
        steps = []
        peer = bool(re.search("reference extract|peer|benchmark|borrow", r.question, re.I))
        steps.append(
            Step(
                stage=Stage.PLAN,
                detail=(
                    f"{r.objective.value} on {r.success_event}, review {r.secondary_metric},"
                    f" peer check {peer}"
                ),
            )
        )
        for attempt in range(2):
            try:
                g = self.db.retrieve(r, False)
                break
            except sqlite3.OperationalError:
                if attempt:
                    raise
                steps.append(Step(stage=Stage.FETCH, detail="retry transient archive read"))
        steps.append(
            Step(
                stage=Stage.FETCH,
                detail=f"latest qualifying snapshots published and limits effective by {r.as_of}",
            )
        )
        named = set(re.findall(r"delivery_\d+", r.question))
        if peer and (not named or named - set(g.deliveries) or "peer" in r.question.lower()):
            g = self.db.retrieve(r, True)
            steps.append(
                Step(
                    stage=Stage.FOLLOWUP,
                    detail="looked up peer deliveries by campaign and explicit reference",
                )
            )
        if named - set(g.deliveries):
            raise ValueError("missing requested reference")
        ids = set(g.deliveries)
        missing = ids - {x.delivery_id for x in g.outcomes if x.event == r.success_event}
        steps.append(
            Step(
                stage=Stage.FOLLOWUP,
                detail=(
                    f"No qualifying snapshot for {sorted(missing)}. Exclude unresolved placements."
                ),
            )
        )
        views = {i: inspect(self.db.root, g, d) for i, d in g.deliveries.items()}
        steps.append(Step(stage=Stage.INSPECT, detail=f"inspected {len(views)} delivery packages"))
        ms, allocations, left = allocate(g, views)
        steps.append(
            Step(
                stage=Stage.SOLVE,
                detail=(
                    "Eligible client, settled yield, quality, creative, minimum, scope, "
                    f"shared and ad caps checked. {len(allocations)} accepted."
                ),
            )
        )
        comparisons = completed(g, views, ms)
        test = proposal(g, ms, views, left)
        if test:
            comparisons.append(test)
        creative = recommendations(g, ms, views, test)
        usage: list[Usage] = []
        if self.reviewer:
            max_calls = get_settings().max_vision_calls_per_case
            for idx, c in enumerate(creative):
                if len(usage) >= max_calls:
                    break
                if not c.ad_variant_id:
                    continue
                i = next(
                    (k for k in c.evidence if k in views and views[k].assets and views[k].visible),
                    None,
                )
                if not i:
                    continue
                if not any(desc in views[i].visible for desc in views[i].assets[0].cues.values()):
                    continue
                ad = g.ads[g.deliveries[i].ad_id]
                prompt = review_input(media(self.db.root, ad)[0], views[i], r.question)
                u = self.reviewer.review(prompt)
                usage.append(u)
                creative[idx] = c.model_copy(
                    update={"reference": c.reference + " Focus — " + prompt.observations[u.cue]}
                )
        steps.append(
            Step(
                stage=Stage.TEST,
                detail=(
                    f"{len(g.arms)} assignments, proposal {bool(test)}, optional review "
                    f"calls {len(usage)}"
                ),
            )
        )
        p = Plan(
            case_id=r.case_id,
            allocations_json=allocations,
            decision_metrics_json=ms,
            unallocated_budget_usd=left,
            comparisons_json=comparisons,
            creative_recommendations_json=creative,
            evidence_refs_json=references(g, views, r.case_id in self.db.samples, request_source),
            rationale=explain(g, ms, allocations, left),
        )
        verify(g, p)
        steps.append(
            Step(
                stage=Stage.VERIFY,
                detail=f"Rollout {r.budget_usd - left:.2f} + held {left:.2f} = {r.budget_usd:.2f}",
            )
        )
        return Trace(
            run_id=execution_id,
            correlation_id=correlation_id,
            timestamp=datetime.now(timezone.utc),
            steps=steps,
            evidence=g,
            inspections=views,
            usage=usage,
            plan=p,
        )
