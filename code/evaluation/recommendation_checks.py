"""Audit controlled experiment and creative prose against the archived case."""

import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from backend.domain import Arm, Comparison, Creative, Goal, Graph, Performance, Plan, State

from .claim_checks import benchmark_claims, divided, missing
from .media_evidence import CLEARANCE_RULES, InspectionView
from .source_terms import quoted_slots


@dataclass(frozen=True)
class ArmSummary:
    text: str
    spend: float
    outcomes: int | None
    limit_check: bool | None


def summary_from_metric(m: Performance) -> ArmSummary:
    check = m.secondary
    count = m.qualifying_outcomes if m.qualifying_outcomes is not None else m.outcome_status.value
    score = m.primary.value if m.primary.value is not None else m.primary.status.value
    num = check.numerator if check.numerator is not None else check.status.value
    den = check.denominator if check.denominator is not None else "unknown"
    rate = f"{check.value}%" if check.value is not None else check.status.value
    result = {True: "passes", False: "fails", None: "unresolved"}[check.meets_limit]
    text = (
        f"{m.ad_variant_id} {','.join(m.delivery_ids)} spent ${m.spend_usd:g}, {count} qualifying, "
        f"{m.primary.name} {score}, {check.name} {num}/{den} ({rate}, {result})."
    )
    return ArmSummary(text, m.spend_usd, m.qualifying_outcomes, check.meets_limit)


def delivery_summary(g: Graph, key: str) -> ArmSummary:
    """Recompute an unpooled arm delivery absent from the plan's placement rows."""
    r = g.request
    d = g.deliveries[key]
    outcome = next(
        (
            o
            for o in g.outcomes
            if o.delivery_id == key and o.event == r.success_event and o.stage == "outcome"
        ),
        None,
    )
    n = (
        outcome.count
        if outcome and (not outcome.settles_on or outcome.settles_on <= r.as_of)
        else None
    )
    count = n if n is not None else missing(outcome.settles_on if outcome else None, r.as_of)
    score: float | str | None
    if r.objective == Goal.MAX:
        score = float(n) if n is not None else None
    elif r.objective == Goal.NET:
        value = r.outcome_value_usd
        score = (
            round(n * (value - (r.incentive_cost_usd or 0)) - d.spend_usd, 4)
            if value is not None and n is not None
            else None
        )
    else:
        score = divided(d.spend_usd, n)
    if score is None:
        score = count if isinstance(count, str) else "unavailable"

    review = next(
        (s for s in g.reviews if s.delivery_id == key and s.metric == r.secondary_metric), None
    )
    den = review.denominator if review else None
    num = review.numerator if review else None
    state = missing(review.settles_on if review else None, r.as_of)
    result = None
    if review and num is not None and den:
        state = (
            "partial_window"
            if (review.settles_on and review.settles_on > r.as_of)
            or (r.secondary_metric.startswith("seven_day_") and review.window_days < 7)
            else "confirmed"
        )
        if state == "confirmed":
            rate = Fraction(100 * num, den)
            threshold = Fraction(str(r.secondary_limit_pct))
            result = rate <= threshold if r.secondary_operator == "<=" else rate >= threshold
    else:
        num = None
    rate_string = f"{divided(num, den, 100)}%" if num is not None else state
    rating = {True: "passes", False: "fails", None: "unresolved"}[result]
    return ArmSummary(
        f"{d.ad_id} {key} spent ${d.spend_usd:g}, {count} qualifying, {r.objective.value} {score}, "
        f"{r.secondary_metric} {num if num is not None else state}/"
        f"{den if den is not None else 'unknown'} ({rate_string}, {rating}).",
        d.spend_usd,
        n,
        result,
    )


HISTORICAL_CLAIM = re.compile(
    r"\b(?:caused|proved|proven|guarantees?|increased|improved|boosted|generated|"
    r"achieved|resulted in|led to|prevented|was shown to|"
    r"will (?:double|triple|increase|boost|reduce|prevent))\b|\d\s*%|[$£€]",
    re.I,
)


