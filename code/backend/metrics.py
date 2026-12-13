"""Measurement at the placement grain. Never add different snapshot vintages."""

import math
import re
from collections import defaultdict
from decimal import Decimal
from fractions import Fraction

from .domain import (
    Check,
    Delivery,
    Goal,
    Graph,
    Limit,
    Location,
    Metric,
    Performance,
    Request,
    State,
)
from .temporal import status


def ratio(n: float | None, d: float | None, m: int = 1) -> float | None:
    return round(m * n / d, 4) if n is not None and d else None


def unit_value(r: Request, ad: str, limit: Limit | None) -> float | None:
    """Resolve the source contribution before any request-level incentive."""
    value = r.outcome_value_usd
    terms = re.search(
        r"contribution terms published and effective on ([\d-]+) are ([^.]+)", r.question
    )
    if terms and terms[1] <= r.as_of.isoformat():
        values = {
            a: float(v)
            for v, a in re.findall(r"\$([\d.]+)(?: per qualifying unit)? for (ad_\d+)", terms[2])
        }
        value = values.get(ad)
    signed = re.search(r"Contribution is \$([\d.]+) per qualifying", limit.reason if limit else "")
    if signed:
        value = float(signed[1])
    return value


def blend(states: list[State]) -> State:
    for s in (State.NONE, State.WAIT, State.SHORT):
        if s in states:
            return s
    return State.FINAL


def groups(g: Graph) -> list[list[Delivery]]:
    buckets: dict[tuple[str, str], list[Delivery]] = defaultdict(list)
    for d in g.deliveries.values():
        buckets[d.ad_id, d.scope_id].append(d)
    return list(buckets.values())


def poolable(g: Graph, ds: list[Delivery]) -> bool:
    if len(ds) < 2:
        return False
    ids = {d.delivery_id for d in ds}
    arms = [a for a in g.arms if a.delivery_id in ids]
    if (
        len(ids) != len(ds)
        or len({(d.scope_id, d.ad_id) for d in ds}) != 1
        or len(arms) != len(ds)
        or {a.delivery_id for a in arms} != ids
    ):
        return False
    if len({(a.comparison_id, a.arm_id) for a in arms}) != 1:
        return False
    if not all(disjoint_batches(a.assignment_method) for a in arms):
        return False
    reviews = [
        s for s in g.reviews if s.delivery_id in ids and s.metric == g.request.secondary_metric
    ]
    outcomes = [
        x
        for x in g.outcomes
        if x.delivery_id in ids and x.event == g.request.success_event and x.stage == "outcome"
    ]
    return (
        len(outcomes) == len(reviews) == len(ds)
        and len({s.window_days for s in reviews}) == 1
        and all(
            status(s, g.request.as_of, 7 if s.metric.startswith("seven_day_") else None)
            == State.FINAL
            for s in reviews
        )
        and all(status(x, g.request.as_of) == State.FINAL for x in outcomes)
    )


def disjoint_batches(assignment: str) -> bool:
    note = assignment.casefold()
    return (
        "with disjoint subjects" in note
        and "one eligible assignment per subject across both arms" in note
    ) or "assignment roster passed deduplication and no replacements joined it" in note


