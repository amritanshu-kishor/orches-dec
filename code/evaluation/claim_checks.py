"""Validate the report's controlled factual prose from archived evidence.

The wording here is the accepted report format. This module does not invoke the
agent, allocator, or any production prose renderer.
"""

import re
from collections import Counter
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from fractions import Fraction

from backend.domain import Goal, Graph, Performance, Plan, State

from .media_evidence import InspectionView


def check_citations(
    g: Graph,
    views: Mapping[str, InspectionView],
    p: Plan,
    *,
    sample: bool,
    request_source: str | None = None,
) -> list[str]:
    expected: dict[str, tuple[str, str]] = {}

    def add(key: str, source: str, detail: str) -> None:
        expected[key] = source, detail

    r = g.request
    add(
        r.case_id,
        request_source or ("sample_marketing_requests.csv" if sample else "marketing_requests.csv"),
        f"{r.objective.value} on {r.success_event}, ${r.budget_usd:g} by {r.decision_deadline}. "
        f"{r.secondary_metric} {r.secondary_operator} {r.secondary_limit_pct:g}%.",
    )
    add(r.campaign_id, f"campaign_briefs/{g.brief.file}", g.brief.content.splitlines()[0])
    for key, scope in g.scopes.items():
        values = (
            scope.country,
            scope.region,
            scope.audience,
            scope.age_band,
            scope.language,
            scope.platform,
            scope.channel,
            scope.device,
            scope.os,
        )
        location = ", ".join(v for v in values if v)
        kind = "peer" if scope.case_id is None else "eligible" if scope.eligible else "excluded"
        cap = scope.max_spend_usd if scope.max_spend_usd is not None else "unspecified"
        add(key, "case_scopes.sqlite", f"{kind} {location}. Scope cap {cap}.")
    for key, ad in g.ads.items():
        add(
            key,
            "ads.sqlite",
            f"{ad.brand} {ad.ad_source}. {ad.ad_copy or 'No body copy'} | CTA {ad.cta or 'absent'}",
        )
    for key, delivery in g.deliveries.items():
        view = views[key]
        add(
            key,
            "delivery_report.sqlite",
            f"{delivery.ad_id} in {delivery.scope_id} "
            f"on {delivery.delivery_date}. ${delivery.spend_usd:g}, "
            f"{delivery.clicks}/{delivery.impressions} clicks. {view.visible}. "
            f"{view.copy_language} copy.",
        )
    for outcome in g.outcomes:
        due = f"Due {outcome.settles_on}. " if outcome.settles_on else ""
        count = outcome.count if outcome.count is not None else missing(outcome.settles_on, r.as_of)
        add(
            outcome.report_id,
            "outcome_reports.sqlite",
            f"{outcome.delivery_id} {outcome.event} {count} reported {outcome.reported_on}. "
            + due
            + (outcome.measurement_definition or ""),
        )
    for review in g.reviews:
        due = f" Due {review.settles_on}." if review.settles_on else ""
        count = (
            review.numerator
            if review.numerator is not None
            else missing(review.settles_on, r.as_of)
        )
        denominator = review.denominator if review.denominator is not None else "unknown"
        add(
            review.report_id,
            "secondary_reports.sqlite",
            f"{review.delivery_id} {review.metric} {count}/{denominator} "
            f"in {review.window_days} days reported {review.reported_on}.{due}",
        )
    for item in g.limits:
        cap = item.max_spend_usd if item.max_spend_usd is not None else "unspecified"
        capacity = item.remaining_capacity if item.remaining_capacity is not None else "unspecified"
        add(
            item.limit_id,
            "ad_limits.sqlite",
            f"{item.ad_id} in {item.scope_id} "
            f"effective {item.effective_on}, cap {cap}, capacity {capacity}. {item.reason}",
        )
    for key in {a.comparison_id for a in g.arms}:
        add(
            key,
            "ab_tests.sqlite",
            " ".join(
                f"{a.arm_id} {a.delivery_id} {a.assignment_method}"
                for a in g.arms
                if a.comparison_id == key
            ),
        )
    for s in g.segments:
        clicks = s.cta_clicks if s.cta_clicks is not None else "unknown"
        add(
            s.segment_report_id,
            "video_segment_metrics.sqlite",
            f"{s.delivery_id} {s.segment_start_ms}–{s.segment_end_ms} ms. {s.playbacks_at_start} "
            f"to {s.playbacks_at_end} playbacks, {clicks} CTA clicks.",
        )

    issues = []
    if Counter(ref.source_id for ref in p.evidence_refs_json) != Counter(expected.keys()):
        issues.append("citations")
    if any(
        ref.source_id in expected and ref.source != expected[ref.source_id][0]
        for ref in p.evidence_refs_json
    ):
        issues.append("citation source")
    if any(
        ref.source_id in expected and ref.detail.strip() != expected[ref.source_id][1].strip()
        for ref in p.evidence_refs_json
    ):
        issues.append("citation detail")
    return issues


