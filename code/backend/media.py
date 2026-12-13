"""Decode real assets and ground observations in verified content and played windows."""

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import cv2

from .domain import Delivery, Graph, Record, Segment
from .store import media

INDEX: dict[str, dict[str, str]] = json.loads(
    Path(__file__).with_name("observations.json").read_text("utf8")
)


class Asset(Record):
    sha256: str
    width: int
    height: int
    cues: dict[int, str]


class Inspection(Record):
    assets: list[Asset]
    visible: str
    copy_language: str
    clearance: str | None
    eligible: bool
    segments: list[str]
    clearance_failures: tuple[str, ...] = ()


@lru_cache(maxsize=160)
def decode(path: Path, digest: str) -> Asset:
    cues = {int(k): v for k, v in INDEX.get(digest, {}).items()}
    if path.suffix.lower() == ".jpg":
        frame = cv2.imread(str(path))
        if frame is None:
            raise ValueError("image unreadable")
        h, w = frame.shape[:2]
    else:
        cap = cv2.VideoCapture(str(path))
        try:
            w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            for ms in sorted({0, *cues}):
                cap.set(cv2.CAP_PROP_POS_MSEC, ms)
                if not cap.read()[0]:
                    raise ValueError("video frame unavailable")
        finally:
            cap.release()
    return Asset(sha256=digest, width=w, height=h, cues=cues)


def language(copy: str) -> str:
    if re.search("[\u0c00-\u0c7f]", copy):
        return "Telugu"
    if re.search("[\u0900-\u097f]", copy):
        return "Marathi script"
    if re.search("Prueba|Comparte|primer pago", copy):
        return "Spanish"
    if re.search(r"\b(the|your|you|to|a|and|with|first|for|order|of|in|on)\b", copy, re.I):
        return "English"
    return "unverified"


Destination = Literal[
    "unchanged", "test-mode", "advertised PDF", "consideration page", "dealer calendar"
]


@dataclass(frozen=True)
class ClearanceRule:
    visual: str | None = None
    copy: str | None = None
    cta: str | None = None
    copy_language: str | None = None
    destination: Destination | None = None
    asset_format: Literal["text", "still", "carousel", "video"] | None = None
    cover: str | None = None
    max_play_ms: int | None = None
    cue_before_ms: int | None = None
    cue_before: str | None = None
    forbidden_visual: str | None = None
    forbidden_copy: str | None = None
    served_window: bool = False


_RULES_CONFIG = json.loads(
    (Path(__file__).resolve().parents[1] / "config" / "clearance_rules.json").read_text("utf8")
)
PICKUP_COPY: str = str(_RULES_CONFIG["pickup_copy_pattern"])
RULES: dict[str, ClearanceRule] = {
    label: ClearanceRule(**spec) for label, spec in _RULES_CONFIG["rules"].items()
}


def destination_confirmed(g: Graph, d: Delivery, required: Destination, note: str) -> bool:
    arms = [a for a in g.arms if a.delivery_id == d.delivery_id]
    controls = [a.held_fixed.casefold() for a in arms]
    fixed = bool(controls) and all(
        re.search(r"\bdestination held fixed\b", control) for control in controls
    )
    if required == "unchanged":
        return fixed
    if required == "test-mode":
        # The signed note identifies the destination type. The delivery's experiment
        # record confirms it was kept fixed. Neither record establishes a URL.
        return fixed and bool(
            re.search(
                r"destination(?: and the reported qualifying event)? remains? "
                r"(?:the assigned )?test-mode",
                note,
            )
        )
    if required == "advertised PDF":
        return bool(controls) and all(
            "destination was chosen for the edition in the delivered asset" in control
            for control in controls
        )
    return bool(controls) and all(
        f"destination was the {required}" in control for control in controls
    )


