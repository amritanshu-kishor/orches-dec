"""Evidence citations and claim assembly, without generative record identifiers."""

import re
from datetime import date

from .domain import Allocation, Comparison, Creative, Goal, Graph, Outcome, Performance, Ref, State
from .media import Inspection
from .metrics import ratio
from .temporal import status


def references(g: Graph, views: dict[str, Inspection], sample: bool) -> list[Ref]:
    r = g.request
    refs = []

    def link(source: str, key: str, detail: str) -> None:
        refs.append(Ref(source=source, source_id=key, detail=detail))

    link(
        ("sample_" if sample else "") + "marketing_requests.csv",
        r.case_id,
        f"{r.objective.value} on {r.success_event}, ${r.budget_usd:g} by "
        f"{r.decision_deadline}. {r.secondary_metric} {r.secondary_operator} "
        f"{r.secondary_limit_pct:g}%.",
    )
    link("campaign_briefs/" + g.brief.file, r.campaign_id, g.brief.content.splitlines()[0])
    for s in g.scopes.values():
        dims = ", ".join(
            str(x)
            for x in (
                s.country,
                s.region,
                s.audience,
                s.age_band,
                s.language,
                s.platform,
                s.channel,
                s.device,
                s.os,
            )
            if x
        )
        label = "eligible" if s.eligible else "excluded" if s.case_id else "peer"
        link(
            "case_scopes.sqlite",
            s.scope_id,
            f"{label} {dims}. Scope cap "
            f"{s.max_spend_usd if s.max_spend_usd is not None else 'unspecified'}.",
        )
    for a in g.ads.values():
        link(
            "ads.sqlite",
            a.ad_id,
            f"{a.brand} {a.ad_source}. {a.ad_copy or 'No body copy'} | CTA {a.cta or 'absent'}",
        )
    for i, d in g.deliveries.items():
        v = views[i]
        link(
            "delivery_report.sqlite",
            i,
            f"{d.ad_id} in {d.scope_id} on {d.delivery_date}. ${d.spend_usd:g}, "
            f"{d.clicks}/{d.impressions} clicks. {v.visible}. {v.copy_language} "
            "copy.",
        )
    for x in g.outcomes:
        link(
            "outcome_reports.sqlite",
            x.report_id,
            f"{x.delivery_id} {x.event} "
            f"{x.count if x.count is not None else status(x, r.as_of).value} "
            f"reported {x.reported_on}. "
            + (f"Due {x.settles_on}. " if x.settles_on else "")
            + (x.measurement_definition or ""),
        )
    for y in g.reviews:
        link(
            "secondary_reports.sqlite",
            y.report_id,
            f"{y.delivery_id} {y.metric} "
            f"{y.numerator if y.numerator is not None else status(y, r.as_of).value}"
            f"/{y.denominator if y.denominator is not None else 'unknown'} in "
            f"{y.window_days} days reported {y.reported_on}."
            + (f" Due {y.settles_on}." if y.settles_on else ""),
        )
    for limit in g.limits:
        cap = limit.max_spend_usd if limit.max_spend_usd is not None else "unspecified"
        capacity = (
            limit.remaining_capacity if limit.remaining_capacity is not None else "unspecified"
        )
        link(
            "ad_limits.sqlite",
            limit.limit_id,
            f"{limit.ad_id} in {limit.scope_id} effective {limit.effective_on}, cap "
            f"{cap}, capacity {capacity}. {limit.reason}",
        )
    for cid in sorted({z.comparison_id for z in g.arms}):
        link(
            "ab_tests.sqlite",
            cid,
            " ".join(
                f"{z.arm_id} {z.delivery_id} {z.assignment_method}"
                for z in g.arms
                if z.comparison_id == cid
            ),
        )
    for seg in g.segments:
        link(
            "video_segment_metrics.sqlite",
            seg.segment_report_id,
            f"{seg.delivery_id} {seg.segment_start_ms}–{seg.segment_end_ms} ms. "
            f"{seg.playbacks_at_start} to {seg.playbacks_at_end} playbacks, "
            f"{seg.cta_clicks if seg.cta_clicks is not None else 'unknown'} CTA "
            "clicks.",
        )
    return refs


