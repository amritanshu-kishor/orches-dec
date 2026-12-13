"""Regression cases discovered by evidence properties, never by hardcoded case ID."""

import asyncio
import csv
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from pydantic import ValidationError

from backend.agent import Agent, Trace, verify
from backend.api import create_app
from backend.decision import room
from backend.domain import Ad, Goal, Operator, State
from backend.metrics import measure, poolable, ratio
from backend.output import atomic, encode
from backend.provider import Choice, Config, Usage
from backend.store import DATA, Store, media, readonly
from backend.temporal import latest, status
from evaluation.checks import check, check_metrics
from evaluation.report import parse, usage_report


@pytest.fixture(scope="module")
def db() -> Iterator[Store]:
    store = Store()
    yield store
    store.close()


@pytest.fixture(scope="module")
def samples(db: Store) -> list[Trace]:
    return [Agent(db).run(r, "test") for r in db.samples.values()]


def test_invalid_request_and_model(db: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    r = next(iter(db.scored.values()))
    with pytest.raises(ValidationError):
        type(r).model_validate(r.model_dump() | {"budget_usd": -1})
    with pytest.raises(ValidationError):
        type(r).model_validate(r.model_dump() | {"decision_deadline": r.as_of - timedelta(days=1)})
    monkeypatch.setenv("CDA_PROVIDER", "chat")
    monkeypatch.delenv("CDA_API_KEY", raising=False)
    with pytest.raises(ValueError, match="CDA_API_KEY"):
        Config.load()
    with pytest.raises(ValidationError):
        Choice.model_validate({"cue": 1, "source_id": "fake"})


def test_read_only_and_parameterization(db: Store) -> None:
    with closing(readonly(DATA / "ads.sqlite")) as conn, pytest.raises(sqlite3.OperationalError):
        conn.execute("CREATE TABLE denied (id text)")
    assert not db.read(Ad, ["' OR 1=1 --"], next(iter(db.scored.values())))


@pytest.mark.parametrize(
    "path",
    [
        "../media/a.jpg",
        "media/../output.csv",
        "D:/media/x.jpg",
        "media/../../log.txt",
        "output.csv",
        "media/evil.jpg:secret",
        "media/absent.jpg",
    ],
)
def test_media_guard(samples: list[Trace], path: str) -> None:
    ad = next(iter(samples[0].evidence.ads.values()))
    with pytest.raises(ValueError):
        media(DATA, ad.model_copy(update={"media_path": path}))


def test_carousel(samples: list[Trace]) -> None:
    ad = next(a for t in samples for a in t.evidence.ads.values() if "\n" in a.media_path)
    assert len(media(DATA, ad)) == len(ad.media_path.splitlines()) > 1


def test_temporal_revisions(samples: list[Trace]) -> None:
    g = samples[0].evidence
    day = g.request.as_of
    x = g.outcomes[0]
    future = x.model_copy(update={"reported_on": day + timedelta(days=1), "count": 99})
    pending = x.model_copy(
        update={"reported_on": day, "settles_on": day + timedelta(days=1), "count": None}
    )
    old = x.model_copy(
        update={"reported_on": day - timedelta(days=1), "count": 0, "settles_on": None}
    )
    assert latest([future, old, pending], day, lambda z: (z.delivery_id, z.event)) == [pending]
    assert status(old, day) == State.FINAL and status(pending, day) == State.WAIT
    assert status(future, day) == status(None, day) == State.NONE
    assert ratio(0, 1) == 0 and ratio(1, 0) is None and ratio(None, 10) is None
    limit = g.limits[0]
    later = limit.model_copy(update={"effective_on": day + timedelta(days=1)})
    assert latest([later, limit], day, lambda z: (z.ad_id, z.scope_id)) == [limit]


def test_missing_and_partial(samples: list[Trace]) -> None:
    g = samples[0].evidence
    day = g.request.as_of
    review = g.reviews[0].model_copy(update={"numerator": 0, "denominator": 1, "settles_on": None})
    assert status(review, day, review.window_days + 1) == State.SHORT
    assert status(review.model_copy(update={"denominator": 0}), day) == State.NONE
    d = next(iter(g.deliveries.values()))
    m = measure(g.model_copy(update={"reviews": [], "outcomes": []}), [d])
    assert m.qualifying_outcomes is None and m.secondary.meets_limit is None
    assert m.outcome_status == State.NONE


@pytest.mark.parametrize(
    ("operator", "threshold", "numerator", "denominator", "allowed", "passes"),
    [
        (">=", 64.4, 160, 250, 161, False),
        (">=", 64.4, 161, 250, 161, True),
        (">=", 64.4, 162, 250, 161, True),
        (">=", 64.4, 1_609_999, 2_500_000, 1_610_000, False),
        (">=", 64.4, 1_610_001, 2_500_000, 1_610_000, True),
        ("<=", 18.4, 69, 375, 69, True),
        ("<=", 18.4, 70, 375, 69, False),
    ],
)
def test_decimal_secondary_threshold(
    samples: list[Trace],
    operator: Operator,
    threshold: float,
    numerator: int,
    denominator: int,
    allowed: int,
    passes: bool,
) -> None:
    graph = samples[0].evidence
    request = graph.request.model_copy(
        update={"secondary_operator": operator, "secondary_limit_pct": threshold}
    )
    review = next(r for r in graph.reviews if r.metric == request.secondary_metric)
    review = review.model_copy(
        update={"numerator": numerator, "denominator": denominator, "settles_on": None}
    )
    graph = graph.model_copy(update={"request": request, "reviews": [review]})
    metric = measure(graph, [graph.deliveries[review.delivery_id]])

    if denominator == 2_500_000:
        assert metric.secondary.value == 64.4  # Both sides round to the same displayed rate.
    assert metric.secondary.status == State.FINAL
    assert metric.secondary.meets_limit is passes
    assert metric.allowed_numerator == allowed
    errors: list[str] = []
    check_metrics(graph, metric, errors)
    assert not errors
    flipped = metric.model_copy(
        update={"secondary": metric.secondary.model_copy(update={"meets_limit": not passes})}
    )
    check_metrics(graph, flipped, errors)
    assert "review" in errors


def test_capacity_conversion(samples: list[Trace]) -> None:
    t = next(t for t in samples if t.evidence.limits and t.plan.allocations_json)
    m = next(x for x in t.plan.decision_metrics_json if x.decision == "funded")
    limit = t.evidence.limits[0].model_copy(
        update={
            "scope_id": m.scope.scope_id,
            "ad_id": m.ad_variant_id,
            "remaining_capacity": 1,
            "max_spend_usd": None,
        }
    )
    assert m.qualifying_outcomes
    assert (
        room(t.evidence.model_copy(update={"limits": [limit]}), m)
        == round(m.spend_usd * 100) // m.qualifying_outcomes
    )


def test_all_worked_metrics_and_bookings(samples: list[Trace]) -> None:
    with (DATA / "sample_output.csv").open(encoding="utf8", newline="") as f:
        worked = list(csv.DictReader(f))
    assert len(samples) == len(worked) == 37
    for t, row in zip(samples, worked, strict=True):
        p = t.plan
        assert row["case_id"] == p.case_id
        assert sorted(json.loads(row["allocations_json"]), key=str) == sorted(
            [x.model_dump() for x in p.allocations_json], key=str
        )
        assert float(row["unallocated_budget_usd"]) == p.unallocated_budget_usd
        for ref in json.loads(row["decision_metrics_json"]):
            actual = next(
                m
                for m in p.decision_metrics_json
                if m.ad_variant_id == ref["ad_variant_id"]
                and m.scope.scope_id == ref["scope"]["scope_id"]
            )
            if "qualifying_outcomes" in ref:
                assert actual.qualifying_outcomes == ref["qualifying_outcomes"]
            else:
                counts = [
                    x.count
                    for x in t.evidence.outcomes
                    if x.report_id in actual.evidence
                    and x.event == t.evidence.request.success_event
                    and x.stage == "outcome"
                ]
                assert counts and all(n is not None for n in counts)
                assert actual.qualifying_outcomes == sum(n for n in counts if n is not None)
            for key, mtr in (("primary", actual.primary), ("secondary", actual.secondary)):
                assert mtr.status == ref[key]["status"]
                expected = ref[key]["value"]
                if expected is None:
                    assert mtr.value is None
                else:
                    assert mtr.value == pytest.approx(expected, abs=0.0051)
            assert actual.secondary.meets_limit == ref["secondary"]["meets_limit"]
    assert {t.evidence.request.objective for t in samples} == set(Goal)


def test_signed_and_pooled(db: Store) -> None:
    verified = separate = 0
    for r in db.scored.values():
        if not any(
            key in r.question.lower()
            for key in (
                "assignment",
                "pilot",
                "eligibility audit",
                "treatment",
                "opening-line experiment",
                "returns review",
                "panchvati",
            )
        ):
            continue
        g = db.retrieve(r, False)
        for arm in {z.arm_id for z in g.arms}:
            ds = [g.deliveries[z.delivery_id] for z in g.arms if z.arm_id == arm]
            if len(ds) < 2:
                continue
            if poolable(g, ds):
                verified += 1
                result = measure(g, ds)
                single = [measure(g, [d]) for d in ds]
                assert result.qualifying_outcomes == sum(m.qualifying_outcomes or 0 for m in single)
                assert result.secondary.denominator == sum(
                    m.secondary.denominator or 0 for m in single
                )
            else:
                separate += 1
    assert verified and separate


@pytest.mark.parametrize(
    "phrase",
    [
        "fixed booking options",
        "worst-case",
        "signed seven-day",
        "complete block",
        "full-budget alternatives",
        "shared cap covers",
        "zero live-mode",
        "day zero",
        "signed test inventory",
        "shipped creative",
        "peer creative",
    ],
)
def test_scored_policies(db: Store, phrase: str) -> None:
    cases = [r for r in db.scored.values() if phrase in r.question]
    if phrase == "day zero":
        cases = [
            r for r in db.scored.values() if "January" in r.question or "December" in r.question
        ]
    assert cases
    for r in cases:
        t = Agent(db).run(r, "test")
        assert not check(db, r, t, t.plan)
        if phrase == "fixed booking options":
            assert sum(m.projected_outcomes or 0 for m in t.plan.decision_metrics_json) == (
                17 if "every funded market" in r.question else 20
            )
        if phrase == "worst-case":
            m = next(
                m for m in t.plan.decision_metrics_json if m.secondary.worst_case_pct is not None
            )
            assert m.secondary.status == State.SHORT
            assert (m.decision == "funded") == m.secondary.meets_limit
        if phrase == "shipped creative":
            assert len(t.plan.allocations_json) == 1
        if phrase == "peer creative":
            assert any(
                c.element == "peer inspiration" for c in t.plan.creative_recommendations_json
            )
        if phrase == "complete block":
            assert len(t.plan.allocations_json) <= 1


def test_contract(samples: list[Trace], tmp_path: Path) -> None:
    plans = [t.plan for t in samples]
    ids = [p.case_id for p in plans]
    data = encode(plans, ids)
    assert parse(data, ids) == plans
    assert b"\r" not in data
    with pytest.raises(ValueError):
        encode(plans, ids + ids)
    with pytest.raises(ValueError):
        parse(data.replace(b"case_id", b"unknown", 1), ids)
    with pytest.raises(ValueError):
        parse(data, ids[:-1])
    file = tmp_path / "plans.csv"
    atomic(file, data)
    assert file.read_bytes() == data


def test_independent_rejection(db: Store, samples: list[Trace]) -> None:
    t = samples[0]
    g, p = t.evidence, t.plan
    assert not check(db, g.request, t, p)
    bad = p.model_copy(
        update={"allocations_json": [], "unallocated_budget_usd": g.request.budget_usd}
    )
    assert "eligibility, caps or objective order" in check(
        db, g.request, t.model_copy(update={"plan": bad}), bad
    )
    metric = p.decision_metrics_json[0].model_copy(update={"qualifying_outcomes": 987654})
    bad = p.model_copy(update={"decision_metrics_json": [metric, *p.decision_metrics_json[1:]]})
    assert "qualifying count/status" in check(
        db, g.request, t.model_copy(update={"plan": bad}), bad
    )
    bad = p.model_copy(update={"evidence_refs_json": []})
    assert "citations" in check(db, g.request, t, bad)
    with pytest.raises(ValueError):
        verify(g, bad)
    changed = g.model_copy(update={"reviews": []})
    assert "source graph or cutoff" in check(
        db, g.request, t.model_copy(update={"evidence": changed}), p
    )
    assert "comparison coverage" in check(
        db, g.request, t, p.model_copy(update={"comparisons_json": []})
    )


def test_http(db: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CDA_PROVIDER", "local")
    r = next(iter(db.samples.values()))
    app = create_app(batch=True)

    async def probe() -> None:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://local"
            ) as client,
        ):
            assert (await client.get("/ready")).json()["ready"]
            assert (await client.get("/health")).status_code == 200
            assert (await client.get("/cases/" + r.case_id)).json()["question"] == r.question
            assert (await client.get("/campaigns/" + r.campaign_id)).json()[
                "campaign_id"
            ] == r.campaign_id
            assert (await client.post("/decisions", json={"case_id": "unknown"})).status_code == 404
            resp = await client.post(
                "/decisions", json={"case_id": r.case_id, "password": "redactme"}
            )
            assert resp.status_code == 422 and "redactme" not in resp.text
            resp = await client.post("/decisions", json={"case_id": r.case_id})
            assert (
                resp.status_code == 200
                and resp.json()["correlation_id"] == resp.headers["x-request-id"]
            )
            with patch.object(Agent, "run", side_effect=RuntimeError("redactme")):
                resp = await client.post("/decisions", json={"case_id": r.case_id})
                assert resp.status_code == 503 and "redactme" not in resp.text

    asyncio.run(probe())