def missing(due: date | None, cutoff: date) -> str:
    return "pending" if due and due > cutoff else "unavailable"


def divided(top: float | None, bottom: float | None, scale: int = 1) -> float | None:
    return round(scale * top / bottom, 4) if top is not None and bottom else None


def peer_benchmark_claims(g: Graph, base: Performance, reference: Performance) -> set[str]:
    """Validate peer benchmark claims using source snapshots and scope rows."""
    request = g.request
    peer_id = reference.delivery_ids[0]

    def rejected(reason: str) -> set[str]:
        return {f"Do not transfer the benchmark from {peer_id} given {reason}."}

    if len(base.delivery_ids) != 1 or len(reference.delivery_ids) != 1:
        return rejected("unverified single-delivery measurement windows")
    primary = g.deliveries[base.delivery_ids[0]]
    peer = g.deliveries[peer_id]
    scope = g.scopes[primary.scope_id]
    cohort = g.scopes[peer.scope_id]
    if (
        scope.eligible is not True
        or scope.case_id != request.case_id
        or g.ads[primary.ad_id].ad_source != "campaign"
    ):
        return rejected("no eligible client reference cohort")
    if request.objective == Goal.NET:
        return rejected("unverified comparable peer net-value economics")

    published = [o for o in g.outcomes if o.reported_on <= request.as_of]
    goals = [o for o in published if o.stage == "outcome" and o.delivery_id == peer_id]
    if len(goals) != 1 or not (goals[0].measurement_definition or "").strip():
        return rejected("no documented peer qualifying goal")
    peer_goal = goals[0]
    if peer_goal.event != request.success_event:
        return rejected(
            f"peer qualifying outcome {peer_goal.event} and client qualifying outcome "
            f"{request.success_event}"
        )
    settled = [
        o
        for o in published
        if o.count is not None and (o.settles_on is None or o.settles_on <= request.as_of)
    ]
    client_goal = next(
        (
            o
            for o in settled
            if o.stage == "outcome"
            and o.delivery_id == primary.delivery_id
            and o.event == request.success_event
        ),
        None,
    )
    if peer_goal not in settled or client_goal is None:
        return rejected("unsettled or unavailable qualifying outcome evidence")
    if client_goal.measurement_definition:
        definition = (peer_goal.measurement_definition or "").casefold()
        marker = " campaign outcome."
        prefix, split, description = definition.partition(marker)
        if split and "." not in prefix:
            definition = description
        if definition.split() != client_goal.measurement_definition.casefold().split():
            return rejected("different qualifying outcome definitions")

    excluded = {"scope_id", "case_id", "eligible", "max_spend_usd"}
    if not scope.audience.strip() or scope.model_dump(exclude=excluded) != cohort.model_dump(
        exclude=excluded
    ):
        return rejected("different or unverified audience or delivery scope")

    windows: dict[str, dict[tuple[str, str, date, date], int]] = {
        primary.delivery_id: {},
        peer_id: {},
    }
    for result in settled:
        if result.stage != "funnel" or result.delivery_id not in windows or result.count is None:
            continue
        definition, separator, span = (result.measurement_definition or "").partition(
            " Reporting window "
        )
        if (
            not separator
            or not definition
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2} through \d{4}-\d{2}-\d{2}\.?", span)
        ):
            continue
        try:
            start, end = (date.fromisoformat(part) for part in span.rstrip(".").split(" through "))
        except ValueError:
            continue
        if start <= end <= request.as_of:
            windows[result.delivery_id][result.event, definition, start, end] = result.count
    first, second = windows[primary.delivery_id], windows[peer_id]
    common = first.keys() & second.keys()
    if not common or not primary.impressions or not peer.impressions:
        return rejected("no matched funnel definition and observation window")
    return {
        f"Matched {(end - start).days + 1}-day {event} per 100 impressions only, "
        f"{divided(first[event, label, start, end], primary.impressions, 100)} vs "
        f"{divided(second[event, label, start, end], peer.impressions, 100)}. "
        "No qualifying-outcome inference."
        for event, label, start, end in common
    }


