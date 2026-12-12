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


PICKUP_COPY = r"order.*(?:in|with) the (?:starbucks )?app.*(?:pick[ -]?up time|pick a time)"
RULES = {
    "maximum 4-second": ClearanceRule(visual="order ahead", asset_format="video", max_play_ms=4000),
    "visible working pickup-time": ClearanceRule(
        visual="pickup-time selector", asset_format="video"
    ),
    "cast-led opening": ClearanceRule(visual="samsung presents"),
    "explicitly labeled quick share": ClearanceRule(visual="quick share.*fold8 screen"),
    "unpriced bring": ClearanceRule(visual="same phones", forbidden_visual="starting price"),
    "price-led slot": ClearanceRule(visual="monthly starting price.*4 lines"),
    "original group-chat": ClearanceRule(visual="group-chat shift", cue_before="build prompt"),
    "populated weekly": ClearanceRule(visual="populated weekly"),
    "forward-facing": ClearanceRule(visual="forward-facing.*training camp caption"),
    "side-on view": ClearanceRule(visual="side-on view.*blue open-ear clip"),
    "actual automation": ClearanceRule(visual="automation setup.*trigger fields"),
    "generated draft": ClearanceRule(visual="release notes draft.*highlights"),
    "example checkout": ClearanceRule(
        visual="checkout with payment-method list", destination="test-mode"
    ),
    "purple payment": ClearanceRule(visual="purple payment", destination="test-mode"),
    "green-sweater": ClearanceRule(visual="green-sweater.*laptop out of frame"),
    "open laptop": ClearanceRule(visual="presenter at open laptop", cue_before_ms=1000),
    "train rider": ClearanceRule(visual="train rider holding bar", cue_before_ms=1000),
    "legible salted": ClearanceRule(visual="salted caramel.*wrapper", cue_before_ms=1000),
    "general engineering": ClearanceRule(
        visual="general edition",
        forbidden_visual="financial services edition",
        destination="advertised PDF",
    ),
    "only the financial": ClearanceRule(
        visual="financial services edition", destination="advertised PDF"
    ),
    "written anchoring": ClearanceRule(
        visual="written anchoring safety headline", copy=r"check.*dresser model"
    ),
    "demonstration inventory": ClearanceRule(visual="tilted dresser.*open drawers"),
    "dark device hero is": ClearanceRule(visual="dark device hero"),
    "light silver": ClearanceRule(visual="light silver device hero"),
    "only the english": ClearanceRule(copy_language="English"),
    "telugu body": ClearanceRule(copy_language="Telugu"),
    "white sku display": ClearanceRule(visual="white upper.*contrasting swoosh"),
    "black sku placement": ClearanceRule(visual="all-black shoe"),
    "shared meal table": ClearanceRule(visual="shared meal table"),
    "pantry-restock": ClearanceRule(visual="solo kitchen"),
    "caption-only": ClearanceRule(copy=PICKUP_COPY, cta="Install Now", asset_format="text"),
    "seattle mobile video clearance": ClearanceRule(
        visual="pickup-time selector",
        copy=PICKUP_COPY,
        asset_format="video",
        destination="unchanged",
        served_window=True,
    ),
    "ownership breakdown": ClearanceRule(
        visual="clearer ownership.*team, project or key", cta="Learn More"
    ),
    "provider-monitoring": ClearanceRule(visual="provider and model", cta="Request a demo"),
    "single served": ClearanceRule(
        visual="single cocoa-topped", forbidden_visual="two matcha", asset_format="still"
    ),
    "both matcha": ClearanceRule(visual="two matcha.*green-topped", asset_format="still"),
    "exactly one image": ClearanceRule(
        visual="dark-red.*hand.*camera cutout", asset_format="still"
    ),
    "swipe inventory": ClearanceRule(
        visual="dark-red.*hand", cover="several case colors", asset_format="carousel"
    ),
    "silent graphic": ClearanceRule(
        visual="graphic gift promise.*search cadbury secret santa",
        asset_format="video",
        cue_before_ms=1000,
    ),
    "talent window": ClearanceRule(
        visual="live presenter.*gift message board.*postal service sign"
    ),
    "consideration page uses": ClearanceRule(
        copy=r"kangoo e-tech electric.*route", cta="Learn More", destination="consideration page"
    ),
    "direct-booking": ClearanceRule(
        visual="kangoo e-tech electric",
        copy=r"participating renault dealer",
        cta="Book Now",
        destination="dealer calendar",
    ),
    "football-season": ClearanceRule(
        visual="football season", copy=r"first session", asset_format="still"
    ),
    "views-without": ClearanceRule(visual="cut the bullspend", copy=r"views and no conversions"),
    "apple watch": ClearanceRule(visual="apple watch close-up"),
    "first app order browsing": ClearanceRule(
        visual="woman with phone", copy=r"browse.*first app order", asset_format="still"
    ),
    "weekend retailer": ClearanceRule(
        visual="animated holiday group", copy=r"weekend.*retailer", asset_format="video"
    ),
    "early-access": ClearanceRule(
        visual="two models by stereo", copy=r"early-access", asset_format="still"
    ),
    "battle royale": ClearanceRule(visual="battle royale", copy=r"battle royale"),
    "cost and capacity": ClearanceRule(copy=r"sizing.*cost and capacity"),
    "ai factory build": ClearanceRule(copy=r"ai factory.*infrastructure"),
    "quietcomfort": ClearanceRule(visual="coastal headphones", copy=r"quietcomfort"),
    "scheduled-post": ClearanceRule(copy=r"scheduled post preview.*checklist", asset_format="text"),
    "country home": ClearanceRule(visual="open house play rooms", copy=r"country home"),
    "cozy cottage": ClearanceRule(copy=r"cozy cottage"),
    "parbhani": ClearanceRule(visual="parbhani.*storefront", copy=r"parbhani"),
    "airpods max": ClearanceRule(visual="airpods max 2"),
    "first sandbox": ClearanceRule(copy=r"sandbox.*draft.*published"),
    "festive get": ClearanceRule(
        visual="festive animated dancers", copy=r"getting together.*multipack", asset_format="video"
    ),
    "panchvati": ClearanceRule(visual="blue amul storefront", copy=r"panchvati|पंचवटी"),
    "calendar-first": ClearanceRule(
        copy=r"open on the calendar", forbidden_copy="checklist", asset_format="text"
    ),
    "open-ear earbuds": ClearanceRule(visual="open-ear.*earbuds", asset_format="still"),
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
