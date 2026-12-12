"""Constrained rollout. Divisible placements and indivisible menus use separate solvers."""

import re
from decimal import Decimal
from itertools import combinations

from .domain import Allocation, Goal, Graph, Metric, Performance, Request, State
from .media import Inspection
from .metrics import groups, measure
from .temporal import status


def cents(amount: float) -> int:
    return int(Decimal(str(amount)) * 100)


def shared(r: Request) -> tuple[set[str], int]:
    pair = re.search(r"shared cap covers (ad_\d+) and (ad_\d+)", r.question)
    if not pair:
        return set(), 0
    quotes = [
        (day, cents(float(v)))
        for day, v in re.findall(
            r"shared cap published and effective on ([\d-]+) (?:was|is) \$([\d]+)", r.question
        )
        if day <= r.as_of.isoformat()
    ]
    return set(pair.groups()), max(quotes)[1] if quotes else 0


def room(g: Graph, m: Performance) -> int:
    d = g.deliveries[m.delivery_ids[0]]
    sc = g.scopes[d.scope_id]
    limit = g.limit(d)
    amounts = [cents(g.request.budget_usd)]
    if sc.max_spend_usd is not None:
        amounts.append(cents(sc.max_spend_usd))
    if limit:
        if limit.max_spend_usd is not None:
            amounts.append(cents(limit.max_spend_usd))
        if limit.remaining_capacity is not None:
            amounts.append(
                limit.remaining_capacity * cents(m.spend_usd) // m.qualifying_outcomes
                if m.qualifying_outcomes
                else 0
            )
    return min(amounts)


def reject(g: Graph, m: Performance, views: dict[str, Inspection]) -> str:
    r = g.request
    sc = g.scopes[m.scope.scope_id]
    if g.ads[m.ad_variant_id].ad_source != "campaign":
        return "peer only"
    if not sc.eligible or sc.case_id != r.case_id:
        return "outside eligible scope"
    if sc.max_spend_usd == 0:
        return "scope closed"
    rejected = [views[i] for i in m.delivery_ids if not views[i].eligible]
    if rejected:
        failures = sorted({failure for view in rejected for failure in view.clearance_failures})
        return "creative fails clearance" + (f" ({', '.join(failures)})" if failures else "")
    if m.qualifying_outcomes is None:
        return "outcomes " + m.outcome_status.value
    if not m.qualifying_outcomes or not m.spend_usd:
        return "no measured yield"
    minimum = re.search(r"at least (\d+) confirmed outcomes", r.question)
    if minimum and m.qualifying_outcomes < int(minimum[1]):
        return "below evidence minimum"
    if "zero live-mode" in r.question:
        audits = [
            s
            for s in g.reviews
            if s.delivery_id in m.delivery_ids and s.metric == "live_mode_misrouting_rate"
        ]
        if len(audits) != len(m.delivery_ids) or any(
            s.numerator != 0 or status(s, r.as_of) != State.FINAL for s in audits
        ):
            return "live-mode check failed"
    if m.secondary.meets_limit is not True:
        return (
            "secondary failed"
            if m.secondary.meets_limit is False
            else "secondary " + m.secondary.status.value
        )
    if m.primary.value is None or m.primary.value <= 0:
        return "no positive objective value"
    if not room(g, m):
        return "ad or capacity closed"
    if (
        "complete block" in r.question or "full-budget alternatives" in r.question
    ) and not m.quote_usd:
        return "missing signed price"
    return ""


def score(m: Performance) -> float:
    if m.primary.value is None or not m.spend_usd:
        return 0
    if m.quote_usd:
        return m.primary.value
    if m.primary.name == Goal.NET:
        return m.primary.value / m.spend_usd
    return (m.qualifying_outcomes or 0) / m.spend_usd


def book(m: Performance, amount: int) -> Allocation:
    return Allocation(ad_variant_id=m.ad_variant_id, scope=m.scope, allocation_usd=amount / 100)