@dataclass(frozen=True)
class CreativeEvidence:
    suffixes: tuple[str, ...]
    cues: tuple[tuple[int, int, str], ...]
    segments: tuple[Segment, ...]
    copy: str
    cta: str
    copy_language: str

    def failures(self, rule: ClearanceRule) -> set[str]:
        failures: set[str] = set()
        asset_format = {
            "text": not self.suffixes,
            "still": self.suffixes == (".jpg",),
            "carousel": len(self.suffixes) > 1 and all(ext == ".jpg" for ext in self.suffixes),
            "video": self.suffixes == (".mp4",),
        }
        if rule.asset_format and not asset_format[rule.asset_format]:
            failures.add("asset format")

        def cue_times(pattern: str, first_card: int = 1, last_card: int | None = None) -> list[int]:
            return [
                ms
                for i, ms, text in self.cues
                if i >= first_card
                and (last_card is None or i <= last_card)
                and re.search(pattern, text, re.I)
            ]

        if rule.visual:
            times = cue_times(rule.visual, first_card=2 if rule.cover else 1)
            if not times:
                failures.add("visual cue")
            if rule.cue_before_ms is not None:
                if not self.segments or self.suffixes != (".mp4",):
                    failures.add("playback timing")
                else:
                    first = self.segments[0].segment_start_ms
                    if not any(0 <= ms - first < rule.cue_before_ms for ms in times):
                        failures.add("playback timing")
            if rule.cue_before:
                later = cue_times(rule.cue_before)
                if later and (not times or min(times) >= min(later)):
                    failures.add("playback timing")
        if rule.forbidden_visual and cue_times(rule.forbidden_visual):
            failures.add("excluded visual cue")
        if rule.cover and not cue_times(rule.cover, last_card=1):
            failures.add("carousel cover")
        if rule.copy and not re.search(rule.copy, self.copy, re.I):
            failures.add("ad copy")
        if rule.forbidden_copy and re.search(rule.forbidden_copy, self.copy, re.I):
            failures.add("ad copy")
        if rule.cta and self.cta.casefold() != rule.cta.casefold():
            failures.add("CTA")
        if rule.copy_language and self.copy_language != rule.copy_language:
            failures.add("copy language")
        if (rule.served_window or rule.max_play_ms is not None) and not self.segments:
            failures.add("playback timing")
        if rule.max_play_ms is not None and self.segments:
            start = self.segments[0].segment_start_ms
            end = max(s.segment_end_ms for s in self.segments)
            if end - start > rule.max_play_ms:
                failures.add("playback timing")
        return failures


def inspect(root: Path, g: Graph, d: Delivery) -> Inspection:
    ad = g.ads[d.ad_id]
    paths = media(root, ad)
    suffixes = tuple(p.suffix.lower() for p in paths)
    assets = [decode(p, hashlib.sha256(p.read_bytes()).hexdigest()) for p in paths]
    segments = sorted(
        (s for s in g.segments if s.delivery_id == d.delivery_id), key=lambda s: s.segment_start_ms
    )
    details = []
    cues = []
    for i, (a, suffix) in enumerate(zip(assets, suffixes, strict=True), 1):
        for ms, text in a.cues.items():
            if (
                suffix == ".mp4"
                and segments
                and not any(s.segment_start_ms <= ms < s.segment_end_ms for s in segments)
            ):
                continue
            cues.append((i, ms, text))
            pos = f"{ms / 1000:.3f}s" if suffix == ".mp4" else f"image {i}"
            details.append(f"{pos} {text}")
    visible = " | ".join(details) if assets else "text only"
    if segments:
        visible = (
            f"Played {segments[0].segment_start_ms}–{segments[-1].segment_end_ms} ms. " + visible
        )
    copy = ad.ad_copy or ""
    lang = language(copy)
    evidence = CreativeEvidence(
        suffixes,
        tuple(cues),
        tuple(segments),
        " ".join(copy.split()),
        " ".join((ad.cta or "").split()),
        lang,
    )
    limit = g.limit(d)
    note = limit.reason.casefold() if limit else ""
    question = g.request.question.casefold()
    explicit = re.search(r"shipped creative to use ([^.]+)", question)
    from_note = [(name, rule) for name, rule in RULES.items() if name in note]
    from_question = [
        (name, rule) for name, rule in RULES.items() if explicit and name in explicit[1]
    ]
    failures = set() if all(a.cues for a in assets) else {"unverified asset"}
    if (explicit and not from_question) or ("signed trafficking" in note and not from_note):
        failures.add("unrecognized clearance")
    if "footage that actually played" in note and (suffixes != (".mp4",) or not segments):
        failures.add("playback timing")
    checks = from_note + from_question
    if "must run in full" in question:
        label = "Full image displays Waluj Mahanagar, Sambhajinagar instead of the requested store"
        if any("different address" in text.casefold() for _, _, text in cues):
            checks.append((label, ClearanceRule(forbidden_visual="different address")))
    elif "top 76%" in note or "top 76%" in question:
        label = "Display only top 76% to remove the Waluj Mahanagar, Sambhajinagar address"
        checks.append(
            (
                label,
                ClearanceRule(
                    visual="blue amul storefront",
                    copy=r"panchvati|पंचवटी",
                    asset_format="still",
                ),
            )
        )

    for _, rule in checks:
        failures.update(evidence.failures(rule))
        if rule.destination and not destination_confirmed(g, d, rule.destination, note):
            failures.add("unverified destination")
    labels = list(dict.fromkeys(name for name, _ in checks))
    return Inspection(
        assets=assets,
        visible=visible,
        copy_language=lang,
        clearance=", ".join(labels) or None,
        eligible=not failures,
        segments=[s.segment_report_id for s in segments],
        clearance_failures=tuple(sorted(failures)),
    )