def benchmark_claims(g: Graph, base: Performance, reference: Performance) -> set[str]:
    """Supported descriptions of this specific funnel comparison."""
    if g.ads[reference.ad_variant_id].ad_source == "peer":
        return peer_benchmark_claims(g, base, reference)
    dims = ("audience", "region", "language", "age_band", "platform", "channel")
    a, b = g.scopes[base.scope.scope_id], g.scopes[reference.scope.scope_id]
    prefix = f"Do not transfer the benchmark from {reference.delivery_ids[0]} given "
    if any(getattr(a, f) != getattr(b, f) for f in dims):
        return {prefix + "different or unverified audience."}

    def definitions(ids: list[str]) -> dict[str, tuple[str, int | None]]:
        result = {}
        for out in g.outcomes:
            text = out.measurement_definition or ""
            label, separator, period = text.partition("Reporting window")
            if out.delivery_id in ids and separator:
                dates = re.findall(r"\d{4}-\d{2}-\d{2}", period)
                days = (
                    (date.fromisoformat(dates[1]) - date.fromisoformat(dates[0])).days + 1
                    if len(dates) == 2
                    else None
                )
                result[out.event] = (label, days)
        return result

    left, right = definitions(base.delivery_ids), definitions(reference.delivery_ids)
    claims = set()
    matched = set()
    for event in left.keys() & right.keys():
        label, days = left[event]
        if days and left[event] == right[event]:
            x = divided(base.funnel.get(event), base.impressions, 100)
            y = divided(reference.funnel.get(event), reference.impressions, 100)
            matched.add(
                f"Matched {days}-day {event} per 100 impressions only, {x} vs {y}. "
                "No qualifying-outcome inference."
            )
        else:
            claims.add(
                prefix
                + f"{event} windows {days} vs {right[event][1]} days or different definitions."
            )
    return matched or claims or {prefix + "no matched event definition and observation length."}


def shared_limit(g: Graph) -> tuple[tuple[str, ...], int]:
    r = g.request
    pair = re.search(r"shared cap covers (ad_\d+) and (ad_\d+)", r.question)
    terms = [
        (day, int(amount))
        for day, amount in re.findall(
            r"shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:is|was) \$(\d+)",
            r.question,
        )
        if day <= r.as_of.isoformat()
    ]
    return tuple(sorted(pair.groups())) if pair else (), max(terms, default=("", 0))[1]


