"""Validated input records, evidence graph and public contracts."""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveFloat,
    model_validator,
)
from typing_extensions import Self

ID = Annotated[str, Field(pattern=r"^[\w-]+$", max_length=96)]
Operator = Literal["<=", ">="]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Goal(str, Enum):
    COST = "cost_per_outcome"
    MAX = "max_confirmed_outcomes"
    NET = "net_value"


class State(str, Enum):
    FINAL = "confirmed"
    WAIT = "pending"
    NONE = "unavailable"
    SHORT = "partial_window"
    FORECAST = "projected"


class Request(Record):
    case_id: ID
    campaign_id: ID
    question: str = Field(min_length=1)
    as_of: date
    decision_deadline: date
    budget_usd: NonNegativeFloat
    objective: Goal
    success_event: str
    outcome_value_usd: NonNegativeFloat | None
    incentive_cost_usd: NonNegativeFloat | None
    secondary_metric: str
    secondary_operator: Operator
    secondary_limit_pct: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if self.as_of > self.decision_deadline:
            raise ValueError("expired decision")
        return self


class Brief(Record):
    campaign_id: ID
    file: str
    content: str


class Ad(Record):
    ad_id: ID
    campaign_id: ID
    ad_copy: str | None
    cta: str | None
    media_path: str
    ad_source: Literal["campaign", "peer"]
    brand: str


class Scope(Record):
    scope_id: ID
    case_id: ID | None
    country: str
    region: str | None
    audience: str
    platform: str
    channel: str
    device: str | None
    os: str | None
    language: str | None
    age_band: str | None
    eligible: bool | None
    max_spend_usd: NonNegativeFloat | None


class Delivery(Record):
    delivery_id: ID
    scope_id: ID
    delivery_date: date
    ad_id: ID
    impressions: NonNegativeInt
    clicks: NonNegativeInt
    interactions: NonNegativeInt | None
    video_starts: NonNegativeInt | None
    spend_usd: NonNegativeFloat


class Report(Record):
    delivery_id: ID
    reported_on: date


class Snapshot(Report):
    report_id: ID
    settles_on: date | None


class Outcome(Snapshot):
    event: str
    stage: Literal["funnel", "outcome"]
    count: NonNegativeInt | None
    measurement_definition: str | None


class Secondary(Snapshot):
    metric: str
    numerator: NonNegativeInt | None
    denominator: NonNegativeInt | None
    window_days: NonNegativeInt

    @model_validator(mode="after")
    def check_counts(self) -> Self:
        if self.numerator is not None and (
            self.denominator is None or self.numerator > self.denominator
        ):
            raise ValueError("invalid review counts")
        return self


class Limit(Record):
    limit_id: ID
    scope_id: ID
    ad_id: ID
    max_spend_usd: NonNegativeFloat | None
    remaining_capacity: NonNegativeInt | None
    effective_on: date
    reported_on: date
    reason: str


class Arm(Report):
    comparison_id: ID
    arm_id: ID
    assignment_method: str
    changed_element: str
    held_fixed: str


class Segment(Report):
    segment_report_id: ID
    segment_start_ms: NonNegativeInt
    segment_end_ms: NonNegativeInt
    playbacks_at_start: NonNegativeInt
    playbacks_at_end: NonNegativeInt
    cta_clicks: NonNegativeInt | None

    @model_validator(mode="after")
    def check_range(self) -> Self:
        if (
            self.segment_start_ms >= self.segment_end_ms
            or self.playbacks_at_end > self.playbacks_at_start
        ):
            raise ValueError("invalid playback window")
        return self


class Graph(Record):
    request: Request
    brief: Brief
    scopes: dict[str, Scope]
    ads: dict[str, Ad]
    deliveries: dict[str, Delivery]
    outcomes: list[Outcome]
    reviews: list[Secondary]
    limits: list[Limit]
    arms: list[Arm]
    segments: list[Segment]

    def limit(self, d: Delivery) -> Limit | None:
        return next(
            (x for x in self.limits if (x.scope_id, x.ad_id) == (d.scope_id, d.ad_id)), None
        )


class Ref(Record):
    source_id: str
    detail: str = Field(min_length=1)
    source: str


class Location(Record):
    scope_id: ID


class Placement(Record):
    ad_variant_id: ID
    scope: Location


class Allocation(Placement):
    allocation_usd: PositiveFloat


class Metric(Record):
    name: str
    value: float | None
    unit: Literal["USD", "percent", "count"]
    status: State


class Check(Metric):
    operator: Operator
    limit: float
    meets_limit: bool | None
    numerator: int | None
    denominator: int | None
    window_days: int | None
    best_case_pct: float | None = None
    worst_case_pct: float | None = None
    tolerable_additional: int | None = None


class Performance(Placement):
    delivery_ids: list[str]
    spend_usd: float
    qualifying_outcomes: int | None
    outcome_status: State
    primary: Metric
    secondary: Check
    impressions: int
    clicks: int
    interactions: int | None
    ctr_pct: float | None
    engagement_pct: float | None
    video_starts: int | None
    funnel: dict[str, int | None]
    conversion_pct: dict[str, float | None]
    cost_per_outcome: float | None
    outcomes_per_100_usd: float | None
    contribution_per_unit: float | None
    incentive_cost_usd: float | None = Field(default=None, exclude_if=lambda v: v is None)
    net_contribution_per_unit: float | None = Field(default=None, exclude_if=lambda v: v is None)
    net_per_dollar: float | None
    projected_outcomes: int | None
    quote_usd: float | None
    evidence: list[str]
    review_margin_pp: float | None
    adverse_event_rate_pct: float | None
    allowed_numerator: int | None
    market: str
    decision: str = ""
    available_usd: float = 0


class Creative(Record):
    ad_variant_id: ID | None
    element: str
    proposed_change: str
    reference: str
    evidence: list[str]


class Slot(Record):
    name: str
    estimated_cost_usd: float
    available_for_test_usd: float
    fits_budget: bool
    required_per_arm: int | None = None
    available_per_arm: int | None = None
    daily_per_arm: int | None = None
    fits_inventory: bool | None = None
    start: date | None = None
    review_days: int | None = None
    result_date: date | None = None
    deadline: date | None = None
    fits_deadline: bool | None = None
    recommended: bool = False


class Comparison(Record):
    status: Literal["analyzed", "proposed"]
    comparison_id: ID | None
    arms: list[str] = Field(min_length=2)
    varied: list[str] = Field(min_length=1)
    held_fixed: list[str] = Field(min_length=1)
    finding: str | None = None
    decision_rule: str | None = None
    estimated_cost_usd: float | None = None
    available_for_test_usd: float | None = None
    fits_budget: bool | None = None
    fits_deadline: bool | None = None
    slots: list[Slot] | None = None
    evidence: list[str]

    @model_validator(mode="after")
    def contract(self) -> Self:
        if self.status == "analyzed":
            if not self.comparison_id or not self.finding:
                raise ValueError("incomplete finding")
        elif self.comparison_id is not None or not self.decision_rule:
            raise ValueError("incomplete test")
        return self


class Plan(Record):
    case_id: ID
    allocations_json: list[Allocation]
    unallocated_budget_usd: NonNegativeFloat
    decision_metrics_json: list[Performance]
    creative_recommendations_json: list[Creative]
    comparisons_json: list[Comparison]
    evidence_refs_json: list[Ref]
    rationale: str = Field(min_length=1)
