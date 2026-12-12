"""Revisions replace prior snapshots, including pending revisions."""

from collections.abc import Callable, Iterable
from datetime import date
from typing import TypeVar

from .domain import Limit, Outcome, Secondary, State

T = TypeVar("T", Outcome, Secondary, Limit)


def latest(items: Iterable[T], as_of: date, key: Callable[[T], tuple[str, ...]]) -> list[T]:
    selected: dict[tuple[str, ...], T] = {}
    ranks: dict[tuple[str, ...], tuple[date, date, str]] = {}
    for x in items:
        if x.reported_on > as_of:
            continue
        if isinstance(x, Limit):
            if x.effective_on > as_of:
                continue
            rank = (x.effective_on, x.reported_on, x.limit_id)
        else:
            rank = (x.reported_on, x.reported_on, x.report_id)
        k = key(x)
        if k not in ranks or rank > ranks[k]:
            ranks[k] = rank
            selected[k] = x
    return [selected[k] for k in sorted(selected)]


def status(x: Outcome | Secondary | None, as_of: date, days: int | None = None) -> State:
    if x is None or x.reported_on > as_of:
        return State.NONE
    value = x.count if isinstance(x, Outcome) else x.numerator
    if x.settles_on and x.settles_on > as_of:
        return State.WAIT if value is None else State.SHORT
    if value is None:
        return State.NONE
    if isinstance(x, Secondary):
        if not x.denominator:
            return State.NONE
        if days is not None and x.window_days < days:
            return State.SHORT
    return State.FINAL