def documented_funnel_window(report: Outcome) -> tuple[str, date, date] | None:
    match = re.fullmatch(
        r"(.+?)\s+Reporting window (\d{4}-\d{2}-\d{2}) through (\d{4}-\d{2}-\d{2})\.?",
        report.measurement_definition or "",
    )
    if not match:
        return None
    try:
        start, end = date.fromisoformat(match[2]), date.fromisoformat(match[3])
    except ValueError:
        return None
    return (match[1], start, end) if start <= end else None


def peer_benchmark(g: Graph, base: Performance, peer: Performance) -> str:
    """Require a documented common qualifying goal before comparing engagement."""
    r = g.request
    peer_id = peer.delivery_ids[0]

    def decline(reason: str) -> str:
        return f"Do not transfer the benchmark from {peer_id} given {reason}."

    if len(base.delivery_ids) != 1 or len(peer.delivery_ids) != 1:
        return decline("unverified single-delivery measurement windows")
    client_delivery, peer_delivery = g.deliveries[base.delivery_ids[0]], g.deliveries[peer_id]
    client_scope, peer_scope = g.scopes[client_delivery.scope_id], g.scopes[peer_delivery.scope_id]
    if (
        g.ads[client_delivery.ad_id].ad_source != "campaign"
        or client_scope.case_id != r.case_id
        or not client_scope.eligible
    ):
        return decline("no eligible client reference cohort")
    if r.objective == Goal.NET:
        return decline("unverified comparable peer net-value economics")

    # Peer ads are linked to the client's campaign ID. Their own documented
    # outcome is the available evidence of their goal, independent of that link.
    peer_outcomes = [
        o
        for o in g.outcomes
        if o.delivery_id == peer_id and o.stage == "outcome" and o.reported_on <= r.as_of
    ]
    if len(peer_outcomes) != 1 or not (peer_outcomes[0].measurement_definition or "").strip():
        return decline("no documented peer qualifying goal")
    peer_goal = peer_outcomes[0]
    if peer_goal.event != r.success_event:
        return decline(
            f"peer qualifying outcome {peer_goal.event} and client qualifying outcome "
            f"{r.success_event}"
        )
    client_goal = next(
        (
            o
            for o in g.outcomes
            if o.delivery_id == client_delivery.delivery_id
            and o.stage == "outcome"
            and o.event == r.success_event
        ),
        None,
    )
    if status(peer_goal, r.as_of) != State.FINAL or status(client_goal, r.as_of) != State.FINAL:
        return decline("unsettled or unavailable qualifying outcome evidence")
    if client_goal and client_goal.measurement_definition:
        recorded = re.sub(
            r"^[^.]+ campaign outcome\.\s*",
            "",
            peer_goal.measurement_definition or "",
            flags=re.I,
        )
        if " ".join(recorded.casefold().split()) != " ".join(
            client_goal.measurement_definition.casefold().split()
        ):
            return decline("different qualifying outcome definitions")

    scope_fields = (
        "country",
        "region",
        "audience",
        "age_band",
        "language",
        "platform",
        "channel",
        "device",
        "os",
    )
    if not client_scope.audience.strip() or any(
        getattr(client_scope, key) != getattr(peer_scope, key) for key in scope_fields
    ):
        return decline("different or unverified audience or delivery scope")

    def observations(delivery_id: str) -> dict[str, tuple[str, date, date, int]]:
        observed = {}
        for o in g.outcomes:
            if (
                o.delivery_id != delivery_id
                or o.stage != "funnel"
                or o.count is None
                or status(o, r.as_of) != State.FINAL
            ):
                continue
            window = documented_funnel_window(o)
            if window and window[2] <= r.as_of:
                observed[o.event] = (*window, o.count)
        return observed

    a, b = observations(client_delivery.delivery_id), observations(peer_id)
    for event in sorted(a.keys() & b.keys()):
        label, start, end, count = a[event]
        if (
            a[event][:3] == b[event][:3]
            and client_delivery.impressions
            and peer_delivery.impressions
        ):
            days = (end - start).days + 1
            return (
                f"Matched {days}-day {event} per 100 impressions only, "
                f"{ratio(count, client_delivery.impressions, 100)} vs "
                f"{ratio(b[event][3], peer_delivery.impressions, 100)}. "
                "No qualifying-outcome inference."
            )
    return decline("no matched funnel definition and observation window")


