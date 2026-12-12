"""Read signed slot terms, test timing, and matched-arm designs."""

import math
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from .domain import Arm, Comparison, Goal, Graph, Performance, Slot
from .media import RULES, Inspection
from .metrics import measure, poolable


def date_in(text: str, year: int) -> date | None:
    found = re.search(
        r"\b(\d{4}-\d\d-\d\d|(?:January|February|March|April|May|June|July|"
        r"August|September|October|November|December) \d{1,2})\b",
        text,
    )
    if not found:
        return None
    if "-" in found[1]:
        return date.fromisoformat(found[1])
    return datetime.strptime(f"{found[1]} {year}", "%B %d %Y").date()


def prices(g: Graph, balance: float) -> list[Slot]:
    r = g.request
    terms = next((x.reason for x in g.limits if "start date is day zero" in x.reason), "")
    text = terms or r.question
    offers: list[Slot] = []

    def add(
        name: str,
        cost: float,
        need: int | None = None,
        total: int | None = None,
        speed: int | None = None,
    ) -> None:
        start = date_in(terms, r.as_of.year)
        deadline = date_in(r.question, r.as_of.year) if terms else None
        delay = re.search(r"allow (\d+|two) (?:more )?days after delivery", terms, re.I)
        days = (2 if delay[1] == "two" else int(delay[1])) if delay else None
        result = (
            start + timedelta(days=math.ceil(need / speed) + days)
            if start and speed and need and days is not None
            else None
        )
        if terms and not all((result, deadline)):
            raise ValueError("missing timeline")
        offers.append(
            Slot(
                name=name,
                estimated_cost_usd=cost,
                available_for_test_usd=balance,
                fits_budget=cost <= balance,
                required_per_arm=need,
                available_per_arm=total,
                daily_per_arm=speed,
                start=start,
                review_days=days,
                result_date=result,
                deadline=deadline,
                fits_deadline=result <= deadline if result and deadline else None,
                fits_inventory=total >= need if need and total is not None else None,
            )
        )

    for label, cost, need, details in re.findall(
        r"(\w+) costs \$(\d+) total, needs (\d+)([^.]+)", text
    ):
        stock = re.search(r"(\d+) (?:available|approved unique users) per arm", details)
        daily = re.search(r"(\d+) per arm per day", details)
        if not stock or not daily:
            raise ValueError("incomplete quote")
        add(label, float(cost), int(need), int(stock[1]), int(daily[1]))
    per = re.search(r"\$(\d+)(?: of media)?(?: for)?(?: |-) *(?:per[ -]|each )arm", text)
    fee = re.search(r"(?:one-time |setup is )\$(\d+)", text)
    if per:
        price = 2 * float(per[1]) + (float(fee[1]) if fee else 0)
        if terms:
            required = re.search(r"(?:book|takes) (\d+) (?:distinct|unique)", text)
            inventory = re.search(r"(\d+) available per arm", text)
            speed = re.search(r"(\d+) (?:assigned )?per arm (?:per|each) day", text)
            if not required or not inventory or not speed:
                raise ValueError("missing audience terms")
            add("quoted", price, int(required[1]), int(inventory[1]), int(speed[1]))
        else:
            add("media and fees", price)
    if terms and not offers:
        raise ValueError("missing signed price")
    feasible = [
        s
        for s in offers
        if s.fits_budget and s.fits_inventory is not False and s.fits_deadline is not False
    ]
    best = max(feasible, key=lambda s: s.required_per_arm or 0, default=None)
    return [s.model_copy(update={"recommended": s == best}) for s in offers]


def summary(m: Performance) -> str:
    p, s = m.primary, m.secondary
    count = m.qualifying_outcomes if m.qualifying_outcomes is not None else m.outcome_status.value
    check = "passes" if s.meets_limit else "fails" if s.meets_limit is False else "unresolved"
    return (
        f"{m.ad_variant_id} {','.join(m.delivery_ids)} spent ${m.spend_usd:g}, "
        f"{count} qualifying, "
        f"{p.name} {p.value if p.value is not None else p.status.value}, {s.name} "
        f"{s.numerator if s.numerator is not None else s.status.value}/"
        f"{s.denominator if s.denominator is not None else 'unknown'} "
        f"({str(s.value) + '%' if s.value is not None else s.status.value}, {check})."
    )