def supported_decision(
    g: Graph, views: Mapping[str, InspectionView], m: Performance, p: Plan
) -> bool:
    scope = g.scopes[m.scope.scope_id]
    ad = g.ads[m.ad_variant_id]
    r = g.request
    decision = m.decision
    funded = any(
        a.scope == m.scope and a.ad_variant_id == m.ad_variant_id for a in p.allocations_json
    )
    if m.market != (scope.region or scope.country):
        return False
    if decision == "funded":
        return funded
    if funded and not (
        decision == "outside selected menu" and m.secondary.status != State.FORECAST
    ):
        return False
    limit = g.limit(g.deliveries[m.delivery_ids[0]])
    if decision == "ad or capacity closed":
        return (
            bool(
                limit
                and (
                    limit.max_spend_usd == 0
                    or (
                        limit.remaining_capacity is not None
                        and limit.remaining_capacity * m.spend_usd * 100
                        < (m.qualifying_outcomes or 1)
                    )
                )
            )
            or r.budget_usd == 0
        )
    if decision.startswith("creative fails clearance"):
        rejected = [views[i] for i in m.delivery_ids if not views[i].eligible]
        failures = sorted({failure for view in rejected for failure in view.clearance_failures})
        suffix = f" ({', '.join(failures)})" if failures else ""
        return bool(rejected) and decision == "creative fails clearance" + suffix
    if decision == "budget or shared cap exhausted":
        if p.unallocated_budget_usd == 0:
            return True
        used = sum(Decimal(str(a.allocation_usd)) for a in p.allocations_json if a.scope == m.scope)
        if scope.max_spend_usd is not None and used >= Decimal(str(scope.max_spend_usd)):
            return True
        pair, cap = shared_limit(g)
        return (
            m.ad_variant_id in pair
            and sum(
                Decimal(str(a.allocation_usd))
                for a in p.allocations_json
                if a.ad_variant_id in pair
            )
            >= cap
        )
    minimum = re.search(r"at least (\d+) confirmed outcomes", r.question)
    return {
        "outside eligible scope": not scope.eligible or scope.case_id != r.case_id,
        "peer only": ad.ad_source == "peer",
        "scope closed": scope.max_spend_usd == 0,
        "secondary failed": m.secondary.meets_limit is False,
        "no measured yield": m.qualifying_outcomes == 0 or m.spend_usd == 0,
        "no positive objective value": m.primary.value is None or m.primary.value <= 0,
        "below evidence minimum": bool(
            minimum
            and m.qualifying_outcomes is not None
            and m.qualifying_outcomes < int(minimum[1])
        ),
        "live-mode check failed": "zero live-mode" in r.question
        and not all(
            any(
                y.delivery_id == i
                and y.metric == "live_mode_misrouting_rate"
                and y.numerator == 0
                and y.denominator
                and (not y.settles_on or y.settles_on <= r.as_of)
                for y in g.reviews
            )
            for i in m.delivery_ids
        ),
        "outside selected menu": "fixed booking options" in r.question,
        "indivisible option excluded": m.quote_usd is not None,
        "missing signed price": m.quote_usd is None
        and ("complete block" in r.question or "full-budget alternatives" in r.question),
        f"secondary {m.secondary.status.value}": m.secondary.meets_limit is None,
        f"outcomes {m.outcome_status.value}": m.qualifying_outcomes is None,
    }.get(decision, False)


