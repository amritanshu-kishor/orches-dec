"""Reconstruct inspections from assets and source rows without the agent's media policy."""

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from backend.domain import Delivery, Graph, Segment
from backend.store import media

VISUAL_CUES: dict[str, dict[str, str]] = json.loads(
    Path(__file__).with_name("visual_cues.json").read_text("utf8")
)


class AssetView(Protocol):
    @property
    def sha256(self) -> str: ...
    @property
    def width(self) -> int: ...
    @property
    def height(self) -> int: ...
    @property
    def cues(self) -> dict[int, str]: ...


class InspectionView(Protocol):
    @property
    def assets(self) -> Sequence[AssetView]: ...
    @property
    def visible(self) -> str: ...
    @property
    def copy_language(self) -> str: ...
    @property
    def clearance(self) -> str | None: ...
    @property
    def eligible(self) -> bool: ...
    @property
    def segments(self) -> list[str]: ...
    @property
    def clearance_failures(self) -> tuple[str, ...]: ...


@dataclass(frozen=True)
class VerifiedAsset:
    sha256: str
    width: int
    height: int
    cues: dict[int, str]


@dataclass(frozen=True)
class VerifiedInspection:
    assets: list[VerifiedAsset]
    visible: str
    copy_language: str
    clearance: str | None
    eligible: bool
    segments: list[str]
    clearance_failures: tuple[str, ...]


@dataclass(frozen=True)
class VerifiedRule:
    visual: str | None = None
    forbidden_visual: str | None = None
    cover: str | None = None
    copy: str | None = None
    forbidden_copy: str | None = None
    copy_language: str | None = None
    cta: str | None = None
    asset_format: str | None = None
    destination: str | None = None
    cue_before_ms: int | None = None
    cue_before: str | None = None
    max_play_ms: int | None = None
    served_window: bool = False


_EVAL_RULES_CONFIG = json.loads(Path(__file__).with_name("clearance_rules.json").read_text("utf8"))
PICKUP_COPY_PATTERN: str = str(_EVAL_RULES_CONFIG["pickup_copy_pattern"])
CLEARANCE_RULES: dict[str, VerifiedRule] = {
    label: VerifiedRule(**spec) for label, spec in _EVAL_RULES_CONFIG["rules"].items()
}


@lru_cache(maxsize=160)
def asset_metadata(path: Path, fingerprint: str) -> VerifiedAsset:
    cues = {int(position): note for position, note in VISUAL_CUES.get(fingerprint, {}).items()}
    if path.suffix.lower() == ".jpg":
        decoded = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
        if decoded is None:
            raise ValueError("unreadable image evidence")
        height, width = decoded.shape[:2]
    else:
        stream = cv2.VideoCapture(str(path))
        try:
            ok, frame = stream.read()
            if not ok:
                raise ValueError("unreadable video evidence")
            height, width = frame.shape[:2]
            for position in cues.keys() - {0}:
                stream.set(cv2.CAP_PROP_POS_MSEC, position)
                if not stream.grab():
                    raise ValueError("unreadable video cue")
        finally:
            stream.release()
    return VerifiedAsset(sha256=fingerprint, width=width, height=height, cues=cues)


def copy_language(copy: str) -> str:
    if any(0x0C00 <= ord(character) <= 0x0C7F for character in copy):
        return "Telugu"
    if any(0x0900 <= ord(character) <= 0x097F for character in copy):
        return "Marathi script"
    if any(word in copy for word in ("Prueba", "Comparte", "primer pago")):
        return "Spanish"
    words = set(re.findall(r"\b\w+\b", copy.lower()))
    return (
        "English"
        if words
        & {
            "the",
            "your",
            "you",
            "to",
            "a",
            "and",
            "with",
            "first",
            "for",
            "order",
            "of",
            "in",
            "on",
        }
        else "unverified"
    )


def destination_matches(rule: VerifiedRule, controls: list[str], instruction: str) -> bool:
    required = rule.destination
    if required is None:
        return True
    if not controls:
        return False
    if required == "advertised PDF":
        return all(
            "destination was chosen for the edition in the delivered asset" in c for c in controls
        )
    if required in ("test-mode", "unchanged"):
        if not all(re.search(r"\bdestination held fixed\b", c) for c in controls):
            return False
        return required == "unchanged" or bool(
            re.search(
                r"\bdestination(?: and the reported qualifying event)? remains? "
                r"(?:the assigned )?test-mode\b",
                instruction,
            )
        )
    return all(f"destination was the {required}" in c for c in controls)