def has_disjoint_batches(g: Graph, ids: tuple[str, ...]) -> bool:
    if len(ids) < 2 or len(set(ids)) != len(ids):
        return False
    records = [record for record in g.arms if record.delivery_id in ids]
    if Counter(record.delivery_id for record in records) != Counter(ids):
        return False
    if len({(record.comparison_id, record.arm_id) for record in records}) != 1:
        return False
    if len({(g.deliveries[i].ad_id, g.deliveries[i].scope_id) for i in ids}) != 1:
        return False
    for record in records:
        note = record.assignment_method.casefold()
        reconciled = re.search(
            r"roster reconciliation found one eligible assignment per subject", note
        )
        preassigned = re.search(r"preassigned on the same roster, with disjoint subjects", note)
        deduplicated = re.search(
            r"assignment roster passed deduplication and no replacements joined it", note
        )
        if not ((reconciled and preassigned) or deduplicated):
            return False
    return True


def verifies_randomized_delivery(record: Arm) -> bool:
    assignment = record.assignment_method.casefold()
    controls = record.held_fixed.casefold()
    return bool(
        re.search(r"\beligibility was established before randomization\.", assignment)
        and re.search(
            r"\bsubjects were assigned to mutually exclusive arms; "
            r"the settlement counted each eligible event once\.",
            assignment,
        )
        and re.search(
            r"\bthe delivered payload follows "
            + re.escape(record.delivery_id)
            + r" and its ad id\.",
            assignment,
        )
        and re.search(r"\bsame eligible randomized audience, placement, delivery dates", controls)
        and re.search(r"\boffer and destination held fixed\.", controls)
    )