def test_provider_boundary(samples: list[Trace]) -> None:
    from backend.provider import ChatVision, review_input

    t = samples[0]
    i = next(i for i, v in t.inspections.items() if v.assets)
    ad = t.evidence.ads[t.evidence.deliveries[i].ad_id]
    prompt = review_input(media(DATA, ad)[0], t.inspections[i], "test")
    config = Config.model_validate(
        dict(provider="chat", model="fixture", key="only-for-test", input_price=1, output_price=2)
    )
    assert "only-for-test" not in repr(config)

    def reply(index: int) -> httpx.Response:
        return httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.invalid"),
            json={
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                "choices": [{"message": {"content": json.dumps({"cue": index})}}],
            },
        )

    with patch.object(httpx.Client, "post", side_effect=[httpx.ConnectError("retry"), reply(0)]):
        u = ChatVision(config).review(prompt)
        assert u.calls == 2 and u.cost_usd == pytest.approx(20 / 1e6)
    with (
        patch.object(httpx.Client, "post", return_value=reply(len(prompt.observations))),
        pytest.raises(RuntimeError, match="vision review failed"),
    ):
        ChatVision(config).review(prompt)


def test_new_brief(db: Store) -> None:
    r = next(r for r in db.scored.values() if "new still-image" in r.question)
    t = Agent(db).run(r, "test")
    concept = next(c for c in t.plan.creative_recommendations_json if c.ad_variant_id is None)
    assert any(
        a.ad_id in concept.evidence and a.ad_source == "peer" for a in t.evidence.ads.values()
    )
    assert not check(db, r, t, t.plan)


