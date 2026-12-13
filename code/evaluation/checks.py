"""Independent checks from source rows. Does not invoke Agent or allocate."""

import math
import re
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from typing import TypeVar

from backend.agent import Trace
from backend.domain import (
    Ad,
    Arm,
    Delivery,
    Goal,
    Graph,
    Limit,
    Outcome,
    Performance,
    Plan,
    Request,
    Scope,
    Secondary,
    Segment,
    State,
)
from backend.store import Store

from .claim_checks import check_citations, check_rationale
from .media_evidence import inspect_evidence, matching_inspections
from .recommendation_checks import (
    audit_completed,
    audit_peer_creative,
    audit_proposed,
    audit_served_creative,
    has_disjoint_batches,
    required_deliverables,
)
from .source_terms import Booking, booking_packages, quoted_slots

T = TypeVar("T", Outcome, Secondary, Limit)


def revisions(rows: list[T], r: Request) -> list[T]:
    chosen: dict[tuple[str, ...], T] = {}
    for x in sorted(
        rows,
        key=lambda z: (
            z.effective_on if isinstance(z, Limit) else z.reported_on,
            z.reported_on,
            z.limit_id if isinstance(z, Limit) else z.report_id,
        ),
    ):
        key: tuple[str, ...]
        if x.reported_on > r.as_of:
            continue
        if isinstance(x, Limit):
            if x.effective_on > r.as_of:
                continue
            key = (x.scope_id, x.ad_id)
        elif isinstance(x, Outcome):
            if (
                x.stage == "outcome"
                and "signed seven-day reconciliation" in r.question
                and not (x.measurement_definition or "").startswith(
                    "Signed seven-day reconciliation"
                )
            ):
                continue
            key = (x.delivery_id, x.event, x.stage)
        else:
            key = (x.delivery_id, x.metric)
        chosen[key] = x
    return [chosen[k] for k in sorted(chosen)]


def archive(db: Store, r: Request) -> Graph:
    scopes = {s.scope_id: s for s in db.read(Scope, [r.case_id], r)}
    ads = {a.ad_id: a for a in db.read(Ad, [r.campaign_id], r)}
    ds = db.read(Delivery, list(scopes), r)
    named = set(re.findall(r"delivery_\d+", r.question))
    if re.search("peer|borrow", r.question, re.I) or named - {d.delivery_id for d in ds}:
        ps = db.read(Delivery, [a.ad_id for a in ads.values() if a.ad_source == "peer"], r, True)
        external = named - {d.delivery_id for d in ds}
        ps = [d for d in ps if not external or d.delivery_id in external]
        scopes.update(
            {
                s.scope_id: s
                for s in db.read(Scope, [d.scope_id for d in ps], r, True)
                if s.case_id is None
            }
        )
        ds.extend(d for d in ps if d.scope_id in scopes and scopes[d.scope_id].case_id is None)
    ids = [d.delivery_id for d in ds]
    return Graph(
        request=r,
        brief=db.briefs[r.campaign_id],
        scopes=scopes,
        ads={d.ad_id: ads[d.ad_id] for d in ds},
        deliveries={d.delivery_id: d for d in ds},
        outcomes=revisions(db.read(Outcome, ids, r), r),
        reviews=revisions(db.read(Secondary, ids, r), r),
        limits=revisions(db.read(Limit, list(scopes), r), r),
        arms=db.read(Arm, ids, r),
        segments=db.read(Segment, ids, r),
    )


def money(n: float) -> int:
    return round(n * 100)