def audit_completed(
    g: Graph, views: Mapping[str, InspectionView], metrics: list[Performance], c: Comparison
) -> list[str]:
    groups: dict[str, list[Arm]] = defaultdict(list)
    for arm in g.arms:
        if arm.comparison_id == c.comparison_id:
            groups[arm.arm_id].append(arm)
    if len(groups) < 2 or sorted(groups) != c.arms or c.comparison_id not in c.evidence:
        return ["arm design"]

    # Placement rows are checked separately against the source reports by check_metrics.
    historical = {tuple(m.delivery_ids): m for m in metrics if m.secondary.status != State.FORECAST}
    facts = []
    quantified = []
    copies = set()
    ctas = set()
    media = set()
    dimensions = set()
    settings = set()
    languages = set()
    dates = set()
    channels = set()
    fixed = set()
    documented = set()
    assignment_supported = True
    pooled_or_single = True
    windows: set[int] = set()
    included: set[str] = set()
    for label, entries in sorted(groups.items()):
        ids = tuple(a.delivery_id for a in entries)
        if not set(ids) <= set(c.evidence) or included.intersection(ids):
            return ["arm evidence links"]
        included.update(ids)
        cited = set(c.evidence)
        measurements = {
            o.report_id
            for o in g.outcomes
            if o.delivery_id in ids and o.event == g.request.success_event and o.stage == "outcome"
        } | {
            s.report_id
            for s in g.reviews
            if s.delivery_id in ids and s.metric == g.request.secondary_metric
        }
        if not measurements <= cited:
            return ["arm evidence links"]
        assignment_supported &= all(verifies_randomized_delivery(a) for a in entries)
        windows.update(
            y.window_days
            for y in g.reviews
            if y.delivery_id in ids and y.metric == g.request.secondary_metric
        )
        combined = historical.get(ids)
        pooled = len(ids) > 1 and combined is not None and combined.qualifying_outcomes is not None
        if pooled:
            if (
                combined is None
                or combined.secondary.status != State.FINAL
                or not has_disjoint_batches(g, ids)
            ):
                return ["unsupported arm pooling"]
            arm_stats = [summary_from_metric(combined)]
        else:
            arm_stats = [
                summary_from_metric(historical[(i,)])
                if (i,) in historical
                else delivery_summary(g, i)
                for i in ids
            ]
        if len(ids) > 1 and not pooled:
            pooled_or_single = False
        quantified.extend(arm_stats)
        contexts = []
        for arm in entries:
            d = g.deliveries[arm.delivery_id]
            s = g.scopes[d.scope_id]
            ad = g.ads[d.ad_id]
            visual = views[d.delivery_id]
            if not {d.scope_id, d.ad_id, *visual.segments} <= cited:
                return ["arm evidence links"]
            copies.add(ad.ad_copy)
            ctas.add(ad.cta)
            media.add((tuple(a.sha256 for a in visual.assets), visual.visible))
            dimensions.add(
                (
                    s.country,
                    s.region,
                    s.platform,
                    s.channel,
                    s.audience,
                    s.language,
                    s.age_band,
                    s.device,
                    s.os,
                )
            )
            channels.add((s.country, s.device))
            dates.add(d.delivery_date)
            settings.add(s.language)
            languages.add(visual.copy_language)
            contexts.append(
                f"{visual.copy_language} copy, audience {s.language or 'unspecified'}, "
                f"{visual.visible}"
            )
            fixed.add(arm.held_fixed)
            documented.add(arm.changed_element)
        facts.append(
            f"{label} "
            + " ".join(a.text for a in arm_stats)
            + " "
            + " / ".join(dict.fromkeys(contexts))
        )
        if len(ids) > 1:
            reason = (
                "Pooled on matching roster and window."
                if pooled
                else "Separate cohorts or unresolved keys, no pooling."
            )
            facts[-1] += f" {reason} {entries[-1].assignment_method}"

    changes = [
        name
        for name, values in (
            ("audience or placement", dimensions),
            ("body copy", copies),
            ("CTA", ctas),
            ("served media", media),
        )
        if len(values) > 1
    ]
    if len(settings) > 1:
        changes.append("audience language setting")
    if any("destination was chosen" in line for line in fixed):
        fixed = {line.split(".")[0] if "destination was chosen" in line else line for line in fixed}
        documented.add("PDF edition and destination")
        changes.append("destination")
    if any("flavor" in el and "composition" in el for el in documented):
        changes.extend(("flavor", "cup count"))
    if len(c.varied) != len(set(c.varied)) or set(c.varied) != set(changes) | documented:
        return ["unsupported comparison changes"]
    if len(c.held_fixed) != len(fixed) or set(c.held_fixed) != fixed:
        return ["unsupported comparison controls"]

    for m in metrics:
        if included.intersection(m.delivery_ids):
            facts.append(f"{m.market} {m.ad_variant_id} — {m.decision}.")
    if len(quantified) == 2:
        a, b = quantified
        if a.spend == b.spend and a.outcomes is not None and b.outcomes is not None:
            facts.append(
                f"Equal-spend difference {b.outcomes - a.outcomes:+d} qualifying outcomes."
            )
    prefix = " ".join(facts) + " "
    finding = c.finding or ""
    if not finding.startswith(prefix):
        return ["unsupported comparison finding"]
    claim = finding[len(prefix) :]
    if (
        claim == "Use placement results only. The design or settlement "
        "cannot establish a single creative cause."
    ):
        return []
    can_isolate = (
        len(changes) == 1
        and len(dimensions) == len(channels) == len(dates) == len(windows) == 1
        and pooled_or_single
        and assignment_supported
        and all(a.outcomes is not None and a.limit_check is not None for a in quantified)
    )
    if can_isolate:
        isolation = f"The comparison isolates the tested {changes[0]} in this audience."
        if len(copies) > 1 and len(languages) > 1:
            isolation += (
                " Both arms targeted the same language setting. Compare these translations only."
            )
        if claim == isolation:
            return []
    return ["unsupported causal claim"]