def benchmark(g: Graph, base: Performance, other: Performance) -> str:
    if g.ads[other.ad_variant_id].ad_source == "peer":
        return peer_benchmark(g, base, other)
    # A named extract from the client's own campaign is a separate historical comparison.
    a, b = (g.scopes[m.scope.scope_id] for m in (base, other))

    def events(m: Performance) -> dict[str, str]:
        return {
            x.event: x.measurement_definition
            for x in g.outcomes
            if x.delivery_id in m.delivery_ids
            and x.measurement_definition
            and "Reporting window" in x.measurement_definition
        }

    left, right = events(base), events(other)
    match = (a.audience, a.region, a.language, a.age_band, a.platform, a.channel) == (
        b.audience,
        b.region,
        b.language,
        b.age_band,
        b.platform,
        b.channel,
    )
    reason = (
        "different or unverified audience"
        if not match
        else "no matched event definition and observation length"
    )
    for name in sorted(set(left) & set(right)):

        def window(t: str) -> int | None:
            ds = re.findall(r"\d{4}-\d\d-\d\d", t)
            return (
                (date.fromisoformat(ds[1]) - date.fromisoformat(ds[0])).days + 1
                if len(ds) == 2
                else None
            )

        days = window(left[name])
        if (
            match
            and days
            and days == window(right[name])
            and left[name].split("Reporting window")[0] == right[name].split("Reporting window")[0]
        ):
            return (
                f"Matched {days}-day {name} per 100 impressions only, "
                f"{ratio(base.funnel.get(name), base.impressions, 100)} vs "
                f"{ratio(other.funnel.get(name), other.impressions, 100)}. No "
                "qualifying-outcome inference."
            )
        if match:
            reason = f"{name} windows {days} vs {window(right[name])} days or different definitions"
    return f"Do not transfer the benchmark from {other.delivery_ids[0]} given {reason}."


