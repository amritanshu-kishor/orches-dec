"""Read trial and media-menu terms directly from the signed source text."""

import re
from datetime import date, datetime, timedelta
from itertools import product

from backend.domain import Graph, Request, Slot

Booking = tuple[str, str, int, int, int, int]


def booking_packages(request: Request) -> list[list[Booking]]:
    clauses = re.split(r"\.\s+", request.question)
    standalone: list[Booking] = []
    bundle: list[Booking] = []
    cohorts = {}
    for clause in clauses:
        if "qualifying orders from" in clause:
            offer = re.search(
                r"\$(\d+) on (ad_\d+) in ([\w -]+?) for (\d+) qualifying orders", clause
            )
            cohort = re.search(r"\b(\d+) installs with (\d+) expected uninstall", clause)
            if offer is None or cohort is None:
                raise ValueError("unreadable standalone booking")
            usd, ad, market, orders = offer.groups()
            standalone.append((market, ad, int(usd), int(orders), int(cohort[2]), int(cohort[1])))
        if clause.startswith("The bundle projects "):
            for bad, total, market in re.findall(
                r"(\d+)(?: uninstall)? from (\d+) ([\w -]+?) installs", clause
            ):
                if market in cohorts:
                    raise ValueError("duplicate bundle cohort")
                cohorts[market] = (int(bad), int(total))
    bundled = next((clause for clause in clauses if clause.startswith("Two-market bundle:")), "")
    for usd, market, ad, orders in re.findall(r"\$(\d+) on ([\w -]+?) (ad_\d+) for (\d+)", bundled):
        if market not in cohorts:
            raise ValueError("missing bundle cohort")
        bundle.append((market, ad, int(usd), int(orders), *cohorts[market]))
    if not standalone or not bundle or len(bundle) != len(cohorts):
        raise ValueError("incomplete fixed menu")
    if {entry[:2] for entry in bundle} != {entry[:2] for entry in standalone}:
        raise ValueError("bundle overlap does not match the standalone menu")
    choices = [
        [item for item, keep in zip(standalone, mask, strict=True) if keep]
        for mask in product((True, False), repeat=len(standalone))
        if any(mask)
    ]
    # The published menu considers standalone bookings before combinations, then the bundle.
    choices.sort(key=len)
    return [*choices, bundle]


def first_date(text: str, year: int) -> date:
    months = "January February March April May June July August September October November December"
    match = re.search(
        r"\b(?:\d{4}-\d{2}-\d{2}|(?:" + months.replace(" ", "|") + r") \d{1,2})\b", text
    )
    if not match:
        raise ValueError("missing signed test date")
    value = match[0]
    return (
        date.fromisoformat(value)
        if "-" in value
        else datetime.strptime(f"{value} {year}", "%B %d %Y").date()
    )


def quantity(text: str, pattern: str) -> int:
    match = re.search(pattern, text, re.I)
    if not match:
        raise ValueError("missing signed test quantity")
    value = match[1]
    return 2 if value.lower() == "two" else int(value)


def quoted_slots(graph: Graph, balance: float) -> list[Slot]:
    request = graph.request
    quotes = {limit.reason for limit in graph.limits if "start date is day zero" in limit.reason}
    if len(quotes) > 1:
        raise ValueError("conflicting signed test terms")
    signed = next(iter(quotes), "")
    text = signed or request.question
    slots = []
    for clause in re.split(r"\.\s+", text):
        total_quote = re.match(r"(\w+) costs \$(\d+) total\b", clause) if signed else None
        arm_price = None
        fee = 0
        for amount in re.finditer(r"\$(\d+)", clause):
            preceding, following = clause[: amount.start()], clause[amount.end() :]
            if re.match(r"(?: of media)?(?: for)?[ -]+(?:per[ -]arm|each arm)\b", following):
                arm_price = int(amount[1])
            elif re.search(r"(?:setup is|one-time) $", preceding):
                fee = int(amount[1])
        if total_quote:
            name = total_quote[1]
            cost = int(total_quote[2])
            need = quantity(clause, r"needs (\d+)")
            stock = quantity(clause, r"(\d+) (?:available|approved unique users) per arm")
            daily = quantity(clause, r"(\d+) per arm per day")
        elif arm_price is not None:
            name = "quoted" if signed else "media and fees"
            cost = 2 * arm_price + fee
            need, stock, daily = (None, None, None)
            if signed:
                need = quantity(signed, r"(\d+) (?:distinct|unique) eligible")
                stock = quantity(signed, r"(\d+) available per arm")
                daily = quantity(signed, r"(\d+) (?:assigned )?per arm (?:per|each) day")
        else:
            continue
        fields = {}
        if signed:
            if not need or stock is None or not daily:
                raise ValueError("invalid signed slot inventory")
            start, deadline = (
                first_date(source, request.as_of.year) for source in (signed, request.question)
            )
            lag = quantity(signed, r"allow (\d+|two) (?:more )?days after delivery")
            delivery_days = (need + daily - 1) // daily
            result = start + timedelta(days=delivery_days + lag)
            fields = dict(
                required_per_arm=need,
                available_per_arm=stock,
                daily_per_arm=daily,
                start=start,
                review_days=lag,
                result_date=result,
                deadline=deadline,
                fits_deadline=result <= deadline,
                fits_inventory=stock >= need,
            )
        slots.append(
            Slot.model_validate(
                dict(
                    name=name,
                    estimated_cost_usd=cost,
                    available_for_test_usd=balance,
                    fits_budget=cost <= balance,
                    **fields,
                )
            )
        )
    if signed and not slots:
        raise ValueError("unreadable signed test quote")
    valid = [
        i
        for i, slot in enumerate(slots)
        if slot.fits_budget and slot.fits_deadline is not False and slot.fits_inventory is not False
    ]
    best = max(valid, key=lambda i: slots[i].required_per_arm or 0, default=None)
    return [slot.model_copy(update={"recommended": i == best}) for i, slot in enumerate(slots)]