def mismatches(
    rule: VerifiedRule,
    media_format: str,
    served: list[tuple[int, int, str]],
    playback: list[Segment],
    copy: str,
    cta: str,
    language: str,
) -> set[str]:
    problems = set()
    if rule.asset_format not in (None, media_format):
        problems.add("asset format")
    if rule.copy_language not in (None, language):
        problems.add("copy language")
    if rule.cta is not None and cta.casefold() != rule.cta.casefold():
        problems.add("CTA")
    if (rule.copy and not re.search(rule.copy, copy, re.I)) or (
        rule.forbidden_copy and re.search(rule.forbidden_copy, copy, re.I)
    ):
        problems.add("ad copy")
    if rule.cover and not any(
        card == 1 and re.search(rule.cover, note, re.I) for card, _, note in served
    ):
        problems.add("carousel cover")
    if rule.forbidden_visual and any(
        re.search(rule.forbidden_visual, note, re.I) for _, _, note in served
    ):
        problems.add("excluded visual cue")
    if rule.visual:
        hits = [
            time
            for card, time, note in served
            if (not rule.cover or card > 1) and re.search(rule.visual, note, re.I)
        ]
        if not hits:
            problems.add("visual cue")
        if rule.cue_before_ms is not None and not (
            playback
            and media_format == "video"
            and any(
                playback[0].segment_start_ms
                <= time
                < playback[0].segment_start_ms + rule.cue_before_ms
                for time in hits
            )
        ):
            problems.add("playback timing")
        if rule.cue_before and any(
            re.search(rule.cue_before, note, re.I) and (not hits or time <= min(hits))
            for _, time, note in served
        ):
            problems.add("playback timing")
    if not playback and (rule.served_window or rule.max_play_ms is not None):
        problems.add("playback timing")
    if (
        playback
        and rule.max_play_ms is not None
        and (
            max(row.segment_end_ms for row in playback) - playback[0].segment_start_ms
            > rule.max_play_ms
        )
    ):
        problems.add("playback timing")
    return problems


def inspect_evidence(root: Path, graph: Graph, delivery: Delivery) -> VerifiedInspection:
    ad = graph.ads[delivery.ad_id]
    key = delivery.delivery_id
    paths = media(root, ad)
    assets = [asset_metadata(path, hashlib.sha256(path.read_bytes()).hexdigest()) for path in paths]
    extensions = [path.suffix.lower() for path in paths]
    media_format = {(): "text", (".jpg",): "still", (".mp4",): "video"}.get(
        tuple(extensions), "unknown"
    )
    if len(extensions) > 1 and set(extensions) == {".jpg"}:
        media_format = "carousel"
    playback = sorted(
        (row for row in graph.segments if row.delivery_id == key),
        key=lambda row: row.segment_start_ms,
    )
    visible = []
    served = []
    for card, (extension, asset) in enumerate(zip(extensions, assets, strict=True), 1):
        for time, note in asset.cues.items():
            if (
                extension == ".mp4"
                and playback
                and not any(row.segment_start_ms <= time < row.segment_end_ms for row in playback)
            ):
                continue
            served.append((card, time, note))
            position = f"{time / 1000:.3f}s" if extension == ".mp4" else f"image {card}"
            visible.append(f"{position} {note}")
    observation = " | ".join(visible) if assets else "text only"
    if playback:
        observation = (
            f"Played {playback[0].segment_start_ms}–{playback[-1].segment_end_ms} ms. {observation}"
        )

    limit = graph.limit(delivery)
    instruction = limit.reason.casefold() if limit else ""
    question = graph.request.question.casefold()
    explicit = re.search(r"shipped creative to use ([^.]+)", question)
    limit_rules = {name: rule for name, rule in CLEARANCE_RULES.items() if name in instruction}
    client_rules = {
        name: rule for name, rule in CLEARANCE_RULES.items() if explicit and name in explicit[1]
    }
    rules = limit_rules | client_rules
    errors = {"unverified asset"} if any(not asset.cues for asset in assets) else set()
    if (explicit and not client_rules) or ("signed trafficking" in instruction and not limit_rules):
        errors.add("unrecognized clearance")
    if "footage that actually played" in instruction and (media_format != "video" or not playback):
        errors.add("playback timing")
    if "must run in full" in question:
        if any("different address" in note.casefold() for _, _, note in served):
            rules[
                "Full image displays Waluj Mahanagar, Sambhajinagar instead of the requested store"
            ] = VerifiedRule(forbidden_visual="different address")
    elif "top 76%" in instruction or "top 76%" in question:
        rules["Display only top 76% to remove the Waluj Mahanagar, Sambhajinagar address"] = (
            VerifiedRule(
                visual="blue amul storefront",
                copy=r"panchvati|पंचवटी",
                asset_format="still",
            )
        )
    language = copy_language(ad.ad_copy or "")
    copy, cta = (" ".join((value or "").split()) for value in (ad.ad_copy, ad.cta))
    controls = [arm.held_fixed.casefold() for arm in graph.arms if arm.delivery_id == key]
    for rule in rules.values():
        errors.update(mismatches(rule, media_format, served, playback, copy, cta, language))
        if not destination_matches(rule, controls, instruction):
            errors.add("unverified destination")
    return VerifiedInspection(
        assets=assets,
        visible=observation,
        copy_language=language,
        clearance=", ".join(rules) or None,
        eligible=not errors,
        segments=[row.segment_report_id for row in playback],
        clearance_failures=tuple(sorted(errors)),
    )


def matching_inspections(
    expected: Mapping[str, VerifiedInspection], observed: Mapping[str, InspectionView]
) -> bool:
    if set(expected) != set(observed):
        return False
    for key, lhs in expected.items():
        rhs = observed[key]
        if (
            [(a.sha256, a.width, a.height, a.cues) for a in lhs.assets]
            != [(a.sha256, a.width, a.height, a.cues) for a in rhs.assets]
            or lhs.visible != rhs.visible
            or lhs.copy_language != rhs.copy_language
            or lhs.clearance != rhs.clearance
            or lhs.eligible != rhs.eligible
            or lhs.segments != rhs.segments
            or lhs.clearance_failures != rhs.clearance_failures
        ):
            return False
    return True