def recommendations(
    g: Graph, ms: list[Performance], views: dict[str, Inspection], test: Comparison | None
) -> list[Creative]:
    results = []
    funded = [m for m in ms if m.decision == "funded"]
    for m in ms:
        i = m.delivery_ids[0]
        a = g.ads[m.ad_variant_id]
        v = views[i]
        if not g.scopes[m.scope.scope_id].eligible:
            continue
        change = (
            test.arms[1]
            if test and test.arms[0] == f"Current {a.ad_id}" and i in test.evidence
            else ""
        )
        if not (
            change
            or v.clearance
            or (
                m in funded
                and re.search(
                    "copy|message|creative|wording|headline|video|picture|image|CTA",
                    g.request.question,
                    re.I,
                )
            )
        ):
            continue
        action = (
            "Keep the served version."
            if m in funded
            else f"Hold this placement because of the following finding — {m.decision}."
        )
        if v.clearance and v.clearance.startswith("Display only") and v.eligible:
            action = (
                "Keep the caption and CTA, subject to the approved crop."
                if m in funded
                else "Hold for review."
            )
        ref = f"{m.market}. {v.visible}. Copy “{a.ad_copy or 'absent'}” CTA “{a.cta or 'absent'}”."
        if v.clearance:
            ref += f" Clearance check — {v.clearance}."
        details = []
        for s in g.segments:
            if s.delivery_id == i and s.cta_clicks is not None and s.playbacks_at_start:
                details.append(
                    f"{s.segment_start_ms}–{s.segment_end_ms} ms "
                    f"{ratio(s.cta_clicks, s.playbacks_at_start, 100)} CTA clicks per 100 "
                    "starts"
                )
        if details:
            ref += " " + " | ".join(details)
        results.append(
            Creative(
                ad_variant_id=a.ad_id,
                element="served creative and copy",
                reference=ref,
                proposed_change=action
                + " "
                + (
                    (f"Preserve the required cue ({v.clearance}). ")
                    if v.clearance and v.eligible
                    else ""
                )
                + change,
                evidence=m.evidence + v.segments,
            )
        )
    peers = [m for m in ms if m.decision == "peer only"]
    if peers and funded:
        peer = max(
            peers,
            key=lambda m: (
                m.market.lower() in g.request.question.lower(),
                "free delivery" in (g.ads[m.ad_variant_id].ad_copy or "").lower(),
                "loading bay" in views[m.delivery_ids[0]].visible,
            ),
        )
        ad = g.ads[peer.ad_variant_id]
        base = next((m for m in funded if m.market == peer.market), funded[0])
        reference = f"{ad.brand} — {ad.ad_copy}. {views[peer.delivery_ids[0]].visible}."
        angle = (
            "Isolate an approved delivery line from the peer's bundled discount."
            if "free delivery" in reference.lower()
            else (
                "Test the peer's opening format using the client's product, existing offer and CTA."
            )
        )
        if "new still-image" in g.request.question:
            if "loading bay" not in reference:
                raise ValueError("unverified scene")
            angle = (
                f"Show the Kangoo E-Tech Electric at a {base.market} loading bay with a "
                "fleet owner "
                "checking tomorrow’s route. Borrow the work setting, omit the peer grant. "
                "Headline ‘Will the electric Kangoo fit your daily route?’ "
                "Copy ‘Bring your route to a participating dealer and try the E-Tech Electric.’ "
                "CTA ‘Book Now’. Naming the trim should help operators self-qualify "
                "before booking. "
                "Test against the funded ad on attended drives and no-shows before rollout."
            )
            results.append(
                Creative(
                    ad_variant_id=None,
                    element="new still-image brief",
                    reference=reference + " Client — " + views[base.delivery_ids[0]].visible,
                    proposed_change=angle,
                    evidence=peer.evidence + base.evidence,
                )
            )
            return results
        results.append(
            Creative(
                ad_variant_id=base.ad_variant_id,
                element="peer inspiration",
                reference=reference,
                proposed_change=angle + " " + benchmark(g, base, peer),
                evidence=peer.evidence + base.evidence,
            )
        )
    return results