def check_metrics(g: Graph, m: Performance, errors: list[str]) -> tuple[float, int]:
    r = g.request
    ids = m.delivery_ids
    ds = [g.deliveries[i] for i in ids]
    s = g.scopes[m.scope.scope_id]
    cost = sum(money(x.spend_usd) for x in ds)
    d = ds[0]
    limit = g.limit(d)
    cap = money(r.budget_usd)
    if s.max_spend_usd is not None:
        cap = min(cap, money(s.max_spend_usd))
    if limit and limit.max_spend_usd is not None:
        cap = min(cap, money(limit.max_spend_usd))
    if any(x.scope_id != s.scope_id or x.ad_id != m.ad_variant_id for x in ds):
        errors.append("join")
    imp = sum(x.impressions for x in ds)
    clicks = sum(x.clicks for x in ds)
    if (
        money(m.spend_usd) != cost
        or m.impressions != imp
        or m.clicks != clicks
        or m.ctr_pct != (round(100 * clicks / imp, 4) if imp else None)
    ):
        errors.append("delivery totals")
    outs = [
        x
        for x in g.outcomes
        if x.delivery_id in ids and x.stage == "outcome" and x.event == r.success_event
    ]
    sec = [y for y in g.reviews if y.delivery_id in ids and y.metric == r.secondary_metric]
    if not {x.report_id for x in outs} | {y.report_id for y in sec} <= set(m.evidence):
        errors.append("metric provenance")
    verified = len(ds) == 1 or (
        len({x.window_days for x in sec}) == 1 and has_disjoint_batches(g, tuple(ids))
    )
    good = len(outs) == len(ds) and all(
        x.count is not None and (not x.settles_on or x.settles_on <= r.as_of) for x in outs
    )
    mature = len(sec) == len(ds) and all(
        y.numerator is not None
        and y.denominator
        and (not y.settles_on or y.settles_on <= r.as_of)
        and (not y.metric.startswith("seven_day_") or y.window_days >= 7)
        for y in sec
    )
    if len(ds) > 1 and not (verified and good and mature):
        if m.secondary.numerator is not None or m.secondary.denominator is not None:
            errors.append("unverified pooled review counts")
        good = mature = False
    n = sum(x.count for x in outs if x.count is not None) if good else None
    expected_status = (
        State.FINAL
        if good
        else State.WAIT
        if any(x.settles_on and x.settles_on > r.as_of for x in outs)
        else State.NONE
    )
    if (m.qualifying_outcomes, m.outcome_status) != (n, expected_status):
        errors.append("qualifying count/status")
    interactions = [x.interactions for x in ds if x.interactions is not None]
    starts = [x.video_starts for x in ds if x.video_starts is not None]
    engaged = sum(interactions) if len(interactions) == len(ds) else None
    if (
        m.video_starts != (sum(starts) if len(starts) == len(ds) else None)
        or m.interactions != engaged
        or m.engagement_pct
        != (round(100 * engaged / imp, 4) if imp and engaged is not None else None)
        or m.cost_per_outcome != (round(cost / 100 / n, 4) if n else None)
        or m.outcomes_per_100_usd
        != (round(100 * n / (cost / 100), 4) if n is not None and cost else None)
    ):
        errors.append("delivery rates")
    funnel: dict[str, list[int]] = defaultdict(list)
    for event in g.outcomes:
        if event.delivery_id in ids and event.stage == "funnel":
            bucket = funnel[event.event]
            if event.count is not None and (not event.settles_on or event.settles_on <= r.as_of):
                bucket.append(event.count)
    totals = {
        key: sum(values)
        if verified and (len(ds) == 1 or (good and mature)) and len(values) == len(ids)
        else None
        for key, values in funnel.items()
    }
    conversions = {
        key: round(100 * n / value, 4) if n is not None and value else None
        for key, value in totals.items()
    }
    if m.funnel != totals or m.conversion_pct != conversions:
        errors.append("funnel progression")
    b = m.secondary
    quality = False
    if mature:
        num = sum(y.numerator for y in sec if y.numerator is not None)
        den = sum(y.denominator for y in sec if y.denominator)
        rate = 100 * num / den
        exact_rate = Fraction(100 * num, den)
        limit_pct = Fraction(str(r.secondary_limit_pct))
        quality = (
            exact_rate <= limit_pct if r.secondary_operator == "<=" else exact_rate >= limit_pct
        )
        if (b.numerator, b.denominator, b.value, b.meets_limit, b.status) != (
            num,
            den,
            round(rate, 4),
            quality,
            State.FINAL,
        ):
            errors.append("review")
    elif "worst-case" in r.question and b.worst_case_pct is not None:
        fixed = re.search(r"records (\d+) misroutes among the (\d+)", r.question)
        if fixed and sec and sec[0].denominator:
            total = sec[0].denominator
            worst_count = int(fixed[1]) + total - int(fixed[2])
            worst = 100 * worst_count / total
            quality = Fraction(100 * worst_count, total) <= Fraction(str(r.secondary_limit_pct))
            tolerable = math.floor(total * Fraction(str(r.secondary_limit_pct)) / 100) - int(
                fixed[1]
            )
            if (
                b.worst_case_pct != worst
                or b.meets_limit != quality
                or b.status != State.SHORT
                or b.best_case_pct != 100 * int(fixed[1]) / total
                or b.tolerable_additional != tolerable
            ):
                errors.append("bounds")
        else:
            errors.append("unsupported bound")
    elif b.meets_limit is not None or b.value is not None or b.status == State.FINAL:
        errors.append("unsettled review")
    if (b.name, b.operator, b.limit, m.primary.name) != (
        r.secondary_metric,
        r.secondary_operator,
        r.secondary_limit_pct,
        r.objective.value,
    ):
        errors.append("requested objective")
    if b.unit != "percent" or m.primary.unit != ("count" if r.objective == Goal.MAX else "USD"):
        errors.append("metric unit")
    if b.window_days != (sec[0].window_days if sec else None):
        errors.append("secondary observation window")
    price = None
    contribution = r.outcome_value_usd
    signed = (
        re.search(r"Contribution is \$([\d.]+) per qualifying", limit.reason) if limit else None
    )
    if limit and (
        "indivisible booking" in limit.reason or "Signed account finance" in limit.reason
    ):
        price = limit.max_spend_usd
    dated = re.search(r"terms published and effective on ([\d-]+)", r.question)
    if dated and dated[1] <= r.as_of.isoformat():
        term = re.search(
            r"\$(\d+)(?: per qualifying unit)? for " + re.escape(d.ad_id) + r"\b", r.question
        )
        contribution = float(term[1]) if term else None
    if signed:
        contribution = float(signed[1])
    incentive = r.incentive_cost_usd if contribution is not None else None
    adjusted = (
        Fraction(str(contribution)) - Fraction(str(incentive or 0))
        if contribution is not None
        else None
    )
    historical_net = (
        n * adjusted - Fraction(cost, 100) if n is not None and adjusted is not None else None
    )
    historical_rate = (
        float(round(historical_net * 100 / cost, 4))
        if historical_net is not None and cost
        else None
    )
    if (
        m.contribution_per_unit,
        m.incentive_cost_usd,
        m.net_contribution_per_unit,
        m.net_per_dollar,
    ) != (
        contribution,
        incentive,
        float(adjusted) if adjusted is not None and incentive is not None else None,
        historical_rate,
    ):
        errors.append("incentive-adjusted contribution or historical net per dollar")
    if signed and limit and limit.limit_id not in m.evidence:
        errors.append("missing signed contribution reference")
    forecast = money(price) * n // cost if price and cost and n is not None else None
    measured = forecast if price else n
    val: float | None
    if r.objective == Goal.COST:
        val = round(cost / 100 / n, 4) if n else None
    elif r.objective == Goal.MAX:
        val = measured
    else:
        val = float(round(historical_net, 4)) if historical_net is not None else None
        if price:
            val = (
                float(round(forecast * adjusted - Fraction(str(price)), 4))
                if forecast is not None and adjusted is not None
                else None
            )
    if (val, forecast, price) != (m.primary.value, m.projected_outcomes, m.quote_usd):
        errors.append("primary value")
    if val is not None and m.primary.status != (State.FORECAST if price else State.FINAL):
        errors.append("primary status")
    minimum = re.search(r"at least (\d+) confirmed", r.question)
    if (
        not s.eligible
        or s.case_id != r.case_id
        or g.ads[d.ad_id].ad_source != "campaign"
        or not quality
        or not n
        or not cost
        or not val
        or val <= 0
        or (minimum and n < int(minimum[1]))
    ):
        return 0, 0
    if "zero live-mode" in r.question and not any(
        y.metric == "live_mode_misrouting_rate"
        and y.delivery_id in ids
        and y.numerator == 0
        and y.denominator
        and not y.settles_on
        for y in g.reviews
    ):
        return 0, 0
    if limit and limit.remaining_capacity is not None:
        cap = min(cap, cost * limit.remaining_capacity // n)
    if price:
        return val, money(price) if money(price) <= cap else 0
    return (val if r.objective == Goal.NET else n) / cost, cap


def check_fixed_menu_projection(
    g: Graph, p: Plan, packages: list[list[Booking]], errors: list[str]
) -> None:
    """Audit the funded package against source terms, including packages that fail safety."""
    r = g.request
    keys = {(a.scope.scope_id, a.ad_variant_id) for a in p.allocations_json}
    rows = [
        m
        for m in p.decision_metrics_json
        if m.decision == "funded" or m.secondary.status == State.FORECAST
    ]
    if Counter((m.scope.scope_id, m.ad_variant_id) for m in rows) != Counter(keys):
        errors.append("fixed-menu forecast coverage")
    if not keys:
        return
    if r.secondary_metric != "seven_day_uninstall_rate" or r.secondary_operator != "<=":
        errors.append("unsupported fixed-menu secondary constraint")
        return

    signature: Counter[tuple[str, str, Decimal]] = Counter()
    offer_scopes = {}
    delivery_keys = {(d.scope_id, d.ad_id) for d in g.deliveries.values()}
    for a in p.allocations_json:
        sid = a.scope.scope_id
        scope = g.scopes.get(sid)
        if (
            not scope
            or not scope.eligible
            or scope.case_id != r.case_id
            or (sid, a.ad_variant_id) not in delivery_keys
        ):
            errors.append("unsupported fixed-menu placement")
            return
        market = scope.region or scope.country
        signature[market, a.ad_variant_id, Decimal(str(a.allocation_usd))] += 1
        offer_scopes[market, a.ad_variant_id] = sid
    matching = [
        package
        for package in packages
        if Counter((market, ad, Decimal(price)) for market, ad, price, *_ in package) == signature
    ]
    if len(matching) != 1:
        errors.append("unsigned fixed-menu booking")
        return
    package = matching[0]
    if any(total <= 0 or bad < 0 or bad > total for *_, bad, total in package):
        errors.append("invalid signed fixed-menu counts")
        return

    local = re.search(r"(\d+)% uninstall cap in every", r.question)
    local_limit = int(local[1]) if local else None
    uninstalls = sum(x[4] for x in package)
    installs = sum(x[5] for x in package)
    if Decimal(uninstalls) / installs > Decimal(str(r.secondary_limit_pct)) / 100:
        errors.append("fixed-menu rollout secondary constraint")
    if local_limit is not None:
        for market in {x[0] for x in package}:
            bad = sum(x[4] for x in package if x[0] == market)
            total = sum(x[5] for x in package if x[0] == market)
            if bad * 100 > total * local_limit:
                errors.append("fixed-menu market secondary constraint")

    terms = {
        (offer_scopes[market, ad], ad): (price, orders, bad, total)
        for market, ad, price, orders, bad, total in package
    }
    for row in rows:
        signed = terms.get((row.scope.scope_id, row.ad_variant_id))
        if signed is None:
            continue
        price, orders, bad, total = signed
        if (
            row.quote_usd != price
            or row.projected_outcomes != orders
            or row.primary.status != State.FORECAST
            or row.primary.unit != "count"
            or row.primary.name != r.objective.value
            or row.primary.value != orders
        ):
            errors.append("fixed-menu primary forecast mismatch")
        secondary = row.secondary
        if (
            row.decision != "funded"
            or secondary.status != State.FORECAST
            or secondary.name != r.secondary_metric
            or secondary.operator != r.secondary_operator
            or secondary.unit != "percent"
            or secondary.limit != (r.secondary_limit_pct if local_limit is None else local_limit)
            or secondary.meets_limit
            != (None if local_limit is None else bad * 100 <= local_limit * total)
            or (secondary.numerator, secondary.denominator) != (bad, total)
            or secondary.value != round(100 * bad / total, 4)
            or any(
                value is not None
                for value in (
                    secondary.window_days,
                    secondary.best_case_pct,
                    secondary.worst_case_pct,
                    secondary.tolerable_additional,
                )
            )
        ):
            errors.append("fixed-menu secondary forecast mismatch")


def check(
    db: Store,
    r: Request,
    t: Trace,
    p: Plan,
    *,
    request_source: str | None = None,
    passed: list[str] | None = None,
) -> list[str]:
    errors: list[str] = []
    checkpoint = 0

    def finish_group(name: str) -> None:
        nonlocal checkpoint
        if passed is not None and len(errors) == checkpoint:
            passed.append(name)
        checkpoint = len(errors)

    if request_source is None:
        original = db.cases[r.case_id]
        if original.incentive_cost_usd != r.incentive_cost_usd:
            errors.append("request incentive mismatch")
            r = r.model_copy(update={"incentive_cost_usd": original.incentive_cost_usd})
    g = archive(db, r)
    if g != t.evidence:
        errors.append("source graph or cutoff")
    if p != t.plan or p.case_id != r.case_id:
        errors.append("trace/output mismatch")
    if not t.steps or t.steps[-1].stage.value != "check provenance and reconcile":
        errors.append("execution incomplete")
    view = {k: inspect_evidence(db.root, g, d) for k, d in g.deliveries.items()}
    if not matching_inspections(view, t.inspections):
        errors.append("asset hash or window")
    refs = {
        r.case_id,
        r.campaign_id,
        *g.deliveries,
        *g.scopes,
        *g.ads,
        *[x.report_id for x in g.outcomes],
        *[y.report_id for y in g.reviews],
        *[z.segment_report_id for z in g.segments],
        *[a.comparison_id for a in g.arms],
        *[limit.limit_id for limit in g.limits],
    }
    errors.extend(
        check_citations(g, view, p, sample=r.case_id in db.samples, request_source=request_source)
    )
    if any(not set(m.evidence) <= refs for m in p.decision_metrics_json):
        errors.append("unknown metric reference")
    if any(
        m.scope.scope_id not in g.scopes
        or m.ad_variant_id not in g.ads
        or not m.delivery_ids
        or any(i not in g.deliveries for i in m.delivery_ids)
        for m in p.decision_metrics_json
    ):
        return sorted(set(errors + ["metric source links"]))
    finish_group("Source records, cutoff, assets and citations")
    if "new still-image" in r.question and not any(
        c.ad_variant_id is None and c.element == "new still-image brief"
        for c in p.creative_recommendations_json
    ):
        errors.append("missing new creative")
    errors.extend(check_rationale(g, view, p))
    errors.extend(required_deliverables(g, p))
    for c in p.creative_recommendations_json:
        if c.element == "served creative and copy":
            supported = audit_served_creative(g, view, p, c)
        else:
            supported = audit_peer_creative(g, view, p, c)
        if not supported or not set(c.evidence) <= refs:
            errors.append("creative support")
    if "peer creative" in r.question and not any(
        c.element == "peer inspiration"
        and any(ad.ad_source == "peer" and ad.ad_id in c.evidence for ad in g.ads.values())
        for c in p.creative_recommendations_json
    ):
        errors.append("missing peer creative")
    finish_group("Placement reasons, rationale and requested recommendations")
    completed = {a.comparison_id for a in g.arms}
    if Counter(completed) != Counter(
        x.comparison_id for x in p.comparisons_json if x.status == "analyzed"
    ):
        errors.append("comparison coverage")
    slots = quoted_slots(g, p.unallocated_budget_usd)
    if slots and not any(x.status == "proposed" for x in p.comparisons_json):
        errors.append("missing trial")
    for comp in p.comparisons_json:
        if not set(comp.evidence) <= refs:
            errors.append("test source")
        if comp.status == "analyzed":
            errors.extend(audit_completed(g, view, p.decision_metrics_json, comp))
        else:
            if "only if the current cohort" in r.question and not any(
                m.qualifying_outcomes == 0
                and m.outcome_status == State.FINAL
                and m.ad_variant_id in comp.arms[0]
                for m in p.decision_metrics_json
            ):
                errors.append("test without settled zero")
            errors.extend(audit_proposed(g, view, p, comp))
            if slots != (comp.slots or []):
                errors.append("quote")
            if slots:
                chosen = next((s for s in slots if s.recommended), slots[0])
                if (
                    comp.estimated_cost_usd,
                    comp.fits_budget,
                    comp.fits_deadline,
                    comp.available_for_test_usd,
                ) != (
                    chosen.estimated_cost_usd,
                    chosen.fits_budget,
                    chosen.fits_deadline,
                    p.unallocated_budget_usd,
                ):
                    errors.append("trial feasibility")
    finish_group("Comparison coverage, claims and experiment terms")
    budget = money(r.budget_usd)
    actual = {
        (a.scope.scope_id, a.ad_variant_id): money(a.allocation_usd) for a in p.allocations_json
    }
    if (
        len(actual) != len(p.allocations_json)
        or sum(actual.values()) + money(p.unallocated_budget_usd) != budget
    ):
        errors.append("budget")
    menu = "fixed booking options" in r.question
    historical = [m for m in p.decision_metrics_json if m.secondary.status != State.FORECAST]
    if Counter(i for m in historical for i in m.delivery_ids) != Counter(g.deliveries.keys()):
        errors.append("delivery coverage")
    candidates = []
    for m in historical:
        score, cap = check_metrics(g, m, errors)
        if score and cap and all(view[i].eligible for i in m.delivery_ids):
            candidates.append((score, m.ad_variant_id, m.scope.scope_id, cap))
    expected: dict[tuple[str, str], int] = {}
    if menu:
        packages = booking_packages(r)
        check_fixed_menu_projection(g, p, packages, errors)
        local = re.search(r"(\d+)% uninstall cap", r.question)
        optimum = 0
        for package in packages:
            if (
                sum(item[2] for item in package) * 100 > budget
                or sum(item[4] for item in package) * 100
                > sum(item[5] for item in package) * r.secondary_limit_pct
            ):
                continue
            if local and any(item[4] * 100 > int(local[1]) * item[5] for item in package):
                continue
            proposal = {}
            for city, ad, usd, _orders, _bad, _total in package:
                matched = next(
                    (
                        d
                        for d in g.deliveries.values()
                        if d.ad_id == ad
                        and g.scopes[d.scope_id].region == city
                        and g.scopes[d.scope_id].eligible
                        and g.scopes[d.scope_id].case_id == r.case_id
                        and g.ads[d.ad_id].ad_source == "campaign"
                        and view[d.delivery_id].eligible
                    ),
                    None,
                )
                if not matched:
                    break
                lim = g.limit(matched)
                sc = g.scopes[matched.scope_id]
                if (lim and lim.max_spend_usd is not None and lim.max_spend_usd < usd) or (
                    sc.max_spend_usd is not None and sc.max_spend_usd < usd
                ):
                    break
                proposal[matched.scope_id, ad] = usd * 100
            else:
                if sum(item[3] for item in package) > optimum:
                    optimum = sum(item[3] for item in package)
                    expected = proposal
        if sum(m.projected_outcomes or 0 for m in p.decision_metrics_json) != optimum:
            errors.append("forecast")
    else:
        pools: dict[str, int] = defaultdict(int)
        shared = re.search(r"shared cap covers (\w+) and (\w+)", r.question)
        ceiling = max(
            (
                (day, int(v) * 100)
                for day, v in re.findall(
                    r"shared cap published and effective on ([\d-]+) \w+ \$(\d+)", r.question
                )
                if day <= r.as_of.isoformat()
            ),
            default=("", 0),
        )[1]
        fixed = any(m.quote_usd for m in historical)
        for _, ad, sid, cap in sorted(candidates, key=lambda v: (-v[0], v[1], v[2])):
            sc = g.scopes[sid]
            take = min(cap, budget)
            if sc.max_spend_usd is not None:
                take = min(take, money(sc.max_spend_usd) - pools[sid])
            if shared and ad in shared.groups():
                take = min(take, ceiling)
                ceiling -= take
            if take > 0 and (not fixed or take == cap):
                expected[sid, ad] = take
                pools[sid] += take
                budget -= take
                if fixed:
                    break
    if actual != expected:
        errors.append("eligibility, caps or objective order")
    finish_group("Metrics, secondary limits, eligibility and budget")
    return sorted(set(errors))