def check_rationale(g: Graph, views: Mapping[str, InspectionView], p: Plan) -> list[str]:
    """Accept only supported report clauses, including all funded and held amounts."""
    r = g.request
    remainder = p.rationale

    def read(*alternatives: str) -> bool:
        nonlocal remainder
        for fact in sorted(alternatives, key=len, reverse=True):
            if remainder == fact or remainder.startswith(fact + " "):
                remainder = remainder[len(fact) :].lstrip()
                return True
        return False

    error = ["unsupported rationale"]
    metrics = p.decision_metrics_json
    funding = {(a.scope.scope_id, a.ad_variant_id): a.allocation_usd for a in p.allocations_json}
    funded = [m for m in metrics if m.decision == "funded"]
    if Counter((m.scope.scope_id, m.ad_variant_id) for m in funded) != Counter(funding.keys()):
        return error
    if any(
        m.scope.scope_id not in g.scopes
        or m.ad_variant_id not in g.ads
        or not m.delivery_ids
        or any(i not in g.deliveries for i in m.delivery_ids)
        or not supported_decision(g, views, m, p)
        for m in metrics
    ):
        return ["unsupported placement reason"]
    if not read(
        f"Rank {r.success_event} by {r.objective.value} with {r.secondary_metric} "
        f"{r.secondary_operator} {r.secondary_limit_pct:g}%."
    ):
        return error
    for m in funded:
        check = m.secondary
        amount = funding[m.scope.scope_id, m.ad_variant_id]
        review = f"{check.value}%" if check.value is not None else check.status.value
        if not read(
            f"{m.market} {m.ad_variant_id} ${amount:g} at {m.primary.value} {m.primary.unit} "
            f"({m.primary.status.value}), review {review}."
        ):
            return error
    perturbation = re.search(
        r"\bstress[- ]test\b[^.?!]*one additional (\w+) in the same cohort", r.question, re.I
    )
    if perturbation and len(funded) == 1:
        rows = [
            row
            for row in g.reviews
            if row.delivery_id in funded[0].delivery_ids and row.metric == r.secondary_metric
        ]
        if rows and all(row.numerator is not None and row.denominator for row in rows):
            revised = 1 + sum(row.numerator or 0 for row in rows)
            cohort = sum(row.denominator or 0 for row in rows)
            rate = Fraction(100 * revised, cohort)
            threshold = Fraction(str(r.secondary_limit_pct))
            pass_check = rate <= threshold if r.secondary_operator == "<=" else rate >= threshold
            consequence = (
                "within the release limit." if pass_check else "so release would fail the limit."
            )
            if not read(
                f"One additional {perturbation[1]} in the same reviewed cohort would be "
                f"{revised}/{cohort} ({round(float(rate), 4)}%), {consequence}"
            ):
                return error
    if funded and all(m.secondary.status == State.FORECAST for m in funded):
        bad = sum(m.secondary.numerator or 0 for m in funded)
        total = sum(m.secondary.denominator or 0 for m in funded)
        count = sum(m.projected_outcomes or 0 for m in funded)
        if not read(
            f"Combined forecast {count} orders, {bad}/{total} uninstalls "
            f"({divided(bad, total, 100)}%)."
        ):
            return error
    elif len(funded) > 1:
        count = sum(m.qualifying_outcomes or 0 for m in funded)
        spend = sum(Decimal(str(m.spend_usd)) for m in funded)
        if not read(
            f"Historical total ${float(spend):g} for {count}, ${divided(float(spend), count)} each."
        ):
            return error
        if (
            all(m.secondary.status == State.FINAL for m in funded)
            and len({m.secondary.window_days for m in funded}) == 1
        ):
            bad = sum(m.secondary.numerator or 0 for m in funded)
            total = sum(m.secondary.denominator or 0 for m in funded)
            if not read(f"Combined reviews {bad}/{total} ({divided(bad, total, 100)}%)."):
                return error
    if "shared cap" in r.question:
        pair, cap = shared_limit(g)
        if not pair or not read(
            f"Shared limit ${cap} across {', '.join(pair)}. Test awaits approval."
        ):
            return error
    if "only if the current cohort" in r.question and not read(
        "Retest only a measured zero. A pending count does not establish zero."
    ):
        return error
    if "signed seven-day" in r.question and not read(
        "Use the latest signed seven-day household counts. Rolling submissions include duplicates."
    ):
        return error
    if "breakdown" in r.question or "delivery-level" in r.question:
        varied = [
            key
            for key in ("region", "audience", "language", "channel", "device", "os", "age_band")
            if len({getattr(scope, key) for scope in g.scopes.values() if scope.eligible}) > 1
        ]
        if not read(
            f"Compare within {', '.join(varied) or 'the approved audience'} "
            "before attributing a difference to the creative."
        ):
            return error
    for m in metrics:
        check = m.secondary
        if check.worst_case_pct is not None and not read(
            f"{m.ad_variant_id} range {check.best_case_pct}–{check.worst_case_pct}%, tolerates "
            f"{check.tolerable_additional} more. Revisit on adjudication."
        ):
            return error
        if m.decision not in {
            "funded",
            "outside selected menu",
            "peer only",
            "outside eligible scope",
            "budget or shared cap exhausted",
        } and not read(f"{m.market} {m.ad_variant_id} — {m.decision}."):
            return error
        delivery = m.delivery_ids[0]
        if (
            delivery in re.findall(r"delivery_\d+", r.question)
            and funded
            and m.decision != "peer only"
        ):
            if "peer creative" in r.question and not read(
                f"{delivery} is a client extract. Peer art is cited separately."
            ):
                return error
            # Any eligible reference cohort is acceptable if the claim fits its records.
            supported = set().union(
                *(
                    benchmark_claims(g, base, m)
                    for base in metrics
                    if g.scopes[base.scope.scope_id].eligible
                )
            )
            if not read(*supported):
                return error
    due = {
        row.settles_on
        for row in [*g.outcomes, *g.reviews]
        if row.settles_on and row.settles_on > r.as_of
    }
    for day in sorted(due):
        timing = "before" if day <= r.decision_deadline else "after"
        if not read(f"Review {day} {timing} booking closes."):
            return error
    left = p.unallocated_budget_usd
    if not read(
        f"Hold ${left:g} until cleared evidence or capacity changes."
        if left
        else "No rollout balance."
    ):
        return error
    return error if remainder else []