def required_deliverables(g: Graph, p: Plan) -> list[str]:
    text = g.request.question.lower()
    follow_up = bool(
        re.search(
            r"\b(?:propose|draft|design|sketch|recommend)\b[^.?!]{0,120}\b"
            r"(?:test|experiment|comparison)\b|"
            r"\btestable sentence\b|\bwhat to test next\b|"
            r"\bwhat to bring into the opening of a later test\b|"
            r"\bsuggest one wording change if we test\b|\bwhat to change in a follow-up\b|"
            r"\bcan isolate the framing claim\b|\bhow would you test\b|"
            r"\btest the second variant later\b",
            text,
        )
    )
    conditional = re.search(
        r"for (ad_\d+) only if the current cohort has a settled count of zero", text
    )
    if conditional:
        follow_up = any(
            m.ad_variant_id == conditional[1]
            and m.outcome_status == State.FINAL
            and m.qualifying_outcomes == 0
            and g.scopes[m.scope.scope_id].eligible
            for m in p.decision_metrics_json
        )
    proposals = [c for c in p.comparisons_json if c.status == "proposed"]
    creative = follow_up or bool(
        re.search(
            r"\bwhat (?:exactly )?should (?:stay|remain|we keep)|\bwhat should the ad say|"
            r"\bcite the specific timestamp, image detail, or line of copy|"
            r"\bpull the actual copy|\bwhich cards should survive|\bwhat visual cue must survive|"
            r"\bwhat visual element should carry over|\bwhat exact cue belongs|\bpeer creative\b|"
            r"\bnew still-image ad\b",
            text,
        )
    )
    sensitivity_only = bool(
        re.search(
            r"\bstress[- ]test\b[^.?!]*one additional \w+ in the same cohort|"
            r"\btest whether (?:a second|one (?:more|additional))\b[^.?!]*"
            r"\bin(?:side)? the same reviewed (?:sample|cohort)\b",
            text,
        )
    )
    allowed_test = follow_up or bool(
        quoted_slots(g, p.unallocated_budget_usd)
        or re.search(
            r"\bnext (?:creative )?test\b|\bfollow-up\b|\brerun\b|"
            r"\ba/b (?:test|design|experiment)\b|\bdraft creative question\b|"
            r"\brevise the comparison\b|\bclean comparison\b|\binconclusive\b|"
            r"\bshipped creative\b|\bif we test\b|"
            r"\bopening[- ](?:shot|copy|line)?\s*(?:test|experiment)\b|"
            r"\bprice the\b[^.?!]{0,40}\bexperiment\b|\bwants a [^?!.]{0,30}\btest\b",
            text,
        )
    )
    issues = []
    if follow_up and not proposals:
        issues.append("missing requested follow-up test")
    if sensitivity_only and not follow_up and proposals:
        issues.append("sensitivity presented as experiment")
    if proposals and "no other asset changes are approved" in text:
        issues.append("unapproved creative change")
    elif proposals and not sensitivity_only and not allowed_test:
        issues.append("unjustified proposed experiment")
    if (
        follow_up
        and proposals
        and not any(
            test.arms[0] == f"Current {creative.ad_variant_id}"
            and creative.proposed_change.strip().endswith(test.arms[1])
            for creative in p.creative_recommendations_json
            for test in proposals
        )
    ):
        issues.append("missing requested creative edit")
    if creative and not p.creative_recommendations_json:
        issues.append("missing requested creative recommendation")
    return issues


def audit_served_creative(
    g: Graph, views: Mapping[str, InspectionView], p: Plan, c: Creative
) -> bool:
    for m in p.decision_metrics_json:
        key = m.delivery_ids[0]
        if m.ad_variant_id != c.ad_variant_id or key not in c.evidence:
            continue
        if not set(m.evidence) <= set(c.evidence):
            continue
        ad, view = g.ads[m.ad_variant_id], views[key]
        if not g.scopes[m.scope.scope_id].eligible:
            continue
        reference = (
            f"{m.market}. {view.visible}. Copy “{ad.ad_copy or 'absent'}” "
            f"CTA “{ad.cta or 'absent'}”."
        )
        if view.clearance:
            reference += f" Clearance check — {view.clearance}."
        segments = []
        for segment in g.segments:
            if (
                segment.delivery_id != key
                or not segment.playbacks_at_start
                or segment.cta_clicks is None
            ):
                continue
            if segment.segment_report_id not in c.evidence:
                return False
            rate = divided(segment.cta_clicks, segment.playbacks_at_start, 100)
            segments.append(
                f"{segment.segment_start_ms}–{segment.segment_end_ms} ms "
                f"{rate} CTA clicks per 100 starts"
            )
        if segments:
            reference += " " + " | ".join(segments)
        focused = {
            reference + " Focus — " + text
            for asset in view.assets
            for text in asset.cues.values()
            if text in view.visible
        }

        funded = m.decision == "funded"
        crop = bool(view.clearance and view.clearance.startswith("Display only") and view.eligible)
        if crop:
            action = (
                "Keep the caption and CTA, subject to the approved crop."
                if funded
                else "Hold for review."
            )
        elif funded:
            action = "Keep the served version."
        else:
            action = f"Hold this placement because of the following finding — {m.decision}."
        if view.clearance and view.eligible:
            action += f" Preserve the required cue ({view.clearance})."
        edits = {
            test.arms[1]
            for test in p.comparisons_json
            if test.status == "proposed"
            and test.arms[0] == f"Current {m.ad_variant_id}"
            and key in test.evidence
        }
        allowed = {f"{action} {edit}" for edit in edits} if edits else {action}
        if c.reference in focused | {reference} and c.proposed_change.strip() in allowed:
            return True
    return False