def allocate(
    g: Graph, views: dict[str, Inspection]
) -> tuple[list[Performance], list[Allocation], float]:
    r = g.request
    metrics = [measure(g, ds) for ds in groups(g)]
    if "fixed booking options" in r.question:
        return menu(g, metrics, views)
    left = cents(r.budget_usd)
    pairs, remaining = shared(r)
    scope_spend: dict[str, int] = {}
    funded: list[Allocation] = []
    result = []
    fixed = any(m.quote_usd is not None for m in metrics)
    for m in sorted(metrics, key=lambda x: (-score(x), x.ad_variant_id, x.scope.scope_id)):
        reason = reject(g, m, views)
        sid = m.scope.scope_id
        sc = g.scopes[sid]
        available = room(g, m)
        if sc.max_spend_usd is not None:
            available = min(available, cents(sc.max_spend_usd) - scope_spend.get(sid, 0))
        if m.ad_variant_id in pairs:
            available = min(available, remaining)
        amount = min(left, available)
        if fixed:
            quote = cents(m.quote_usd or 0)
            if funded or not quote or quote > amount:
                reason = reason or "indivisible option excluded"
            amount = quote
        if not reason and amount:
            funded.append(book(m, amount))
            scope_spend[sid] = scope_spend.get(sid, 0) + amount
            if m.ad_variant_id in pairs:
                remaining -= amount
            left -= amount
            reason = "funded"
        result.append(
            m.model_copy(
                update={
                    "decision": reason or "budget or shared cap exhausted",
                    "available_usd": available / 100,
                }
            )
        )
    return result, funded, left / 100


# (market, variant, price, orders, uninstalls, installs)
Option = tuple[str, str, int, int, int, int]


def options(r: Request) -> list[list[Option]]:
    single = re.findall(
        r"spend \$(\d+) on (ad_\d+) in (\w+) for (\d+) qualifying orders from "
        r"(\d+) installs with (\d+) expected uninstall",
        r.question,
    )
    items = [
        (city, ad, int(price), int(n), int(bad), int(total))
        for price, ad, city, n, total, bad in single
    ]
    bundle = re.findall(r"\$(\d+) on (\w+) (ad_\d+) for (\d+)", r.question)
    rates = {
        city: (int(bad), int(total))
        for bad, total, city in re.findall(
            r"(\d+) (?:uninstall )?from (\d+) (\w+) installs", r.question
        )
    }
    if not items or not bundle:
        raise ValueError("incomplete signed menu")
    return [list(p) for n in range(1, len(items) + 1) for p in combinations(items, n)] + [
        [(city, ad, int(price), int(count), *rates[city]) for price, city, ad, count in bundle]
    ]


def menu(
    g: Graph, metrics: list[Performance], views: dict[str, Inspection]
) -> tuple[list[Performance], list[Allocation], float]:
    r = g.request
    local = re.search(r"(\d+)% uninstall cap in every", r.question)
    by = {
        (m.market, m.ad_variant_id): m
        for m in metrics
        if g.scopes[m.scope.scope_id].eligible
        and g.ads[m.ad_variant_id].ad_source == "campaign"
        and all(views[i].eligible for i in m.delivery_ids)
    }
    valid = []
    for parts in options(r):
        if sum(x[2] for x in parts) > r.budget_usd:
            continue
        if sum(x[4] for x in parts) * 100 > r.secondary_limit_pct * sum(x[5] for x in parts):
            continue
        if any(
            (city, ad) not in by
            or price * 100 > room(g, by[city, ad])
            or (local and bad * 100 > int(local[1]) * den)
            for city, ad, price, n, bad, den in parts
        ):
            continue
        valid.append(parts)
    best = max(valid, key=lambda p: sum(x[3] for x in p), default=[])
    funded: list[Allocation] = []
    results = [m.model_copy(update={"decision": "outside selected menu"}) for m in metrics]
    for city, ad, price, n, bad, den in best:
        m = by[city, ad]
        funded.append(book(m, price * 100))
        results.append(
            m.model_copy(
                update={
                    "decision": "funded",
                    "available_usd": room(g, m) / 100,
                    "projected_outcomes": n,
                    "quote_usd": price,
                    "primary": Metric(
                        name=r.objective.value, value=n, unit="count", status=State.FORECAST
                    ),
                    "secondary": m.secondary.model_copy(
                        update={
                            "value": round(100 * bad / den, 4),
                            "numerator": bad,
                            "denominator": den,
                            "status": State.FORECAST,
                            "limit": float(local[1]) if local else r.secondary_limit_pct,
                            "meets_limit": bad * 100 <= float(local[1]) * den if local else None,
                            "window_days": None,
                        }
                    ),
                    "review_margin_pp": None,
                    "adverse_event_rate_pct": None,
                    "allowed_numerator": None,
                }
            )
        )
    return results, funded, r.budget_usd - sum(x[2] for x in best)