def test_timing_and_roster(db: Store) -> None:
    slots = [
        s
        for r in db.scored.values()
        if "February" in r.question or "December" in r.question
        for c in Agent(db).run(r, "test").plan.comparisons_json
        for s in c.slots or []
    ]
    assert any(s.fits_budget and not s.fits_deadline and not s.recommended for s in slots)
    assert any(s.fits_deadline and not s.fits_inventory and not s.recommended for s in slots)
    assert any(s.recommended and s.fits_inventory and s.fits_deadline for s in slots)


def test_output_atomic_failure(tmp_path: Path) -> None:
    path = tmp_path / "previous.csv"
    path.write_bytes(b"previous")
    with (
        patch("backend.output.os.replace", side_effect=PermissionError),
        pytest.raises(PermissionError),
    ):
        atomic(path, b"partial")
    assert path.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [path]


def test_usage() -> None:
    u = Usage(
        provider="test",
        model="fixture",
        calls=2,
        input_tokens=30,
        output_tokens=20,
        cost_usd=None,
        cue=0,
    )
    report = usage_report([u], 2, "test")
    assert "50 | 25 | unavailable" in report

    mini = u.model_copy(update={"provider": "OpenAI", "model": "gpt-4o-mini"})
    estimate = usage_report([mini], 2, "test")
    assert "1.65e-05 | 8.25e-06" in estimate
    assert "estimated retrospectively" in estimate
    priced = mini.model_copy(update={"cost_usd": 0.25})
    assert "0.25 | 0.125" in usage_report([priced], 2, "test")
    missing = mini.model_copy(update={"input_tokens": None})
    assert "unavailable" in usage_report([missing], 2, "test")