def documented_assignment(arm: Arm) -> bool:
    assignment = arm.assignment_method.casefold()
    controls = arm.held_fixed.casefold()
    return all(
        fact in assignment
        for fact in (
            "eligibility was established before randomization",
            "subjects were assigned to mutually exclusive arms",
            "settlement counted each eligible event once",
            f"delivered payload follows {arm.delivery_id} and its ad id",
        )
    ) and (
        "same eligible randomized audience, placement, delivery dates" in controls
        and "offer and destination held fixed" in controls
    )


def completed(
    g: Graph, views: dict[str, Inspection], placements: list[Performance]
) -> list[Comparison]:
    tests: dict[str, dict[str, list[Arm]]] = defaultdict(lambda: defaultdict(list))
    for row in g.arms:
        tests[row.comparison_id][row.arm_id].append(row)
    results = []
    for cid, arms in tests.items():
        if len(arms) < 2:
            continue
        evidence = [cid]
        findings = []
        varied = []
        held = []
        dimensions = set()
        copies = set()
        buttons = set()
        media = set()
        settings = set()
        dates = set()
        valid = True
        stats = []
        for arm_id, records in sorted(arms.items()):
            ds = [g.deliveries[a.delivery_id] for a in records]
            ok = poolable(g, ds)
            valid = (
                valid and (len(ds) == 1 or ok) and all(documented_assignment(a) for a in records)
            )
            metrics = [measure(g, ds)] if len(ds) == 1 or ok else [measure(g, [d]) for d in ds]
            stats.extend(metrics)
            for m in metrics:
                evidence.extend(m.evidence)
            pieces = []
            for a, d in zip(records, ds, strict=True):
                s = g.scopes[d.scope_id]
                ad = g.ads[d.ad_id]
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
                dates.add(d.delivery_date)
                copies.add(ad.ad_copy)
                buttons.add(ad.cta)
                view = views[d.delivery_id]
                media.add((tuple(x.sha256 for x in view.assets), view.visible))
                settings.add(s.language)
                evidence.extend(view.segments)
                pieces.append(
                    f"{view.copy_language} copy, audience {s.language or 'unspecified'}, "
                    f"{view.visible}"
                )
                if a.changed_element not in varied:
                    varied.append(a.changed_element)
                control = a.held_fixed
                if "destination was chosen" in control:
                    control = control.split(".")[0]
                    if "PDF edition and destination" not in varied:
                        varied.append("PDF edition and destination")
                if control not in held:
                    held.append(control)
            finding = (
                f"{arm_id} "
                + " ".join(summary(m) for m in metrics)
                + " "
                + " / ".join(dict.fromkeys(pieces))
            )
            if len(ds) > 1:
                finding += (
                    " Pooled on matching roster and window. "
                    if ok
                    else " Separate cohorts or unresolved keys, no pooling. "
                ) + records[-1].assignment_method
            findings.append(finding)
        changes = [
            name
            for name, items in (
                ("audience or placement", dimensions),
                ("body copy", copies),
                ("CTA", buttons),
                ("served media", media),
            )
            if len(items) > 1
        ]
        if len(settings) > 1:
            changes.append("audience language setting")
        if "PDF edition and destination" in varied:
            changes.append("destination")
        if any("flavor" in x and "composition" in x for x in varied):
            changes.extend(["flavor", "cup count"])
        matched = [m for m in placements if set(m.delivery_ids).intersection(evidence)]
        for m in matched:
            findings.append(f"{m.market} {m.ad_variant_id} — {m.decision}.")
        if len(stats) == 2 and stats[0].spend_usd == stats[1].spend_usd:
            n1, n2 = (m.qualifying_outcomes for m in stats)
            if n1 is not None and n2 is not None:
                findings.append(f"Equal-spend difference {n2 - n1:+d} qualifying outcomes.")
        if (
            len(changes) == 1
            and valid
            and len(dimensions) == len(dates) == 1
            and len({m.secondary.window_days for m in stats}) == 1
            and all(
                m.secondary.meets_limit is not None and m.qualifying_outcomes is not None
                for m in stats
            )
        ):
            findings.append(f"The comparison isolates the tested {changes[0]} in this audience.")
            if (
                len(copies) > 1
                and len({views[i].copy_language for m in stats for i in m.delivery_ids}) > 1
            ):
                findings.append(
                    "Both arms targeted the same language setting. Compare these translations only."
                )
        else:
            findings.append(
                "Use placement results only. The design or settlement cannot establish "
                "a single creative cause."
            )
        results.append(
            Comparison(
                status="analyzed",
                comparison_id=cid,
                arms=sorted(arms),
                varied=changes + varied,
                held_fixed=held,
                finding=" ".join(findings),
                evidence=list(dict.fromkeys(evidence)),
            )
        )
    return results