def measure(g: Graph, ds: list[Delivery]) -> Performance:
    r = g.request
    d = ds[0]
    scope = g.scopes[d.scope_id]
    ids = [x.delivery_id for x in ds]
    cap = g.limit(d)
    outs = [x for x in g.outcomes if x.delivery_id in ids]
    reviews = [s for s in g.reviews if s.delivery_id in ids]
    success = {
        x.delivery_id: x for x in outs if x.stage == "outcome" and x.event == r.success_event
    }
    checks = {s.delivery_id: s for s in reviews if s.metric == r.secondary_metric}
    os = blend([status(success.get(i), r.as_of) for i in ids])
    ss = blend(
        [
            status(
                checks.get(i), r.as_of, 7 if r.secondary_metric.startswith("seven_day_") else None
            )
            for i in ids
        ]
    )
    combine = len(ds) == 1 or poolable(g, ds)
    if not combine:
        if os == State.FINAL:
            os = State.NONE
        if ss == State.FINAL:
            ss = State.NONE
    n = sum(x.count for x in success.values() if x.count is not None) if os == State.FINAL else None
    num = (
        sum(s.numerator for s in checks.values() if s.numerator is not None)
        if combine and ss in (State.FINAL, State.SHORT)
        else None
    )
    den = (
        sum(s.denominator for s in checks.values() if s.denominator is not None)
        if combine
        and len(checks) == len(ds)
        and all(s.denominator is not None for s in checks.values())
        else None
    )
    rate = ratio(num, den, 100)
    threshold = r.secondary_limit_pct
    ceiling = r.secondary_operator == "<="
    # Round the exact count boundary, since binary floats can move an integer across it.
    allowed = (
        (math.floor if ceiling else math.ceil)(den * Fraction(str(threshold)) / 100)
        if den
        else None
    )
    meets = (
        None
        if ss != State.FINAL or num is None or allowed is None
        else (num <= allowed if ceiling else num >= allowed)
    )
    bound = re.search(r"records (\d+) misroutes among the (\d+) adjudicated", r.question)
    low = high = extra = None
    if (
        bound
        and ss == State.WAIT
        and den
        and allowed is not None
        and "worst-case" in r.question
        and re.search(r"\b(?:Prueba|Comparte|primer pago)\b", g.ads[d.ad_id].ad_copy or "", re.I)
    ):
        known = int(bound[1])
        remaining = den - int(bound[2])
        if remaining < 0:
            raise ValueError("cohort mismatch")
        low = 100 * known / den
        high = 100 * (known + remaining) / den
        extra = allowed - known
        meets = remaining <= extra
        ss = State.SHORT
    spend = round(sum(x.spend_usd for x in ds), 2)
    cpo = ratio(spend, n)
    gross = unit_value(r, d.ad_id, cap)
    incentive = r.incentive_cost_usd if gross is not None else None
    value = Decimal(str(gross)) - Decimal(str(incentive or 0)) if gross is not None else None
    net = n * value - Decimal(str(spend)) if n is not None and value is not None else None
    quote = (
        cap.max_spend_usd
        if cap and re.search("indivisible booking|Signed account finance terms", cap.reason)
        else None
    )
    projected = (
        int(Decimal(str(quote)) * n // Decimal(str(spend)))
        if quote and spend and n is not None
        else None
    )
    primary: float | None = cpo
    if r.objective == Goal.MAX:
        primary = projected if quote else n
    if r.objective == Goal.NET:
        primary = float(round(net, 4)) if net is not None else None
        if quote is not None:
            primary = (
                float(round(projected * value - Decimal(str(quote)), 4))
                if projected is not None and value is not None
                else None
            )
    ps = os
    if os == State.FINAL:
        if primary is None:
            ps = State.NONE
        elif quote:
            ps = State.FORECAST
    funnel: dict[str, int | None] = {}
    for event in sorted({x.event for x in outs if x.stage == "funnel"}):
        rows = [x for x in outs if x.stage == "funnel" and x.event == event]
        funnel[event] = (
            sum(x.count for x in rows if x.count is not None)
            if combine
            and len(rows) == len(ds)
            and all(status(x, r.as_of) == State.FINAL for x in rows)
            else None
        )
    imp = sum(x.impressions for x in ds)
    clicks = sum(x.clicks for x in ds)
    interactions = (
        None
        if any(x.interactions is None for x in ds)
        else sum(x.interactions for x in ds if x.interactions is not None)
    )
    starts = (
        None
        if any(x.video_starts is None for x in ds)
        else sum(x.video_starts for x in ds if x.video_starts is not None)
    )
    refs = [
        r.case_id,
        d.ad_id,
        d.scope_id,
        *ids,
        *[x.report_id for x in outs],
        *[s.report_id for s in reviews],
    ]
    if cap:
        refs.append(cap.limit_id)
    return Performance(
        ad_variant_id=d.ad_id,
        scope=Location(scope_id=d.scope_id),
        delivery_ids=ids,
        spend_usd=spend,
        qualifying_outcomes=n,
        outcome_status=os,
        market=scope.region or scope.country,
        primary=Metric(
            name=r.objective.value,
            unit="count" if r.objective == Goal.MAX else "USD",
            value=primary,
            status=ps,
        ),
        secondary=Check(
            name=r.secondary_metric,
            unit="percent",
            value=rate,
            status=ss,
            operator=r.secondary_operator,
            limit=threshold,
            meets_limit=meets,
            numerator=num,
            denominator=den,
            window_days=next((s.window_days for s in checks.values()), None),
            best_case_pct=low,
            worst_case_pct=high,
            tolerable_additional=extra,
        ),
        impressions=imp,
        clicks=clicks,
        interactions=interactions,
        video_starts=starts,
        ctr_pct=ratio(clicks, imp, 100),
        engagement_pct=ratio(interactions, imp, 100),
        funnel=funnel,
        conversion_pct={k: ratio(n, v, 100) for k, v in funnel.items()},
        cost_per_outcome=cpo,
        outcomes_per_100_usd=ratio(n, spend, 100),
        contribution_per_unit=gross,
        incentive_cost_usd=incentive,
        net_contribution_per_unit=float(value)
        if incentive is not None and value is not None
        else None,
        net_per_dollar=(
            float(round(net / Decimal(str(spend)), 4)) if net is not None and spend else None
        ),
        quote_usd=quote,
        projected_outcomes=projected,
        evidence=refs,
        allowed_numerator=allowed,
        review_margin_pp=None
        if rate is None
        else round((threshold - rate) * (1 if ceiling else -1), 4),
        adverse_event_rate_pct=None
        if num is None
        else ratio(num + (1 if ceiling else -1), den, 100),
    )