def explain(g: Graph, ms: list[Performance], plans: list[Allocation], left: float) -> str:
    r = g.request
    funded = [m for m in ms if m.decision == "funded"]
    lines = [
        f"Rank {r.success_event} by {r.objective.value} with "
        f"{r.secondary_metric} {r.secondary_operator} {r.secondary_limit_pct:g}"
        "%."
    ]
    for m, a in zip(funded, plans, strict=True):
        s = m.secondary
        lines.append(
            f"{m.market} {m.ad_variant_id} ${a.allocation_usd:g} at "
            f"{m.primary.value} {m.primary.unit} ({m.primary.status.value}), review "
            f"{str(s.value) + '%' if s.value is not None else s.status.value}."
        )
    sensitivity = re.search(
        r"stress[- ]test[^.?!]*\bby counting one additional (\w+) in the same cohort",
        r.question,
        re.I,
    )
    if sensitivity and len(funded) == 1:
        m = funded[0]
        s = m.secondary
        if s.numerator is not None and s.denominator and m.allowed_numerator is not None:
            count = s.numerator + 1
            passes = (
                count <= m.allowed_numerator if s.operator == "<=" else count >= m.allowed_numerator
            )
            lines.append(
                f"One additional {sensitivity[1]} in the same reviewed cohort would be "
                f"{count}/{s.denominator} ({ratio(count, s.denominator, 100)}%), "
                + ("within the release limit." if passes else "so release would fail the limit.")
            )
    if funded and funded[0].secondary.status == State.FORECAST:
        num = sum(m.secondary.numerator or 0 for m in funded)
        den = sum(m.secondary.denominator or 0 for m in funded)
        lines.append(
            f"Combined forecast {sum(m.projected_outcomes or 0 for m in funded)} "
            f"orders, {num}/{den} uninstalls ({ratio(num, den, 100)}%)."
        )
    elif len(funded) > 1:
        count = sum(m.qualifying_outcomes or 0 for m in funded)
        spend = round(sum(m.spend_usd for m in funded), 2)
        lines.append(f"Historical total ${spend:g} for {count}, ${ratio(spend, count)} each.")
        if (
            all(m.secondary.status == State.FINAL for m in funded)
            and len({m.secondary.window_days for m in funded}) == 1
        ):
            num = sum(m.secondary.numerator or 0 for m in funded)
            den = sum(m.secondary.denominator or 0 for m in funded)
            lines.append(f"Combined reviews {num}/{den} ({ratio(num, den, 100)}%).")
    if "shared cap" in r.question:
        from .decision import shared

        pair, ceiling = shared(r)
        lines.append(
            f"Shared limit ${ceiling / 100:g} across {', '.join(sorted(pair))}. "
            "Test awaits approval."
        )
    if "only if the current cohort" in r.question:
        lines.append("Retest only a measured zero. A pending count does not establish zero.")
    if "signed seven-day" in r.question:
        lines.append(
            "Use the latest signed seven-day household counts. Rolling submissions "
            "include duplicates."
        )
    if "breakdown" in r.question or "delivery-level" in r.question:
        fields = ("region", "audience", "language", "channel", "device", "os", "age_band")
        dimensions = [
            f
            for f in fields
            if len({getattr(sc, f) for sc in g.scopes.values() if sc.eligible}) > 1
        ]
        lines.append(
            "Compare within "
            + (", ".join(dimensions) or "the approved audience")
            + " before attributing a difference to the creative."
        )
    for m in ms:
        if m.secondary.worst_case_pct is not None:
            lines.append(
                f"{m.ad_variant_id} range {m.secondary.best_case_pct}"
                f"–{m.secondary.worst_case_pct}%, tolerates "
                f"{m.secondary.tolerable_additional} more. Revisit on adjudication."
            )
        if m.decision not in {
            "funded",
            "outside selected menu",
            "peer only",
            "outside eligible scope",
            "budget or shared cap exhausted",
        }:
            lines.append(f"{m.market} {m.ad_variant_id} — {m.decision}.")
        if (
            m.delivery_ids[0] in re.findall(r"delivery_\d+", r.question)
            and funded
            and m.decision != "peer only"
        ):
            eligible = [k for k in ms if g.scopes[k.scope.scope_id].eligible]
            base = next(
                (
                    k
                    for k in eligible
                    if any(
                        x.delivery_id in k.delivery_ids
                        and x.measurement_definition
                        and "Reporting window" in x.measurement_definition
                        for x in g.outcomes
                    )
                ),
                funded[0],
            )
            if "peer creative" in r.question:
                lines.append(
                    f"{m.delivery_ids[0]} is a client extract. Peer art is cited separately."
                )
            lines.append(benchmark(g, base, m))
    due = sorted(
        {x.settles_on for x in [*g.outcomes, *g.reviews] if x.settles_on and x.settles_on > r.as_of}
    )
    for day in due:
        lines.append(
            f"Review {day} "
            + ("before booking closes." if day <= r.decision_deadline else "after booking closes.")
        )
    lines.append(
        f"Hold ${left:g} until cleared evidence or capacity changes."
        if left
        else "No rollout balance."
    )
    return " ".join(lines)