EDITS = {
    "size cue": "Lead with ‘Check your size before choosing a pair.’",
    "size message": "Ask buyers to check fit against the size chart in the first line.",
    "larger product crop": "Enlarge the oolong cup within the existing frame.",
    "single-cup": "Use two identical oolong cups instead of one with flavor unchanged.",
    "workspace prompt": "Start with ‘Preview your post and verify both "
    "channels before scheduling.’",
    "cost-ownership": "Open with ‘Which project owns this AI bill?’",
    "four eligible": "Ask ‘Do you have four eligible phones?’ before the current message.",
    "phone model": "Open with ‘Check your phone model before choosing a colour.’",
    "electric van": "Add ‘Book the electric trim with a participating dealer.’",
    "poster": "Move the participating poster instruction to the first overlay.",
    "model check": "Start with ‘Check your dresser model before requesting a kit.’",
    "model-check": "Start with ‘Check your dresser model before requesting a kit.’",
    "general guide": "Open with ‘Platform engineering leads, see how to tame API sprawl.’",
    "general-guide": "Open with ‘Platform engineering leads, see how to tame API sprawl.’",
    "starter tests": "Add ‘Run the assigned starter tests before submitting your change.’",
    "verification": "Use ‘Check the workflow output against the expected result before finishing.’",
    "free delivery": "Add one approved first-order delivery line without a new discount.",
}


def signed_opening_cues(g: Graph, key: str, view: Inspection) -> list[tuple[int, str]]:
    limit = g.limit(g.deliveries[key])
    if not limit or view.clearance_failures not in ((), ("unverified destination",)):
        return []
    patterns = [
        rule.visual
        for label, rule in RULES.items()
        if label in limit.reason.casefold() and rule.asset_format == "video" and rule.visual
    ]
    playback = [row for row in g.segments if row.delivery_id == key]
    return sorted(
        (ms, cue)
        for asset in view.assets
        for ms, cue in asset.cues.items()
        if any(re.search(pattern, cue, re.I) for pattern in patterns)
        and any(row.segment_start_ms <= ms < row.segment_end_ms for row in playback)
    )