def audit_peer_creative(
    g: Graph, views: Mapping[str, InspectionView], p: Plan, c: Creative
) -> bool:
    cited = set(c.evidence)
    metrics = [m for m in p.decision_metrics_json if set(m.evidence) <= cited]
    for peer in (m for m in metrics if g.ads[m.ad_variant_id].ad_source == "peer"):
        ad = g.ads[peer.ad_variant_id]
        peer_view = views[peer.delivery_ids[0]].visible
        reference = f"{ad.brand} — {ad.ad_copy}. {peer_view}."
        for base in (m for m in metrics if m.decision == "funded"):
            if c.element == "peer inspiration" and c.ad_variant_id == base.ad_variant_id:
                opening = (
                    "Isolate an approved delivery line from the peer's bundled discount."
                    if "free delivery" in reference.lower()
                    else "Test the peer's opening format using the client's product, "
                    "existing offer and CTA."
                )
                if c.reference == reference and any(
                    c.proposed_change == opening + " " + claim
                    for claim in benchmark_claims(g, base, peer)
                ):
                    return True
            if c.element == "new still-image brief" and c.ad_variant_id is None:
                client_view = views[base.delivery_ids[0]].visible
                if (
                    c.reference != reference + " Client — " + client_view
                    or "loading bay" not in peer_view.lower()
                ):
                    continue
                # Draft headline and copy are prospective. The format rules keep them distinct
                # from purported results, pricing or promises about the currently served ad.
                draft = re.fullmatch(
                    rf"Show the (?P<product>[^.]+?) at a {re.escape(base.market)} loading bay "
                    r"with a fleet owner checking tomorrow’s route\. "
                    r"Borrow the work setting, omit the peer grant\. "
                    r"Headline ‘[^’]+’ Copy ‘[^’]+’ CTA ‘(?P<cta>[^’]+)’\. "
                    r"Naming the trim should help operators self-qualify before booking\. "
                    r"Test against the funded ad on attended drives and no-shows "
                    r"before rollout\.",
                    c.proposed_change,
                )
                active = g.ads[base.ad_variant_id]
                if (
                    draft
                    and draft["product"].casefold() in client_view.casefold()
                    and draft["cta"] == active.cta
                    and "attended" in g.request.success_event
                    and "no_show" in g.request.secondary_metric
                    and not HISTORICAL_CLAIM.search(c.proposed_change)
                ):
                    return True
    return False


def supports_opening_cue(g: Graph, key: str, ms: int, cue: str, evidence: set[str]) -> bool:
    limit = g.limit(g.deliveries[key])
    if not limit or limit.limit_id not in evidence:
        return False
    approved = any(
        label in limit.reason.casefold()
        and rule.asset_format == "video"
        and rule.visual
        and re.search(rule.visual, cue, re.I)
        for label, rule in CLEARANCE_RULES.items()
    )
    return approved and any(
        row.delivery_id == key
        and row.segment_report_id in evidence
        and row.segment_start_ms <= ms < row.segment_end_ms
        for row in g.segments
    )


