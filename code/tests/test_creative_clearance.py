from collections.abc import Iterator

import pytest

from backend.decision import allocate
from backend.domain import Delivery, Graph
from backend.media import ClearanceRule, CreativeEvidence, inspect
from backend.store import Store


@pytest.fixture(scope="module")
def archive() -> Iterator[Store]:
    db = Store()
    try:
        yield db
    finally:
        db.close()


def placement(db: Store, case_id: str, ad_id: str) -> tuple[Graph, Delivery]:
    graph = db.retrieve(db.cases[case_id], False)
    delivery = next(
        d
        for d in graph.deliveries.values()
        if d.ad_id == ad_id and graph.scopes[d.scope_id].eligible
    )
    return graph, delivery


def replace_ad(graph: Graph, delivery: Delivery, **updates: str | None) -> Graph:
    ad = graph.ads[delivery.ad_id].model_copy(update=updates)
    return graph.model_copy(update={"ads": graph.ads | {ad.ad_id: ad}})


@pytest.mark.parametrize(
    ("updates", "failures"),
    [
        ({"ad_copy": "Generic message. Install Now.", "cta": "Shop Now"}, {"ad copy", "CTA"}),
        ({"cta": None}, {"CTA"}),
        ({"cta": "Install Now or Shop Now"}, {"CTA"}),
        ({"ad_copy": None}, {"ad copy"}),
        ({"ad_copy": "Read the menu before ordering."}, {"ad copy"}),
        ({"cta": " install   now "}, set()),
    ],
)
def test_caption_only_booking_checks_copy_and_actual_cta(
    archive: Store, updates: dict[str, str | None], failures: set[str]
) -> None:
    graph, ad = placement(archive, "case_570", "ad_12")
    assert inspect(archive.root, graph, ad).eligible
    modified = replace_ad(graph, ad, **updates)
    views = {key: inspect(archive.root, modified, d) for key, d in modified.deliveries.items()}
    assert set(views[ad.delivery_id].clearance_failures) == failures
    metrics, bookings, balance = allocate(modified, views)
    if failures:
        assert bookings == []
        assert balance == 130
        decision = next(m for m in metrics if m.ad_variant_id == ad.ad_id).decision
        assert decision == f"creative fails clearance ({', '.join(sorted(failures))})"
    else:
        assert [(a.ad_variant_id, a.allocation_usd) for a in bookings] == [("ad_12", 130)]


def test_caption_only_placement_rejects_an_attachment(archive: Store) -> None:
    graph, ad = placement(archive, "case_570", "ad_12")
    video_path = next(a.media_path for a in graph.ads.values() if a.media_path)
    attached = replace_ad(graph, ad, media_path=video_path)
    view = inspect(archive.root, attached, ad)
    assert view.assets
    assert view.clearance_failures == ("asset format",)


def test_visual_claim_in_caption_cannot_replace_artwork(archive: Store) -> None:
    graph, ad = placement(archive, "case_454", "ad_215")
    assert inspect(archive.root, graph, ad).eligible
    dark = graph.ads["ad_214"].media_path
    modified = replace_ad(graph, ad, media_path=dark, ad_copy="Light silver device hero")
    view = inspect(archive.root, modified, ad)
    assert "Dark device hero" in view.visible
    assert view.clearance_failures == ("visual cue",)


def test_carousel_requires_the_specified_cover_and_later_card(archive: Store) -> None:
    graph = archive.retrieve(archive.cases["case_303"], False)
    delivery = next(
        d
        for d in graph.deliveries.values()
        if graph.scopes[d.scope_id].eligible and inspect(archive.root, graph, d).eligible
    )
    cards = graph.ads[delivery.ad_id].media_path.splitlines()
    assert len(cards) > 1
    reordered = replace_ad(graph, delivery, media_path="\n".join([*cards[1:], cards[0]]))
    assert inspect(archive.root, reordered, delivery).clearance_failures == ("carousel cover",)


def test_label_in_cta_cannot_establish_copy_language(archive: Store) -> None:
    graph, ad = placement(archive, "case_455", "ad_217")
    assert inspect(archive.root, graph, ad).eligible
    modified = replace_ad(graph, ad, ad_copy="See the offer in the app.", cta="తెలుగు")
    view = inspect(archive.root, modified, ad)
    assert view.copy_language == "English"
    assert view.clearance_failures == ("copy language",)


def test_both_request_and_signed_placement_rules_apply(archive: Store) -> None:
    graph, ad = placement(archive, "case_570", "ad_12")
    request = graph.request.model_copy(
        update={
            "question": graph.request.question
            + " Require the shipped creative to use only the English copy."
        }
    )
    modified = replace_ad(graph.model_copy(update={"request": request}), ad, cta="Shop Now")
    assert inspect(archive.root, modified, ad).clearance_failures == ("CTA",)


@pytest.mark.parametrize("held_fixed", [None, "The destination changed to live mode."])
def test_test_mode_destination_requires_delivery_evidence(
    archive: Store, held_fixed: str | None
) -> None:
    graph, ad = placement(archive, "case_376", "ad_205")
    assert inspect(archive.root, graph, ad).eligible
    arms = [a for a in graph.arms if a.delivery_id != ad.delivery_id]
    if held_fixed is not None:
        arms.extend(
            a.model_copy(update={"held_fixed": held_fixed})
            for a in graph.arms
            if a.delivery_id == ad.delivery_id
        )
    modified = graph.model_copy(update={"arms": arms})
    view = inspect(archive.root, modified, ad)
    assert "checkout with payment-method list" in view.visible
    assert view.clearance_failures == ("unverified destination",)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (None, None, ("playback timing",)),
        (0, 4001, ("playback timing",)),
        (0, 4000, ()),
        (0, 3000, ("visual cue",)),
    ],
)
def test_video_duration_and_visibility_are_separate(
    archive: Store, start: int | None, end: int | None, expected: tuple[str, ...]
) -> None:
    graph, ad = placement(archive, "case_249", "ad_192")
    original = next(s for s in graph.segments if s.delivery_id == ad.delivery_id)
    replacement = (
        []
        if start is None
        else [original.model_copy(update={"segment_start_ms": start, "segment_end_ms": end})]
    )
    modified = graph.model_copy(update={"segments": replacement})
    assert inspect(archive.root, modified, ad).clearance_failures == expected


def test_every_requirement_in_the_same_note_applies(archive: Store) -> None:
    graph, ad = placement(archive, "case_397", "ad_209")
    limit = graph.limit(ad)
    assert limit is not None
    replaced = limit.model_copy(
        update={"reason": limit.reason + " Show a visible working pickup-time selector."}
    )
    modified = graph.model_copy(update={"limits": [replaced]})
    assert inspect(archive.root, modified, ad).clearance_failures == ("visual cue",)


@pytest.mark.parametrize(("offset_ms", "passes"), [(999, True), (1000, False)])
def test_opening_cue_uses_served_window_start(archive: Store, offset_ms: int, passes: bool) -> None:
    graph, ad = placement(archive, "case_249", "ad_192")
    segment = next(s for s in graph.segments if s.delivery_id == ad.delivery_id)
    segment = segment.model_copy(update={"segment_start_ms": 2000, "segment_end_ms": 4000})
    evidence = CreativeEvidence(
        (".mp4",), ((1, 2000 + offset_ms, "Opening cue"),), (segment,), "", "", "unverified"
    )
    rule = ClearanceRule(visual="opening cue", cue_before_ms=1000)
    assert evidence.failures(rule) == (set() if passes else {"playback timing"})