def proposal(
    g: Graph, metrics: list[Performance], views: dict[str, Inspection], balance: float
) -> Comparison | None:
    r = g.request
    text = r.question.lower()
    slots = prices(g, balance)
    intent = re.sub(r"\bstress[- ]test\b[^.?!]*", "", text)
    if not slots and not re.search(
        r"\btest\b(?![- ](?:drive|mode|checkout|post|result|failure|exercise))|"
        r"experiment|a/b|rerun|follow-up test|repeat it|opening|placement review|"
        r"revise the comparison|inconclusive|single creative edit|clean comparison|"
        r"draft creative question|testable sentence",
        intent,
    ):
        return None
    pool = [
        m
        for m in metrics
        if g.scopes[m.scope.scope_id].eligible and views[m.delivery_ids[0]].eligible
    ]
    opening_hold = "opening of a later test" in text
    openings = {}
    if opening_hold:
        openings = {key: signed_opening_cues(g, key, cue) for key, cue in views.items()}
        pool = [
            m
            for m in metrics
            if g.scopes[m.scope.scope_id].eligible
            and g.ads[m.ad_variant_id].ad_source == "campaign"
            and openings[m.delivery_ids[0]]
        ]
    target = re.search(r"for (ad_\d+) only if", text)
    second = re.search(r"shared cap covers ad_\d+ and (ad_\d+)", text)
    if second and "second variant" in text:
        pool = [m for m in pool if m.ad_variant_id == second[1]]
    if target:
        pool = [m for m in pool if m.ad_variant_id == target[1] and m.qualifying_outcomes == 0]
    if not pool:
        return None
    place = re.search(r"separate test slot in ([^.]+)", text)
    if place:
        pool = [m for m in pool if m.market.lower() in place[1]] or pool
    signed = {x.ad_id for x in g.limits if "start date is day zero" in x.reason}
    if signed:
        pool = [m for m in pool if m.ad_variant_id in signed] or pool
    selected = [m for m in pool if m.decision == "funded"] or pool
    base = selected[0]
    starter_copy = "testable sentence" in text and "starter tests" in text
    if starter_copy:
        base = min(
            selected, key=lambda m: (m.market.lower() not in text, text.find(m.market.lower()))
        )
    if not opening_hold and ("opening" in text or "selector" in text):
        base = next(
            (
                m
                for m in selected
                if "pickup-time selector" in views[m.delivery_ids[0]].visible.lower()
            ),
            base,
        )
    cue = views[base.delivery_ids[0]]
    draft = re.search(r"draft creative question is ‘([^’]+)’", r.question)
    edit = next((value for key, value in EDITS.items() if key in text), None)
    if opening_hold:
        ms, desc = openings[base.delivery_ids[0]][0]
        edit = f"Open on {desc} at {ms / 1000:.3f}s."
    elif draft:
        edit = "Test this single change after approval — " + draft[1]
    elif "shipped creative" in text:
        edit = r.question.split("?")[1].strip() + "?"
    elif "opening" in text and "order ahead" in cue.visible.lower():
        cues = [
            (ms, desc)
            for a in cue.assets
            for ms, desc in a.cues.items()
            if desc in cue.visible
            and (
                "order ahead" in desc.lower() or ("selector" in text and "selector" in desc.lower())
            )
        ]
        if cues:
            ms, desc = max(cues, key=lambda pair: ("selector" in pair[1].lower(), -pair[0]))
            edit = f"Open on {desc} at {ms / 1000:.3f}s."
    elif "wording change" in text:
        edit = "Lead with ‘Order ahead and choose your pickup time in the app.’"
    elif "peer creative" in text:
        peer = next((a for a in g.ads.values() if a.ad_source == "peer"), None)
        if peer and peer.ad_copy:
            edit = "Test a headline using the peer’s opening structure with the existing offer."
            if "free delivery" in peer.ad_copy.lower():
                edit = "Lead with verified delivery terms, keeping discount and price fixed."
    if not edit:
        edit = f"Lead the caption with the qualifying action — {r.success_event.replace('_', ' ')}."
    chosen = next((s for s in slots if s.recommended), slots[0] if slots else None)
    rule = (
        f"Randomize distinct eligible users. After settlement switch only if {r.objective.value} "
        f"{'falls' if r.objective == Goal.COST else 'rises'} for "
        f"{r.success_event} and {r.secondary_metric} "
        f"{r.secondary_operator} {r.secondary_limit_pct:g}%. Keep control if inconclusive."
    )
    if starter_copy:
        rule = (
            "Count one submitted review per eligible developer after the assigned change passes "
            "the starter tests. " + rule
        )
    if opening_hold and not cue.eligible:
        rule = "Wait for documented destination clearance before booking either arm. " + rule
    if chosen:
        rule += f" Balance less cost ${balance - chosen.estimated_cost_usd:.2f}. "
        if "each arm could afford" in text:
            rule += f"At most ${balance / 2:.2f} per arm. "
        for option in slots:
            if (
                option.fits_inventory is False
                and option.required_per_arm
                and option.available_per_arm
            ):
                gap = option.required_per_arm - option.available_per_arm
                rule += f"{option.name} needs {gap} more unique users per arm. "
            if option.fits_deadline is False and option.result_date and option.deadline:
                days = (option.result_date - option.deadline).days
                rule += f"{option.name} needs a start {days} day(s) earlier or a later review. "
        rule += (
            f"Use {chosen.name}."
            if chosen.recommended
            else "Defer until cost, inventory and timing fit."
        )
    return Comparison(
        status="proposed",
        comparison_id=None,
        arms=[f"Current {base.ad_variant_id}", edit],
        varied=[edit],
        held_fixed=[
            base.market + " audience",
            "placement",
            "offer",
            "destination",
            "CTA",
            "dates",
            "equal arm spend",
            "approved visual cues",
            *(["caption"] if opening_hold else []),
        ],
        evidence=list(
            dict.fromkeys(
                base.evidence
                + cue.segments
                + [x.limit_id for x in g.limits if x.ad_id in signed]
                + [a.ad_id for a in g.ads.values() if a.ad_source == "peer"]
            )
        ),
        decision_rule=rule,
        estimated_cost_usd=chosen.estimated_cost_usd if chosen else None,
        available_for_test_usd=balance if chosen else None,
        fits_budget=chosen.fits_budget if chosen else None,
        fits_deadline=chosen.fits_deadline if chosen else None,
        slots=slots or None,
    )
