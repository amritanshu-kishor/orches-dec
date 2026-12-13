"""Scoped read tools. Each worker owns and closes its SQLite connection."""

from __future__ import annotations

import csv
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import TypeVar

from .domain import (
    Ad,
    Arm,
    Brief,
    Delivery,
    Graph,
    Limit,
    Outcome,
    Record,
    Request,
    Scope,
    Secondary,
    Segment,
)
from .settings import get_settings
from .temporal import latest

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dataset"
TABLES: dict[type[Record], tuple[str, str, str | None]] = {
    Ad: ("ads", "campaign_id", None),
    Scope: ("case_scopes", "case_id", None),
    Delivery: ("delivery_report", "scope_id", "delivery_date"),
    Outcome: ("outcome_reports", "delivery_id", "reported_on"),
    Secondary: ("secondary_reports", "delivery_id", "reported_on"),
    Arm: ("ab_tests", "delivery_id", "reported_on"),
    Segment: ("video_segment_metrics", "delivery_id", "reported_on"),
    Limit: ("ad_limits", "scope_id", "reported_on"),
}
T = TypeVar("T", bound=Record)


def readonly(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(
        path.resolve(strict=True).as_uri() + "?mode=ro",
        uri=True,
        timeout=get_settings().sqlite_timeout_seconds,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA trusted_schema=OFF")
    return conn


def media(root: Path, ad: Ad) -> list[Path]:
    base = (root / "media").resolve(strict=True)
    if base.parent != root.resolve():
        raise ValueError("invalid media root")
    paths = []
    for name in ad.media_path.splitlines():
        name = name.strip()
        if not name:
            continue
        if ":" in name or "\\" in name or ".." in name.split("/") or not name.startswith("media/"):
            raise ValueError("unsafe asset path")
        p = (root / name).resolve()
        if (
            base not in p.parents
            or p.suffix.lower() not in {".jpg", ".mp4"}
            or not p.is_file()
            or p.stat().st_size > get_settings().max_asset_bytes
        ):
            raise ValueError("invalid asset")
        paths.append(p)
    return paths


def requests(root: Path, sample: bool = False) -> dict[str, Request]:
    filename = "sample_marketing_requests.csv" if sample else "marketing_requests.csv"
    result = {}
    with (root / filename).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            req = Request.model_validate({k: v or None for k, v in row.items()})
            if req.case_id in result:
                raise ValueError("duplicate request")
            result[req.case_id] = req
    return result


class Store:
    def __init__(self, root: Path = DATA):
        self.root = root.resolve()
        self.scored = requests(root)
        self.samples = requests(root, True)
        self.cases = self.scored | self.samples
        self.briefs: dict[str, Brief] = {}
        for file in sorted((root / "campaign_briefs").glob("*.md")):
            body = file.read_text("utf8")
            match = re.search(r"\*\*Campaign ID\*\*\s*`([\w-]+)`", body)
            if not match or match[1] in self.briefs:
                raise ValueError("invalid brief")
            self.briefs[match[1]] = Brief(campaign_id=match[1], file=file.name, content=body)
        if any(x.campaign_id not in self.briefs for x in self.cases.values()):
            raise ValueError("missing brief")
        self.pool = ThreadPoolExecutor(
            max_workers=get_settings().db_pool_workers, thread_name_prefix="archive"
        )

    def close(self) -> None:
        self.pool.shutdown(wait=True, cancel_futures=True)

    def ready(self) -> bool:
        for name, _, _ in TABLES.values():
            with closing(readonly(self.root / f"{name}.sqlite")) as db:
                if not db.execute(f"SELECT 1 FROM {name} LIMIT 1").fetchone():
                    return False
        return bool(self.scored)

    def read(self, model: type[T], ids: list[str], r: Request, peers: bool = False) -> list[T]:
        if not ids:
            return []
        table, key, when = TABLES[model]
        if peers:
            if model is Delivery:
                key = "ad_id"
            elif model is Scope:
                key = "scope_id"
            else:
                raise ValueError("invalid peer query")
        sql = f"SELECT * FROM {table} WHERE {key} IN ({','.join('?' for _ in ids)})"
        params = list(ids)
        if when:
            sql += f" AND {when}<=?"
            params.append(r.as_of.isoformat())
        with closing(readonly(self.root / f"{table}.sqlite")) as db:
            return [
                model.model_validate(dict(row))
                for row in db.execute(sql + " ORDER BY rowid", params)
            ]

    def retrieve(self, r: Request, peer: bool) -> Graph:
        scopes = {s.scope_id: s for s in self.read(Scope, [r.case_id], r)}
        catalog = {a.ad_id: a for a in self.read(Ad, [r.campaign_id], r)}
        ds = self.read(Delivery, list(scopes), r)
        limits = self.pool.submit(self.read, Limit, list(scopes), r)
        if peer:
            named = set(re.findall(r"\bdelivery_\d+", r.question))
            others = self.read(
                Delivery, [a.ad_id for a in catalog.values() if a.ad_source == "peer"], r, True
            )
            named -= {d.delivery_id for d in ds}
            others = [d for d in others if not named or d.delivery_id in named]
            for scope in self.read(Scope, [d.scope_id for d in others], r, True):
                if scope.case_id is None:
                    scopes[scope.scope_id] = scope
            ds.extend(
                d for d in others if scopes.get(d.scope_id) and scopes[d.scope_id].case_id is None
            )
        ids = [d.delivery_id for d in ds]
        if any(d.ad_id not in catalog for d in ds):
            raise ValueError("foreign ad")
        outcomes = self.pool.submit(self.read, Outcome, ids, r)
        reviews = self.pool.submit(self.read, Secondary, ids, r)
        arms = self.pool.submit(self.read, Arm, ids, r)
        segments = self.pool.submit(self.read, Segment, ids, r)
        return Graph(
            request=r,
            brief=self.briefs[r.campaign_id],
            scopes=scopes,
            deliveries={d.delivery_id: d for d in ds},
            ads={d.ad_id: catalog[d.ad_id] for d in ds},
            outcomes=latest(
                (
                    x
                    for x in outcomes.result(timeout=15)
                    if not (
                        "signed seven-day reconciliation" in r.question
                        and x.stage == "outcome"
                        and "signed seven-day reconciliation"
                        not in (x.measurement_definition or "").lower()
                    )
                ),
                r.as_of,
                lambda x: (x.delivery_id, x.event, x.stage),
            ),
            reviews=latest(
                reviews.result(timeout=15), r.as_of, lambda x: (x.delivery_id, x.metric)
            ),
            limits=latest(limits.result(timeout=15), r.as_of, lambda x: (x.scope_id, x.ad_id)),
            arms=arms.result(timeout=15),
            segments=segments.result(timeout=15),
        )