def audit_proposed(
    g: Graph, views: Mapping[str, InspectionView], p: Plan, c: Comparison
) -> list[str]:
    r = g.request
    question = r.question.lower()
    opening = "what to bring into the opening of a later test" in question
    if len(c.arms) != 2 or c.varied != c.arms[1:] or c.finding is not None:
        return ["unsupported test design"]
    bases = [
        m
        for m in p.decision_metrics_json
        if c.arms[0] == f"Current {m.ad_variant_id}"
        and {m.ad_variant_id, m.scope.scope_id, m.delivery_ids[0]} <= set(c.evidence)
        and g.scopes[m.scope.scope_id].eligible
        and g.ads[m.ad_variant_id].ad_source == "campaign"
        and (
            views[m.delivery_ids[0]].eligible
            or (
                opening
                and views[m.delivery_ids[0]].clearance_failures == ("unverified destination",)
            )
        )
    ]
    if opening:
        funded = {(a.ad_variant_id, a.scope.scope_id) for a in p.allocations_json}
        bases = [
            m
            for m in bases
            if views[m.delivery_ids[0]].eligible
            or (m.ad_variant_id, m.scope.scope_id) not in funded
        ]
    control = {
        "placement",
        "offer",
        "destination",
        "CTA",
        "dates",
        "equal arm spend",
        "approved visual cues",
    }
    if opening:
        control.add("caption")
    if not any(Counter(c.held_fixed) == Counter(control | {m.market + " audience"}) for m in bases):
        return ["unsupported test control"]
    edit = c.arms[1]
    if HISTORICAL_CLAIM.search(edit):
        return ["unsupported test premise"]
    starter = "testable sentence" in question and "starter tests" in question
    if starter and not re.fullmatch(
        r"Add ‘Run the (?:assigned )?starter tests before submitting your (?:change|review)\.’",
        edit,
    ):
        return ["missing requested testable copy"]
    if (
        opening or "with a timestamp" in question or "give its timestamp" in question
    ) and not edit.startswith("Open on "):
        return ["missing requested test timestamp"]
    if edit.startswith("Open on "):
        if not any(
            edit == f"Open on {cue} at {ms / 1000:.3f}s."
            for m in bases
            for asset in views[m.delivery_ids[0]].assets
            for ms, cue in asset.cues.items()
            if cue in views[m.delivery_ids[0]].visible
            and (
                not opening or supports_opening_cue(g, m.delivery_ids[0], ms, cue, set(c.evidence))
            )
        ):
            return ["unsupported test cue"]
    elif edit.startswith("Test this single change after approval — "):
        phrase = edit.removeprefix("Test this single change after approval — ")
        if f"‘{phrase}’" not in r.question:
            return ["unsupported test premise"]
    elif edit.startswith("Lead the caption with the qualifying action — "):
        if (
            edit
            != f"Lead the caption with the qualifying action — {r.success_event.replace('_', ' ')}."
        ):
            return ["unsupported test premise"]
    elif not (
        edit in r.question
        or re.fullmatch(
            r"(?:Ask|Add|Use|Open with|Start with|Lead with) ‘[^’]+’"
            r"(?: before the current message\.)?|"
            r"(?:Enlarge|Use two|Lead with|Move|Test a headline|Ask buyers) [^.!?\d]+\.",
            edit,
        )
    ):
        return ["unsupported test premise"]

    direction = "falls" if r.objective == Goal.COST else "rises"
    rule = (
        f"Randomize distinct eligible users. After settlement switch only if {r.objective.value} "
        f"{direction} for {r.success_event} and {r.secondary_metric} {r.secondary_operator} "
        f"{r.secondary_limit_pct:g}%. Keep control if inconclusive."
    )
    if starter:
        rule = (
            "Count one submitted review per eligible developer after the assigned change passes "
            "the starter tests. " + rule
        )
    if opening and all(not views[m.delivery_ids[0]].eligible for m in bases):
        rule = "Wait for documented destination clearance before booking either arm. " + rule
    slots = c.slots or []
    if slots:
        selected = next((s for s in slots if s.recommended), slots[0])
        remaining = p.unallocated_budget_usd - selected.estimated_cost_usd
        rule += f" Balance less cost ${remaining:.2f}. "
        if "each arm could afford" in r.question.lower():
            rule += f"At most ${p.unallocated_budget_usd / 2:.2f} per arm. "
        for slot in slots:
            if slot.fits_inventory is False and slot.required_per_arm and slot.available_per_arm:
                shortfall = slot.required_per_arm - slot.available_per_arm
                rule += f"{slot.name} needs {shortfall} more unique users per arm. "
            if slot.fits_deadline is False and slot.result_date and slot.deadline:
                days = (slot.result_date - slot.deadline).days
                rule += f"{slot.name} needs a start {days} day(s) earlier or a later review. "
        rule += (
            f"Use {selected.name}."
            if selected.recommended
            else "Defer until cost, inventory and timing fit."
        )
    return [] if c.decision_rule == rule else ["unsupported switch rule"]
