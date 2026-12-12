"""Local-only ASGI interface for decisions and read-only archive access."""

import json
import logging
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from threading import BoundedSemaphore
from typing import Annotated, Generic, Literal, TypeVar
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .agent import Agent, Trace
from .domain import ID, Brief, Graph, Record
from .domain import Request as MarketingRequest
from .history import (
    ArchivedRun,
    EvaluationDetail,
    EvaluationReport,
    RunDetail,
    RunID,
    RunKind,
    RunSummary,
    get_run,
    list_runs,
)
from .output import REPORTS, atomic, published_run, report_header
from .provider import ChatVision, Config
from .store import ROOT, Store, media

logger = logging.getLogger("campaign")
T = TypeVar("T", bound=Record)
Dataset = Literal["sample", "scored"]
MediaType = Literal["image/jpeg", "video/mp4"]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
ASSET_TYPES: dict[str, MediaType] = {".jpg": "image/jpeg", ".mp4": "video/mp4"}
MEDIA_CONTENT = {
    kind: {"schema": {"type": "string", "format": "binary"}} for kind in ASSET_TYPES.values()
}


class Health(Record):
    ready: bool


class Decision(Record):
    case_id: ID


class ErrorResponse(Record):
    error: str
    code: str
    id: str


class Page(Record, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


def page(items: list[T], limit: int, offset: int) -> Page[T]:
    return Page(items=items[offset : offset + limit], total=len(items), limit=limit, offset=offset)


class CampaignEntry(Record):
    campaign_id: ID
    title: str
    scored_case_count: int
    sample_case_count: int


class CaseEntry(MarketingRequest):
    dataset: Dataset


class AssetLink(Record):
    index: int
    content_type: MediaType


class CaseEvidence(Record):
    graph: Graph
    media: dict[str, list[AssetLink]]


def create_app(batch: bool = False, *, run_id: str | None = None) -> FastAPI:
    batch_run_id = (run_id or uuid4().hex) if batch else None
    limit = BoundedSemaphore(4)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        cfg = Config.load()
        db = Store()
        try:
            if not db.ready():
                raise RuntimeError("archive unavailable")
            app.state.agent = Agent(db, ChatVision(cfg) if cfg.provider == "chat" else None)
            yield
        finally:
            db.close()

    app = FastAPI(
        title="Campaign decisions",
        lifespan=lifespan,
        responses={status: {"model": ErrorResponse} for status in (404, 422, 429, 503)},
    )

    def error(
        request: Request,
        status: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> JSONResponse:
        return JSONResponse(
            ErrorResponse(error=message, code=code, id=request.state.rid).model_dump(),
            status_code=status,
            headers=headers,
        )

    @app.middleware("http")
    async def correlation(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rid = uuid4().hex
        request.state.rid = rid
        request.state.run_id = None
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.error(
                json.dumps(
                    {
                        "id": rid,
                        "run_id": request.state.run_id,
                        "failure": type(exc).__name__,
                    }
                )
            )
            response = error(request, 503, "internal_error", "decision unavailable")
        response.headers["X-Request-ID"] = rid
        if request.state.run_id:
            response.headers["X-Run-ID"] = request.state.run_id
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error(request, 422, "invalid_request", "invalid request")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {404: "not_found", 429: "busy", 503: "internal_error"}
        return error(
            request,
            exc.status_code,
            codes.get(exc.status_code, "http_error"),
            str(exc.detail),
            dict(exc.headers) if exc.headers else None,
        )

    @app.get("/health")
    def health() -> Health:
        return Health(ready=True)

    @app.get("/ready")
    def ready() -> Health:
        db: Store = app.state.agent.db
        if not db.ready():
            raise HTTPException(503, "archive unavailable")
        return Health(ready=True)

    @app.get("/campaigns/{campaign_id}")
    def campaign(campaign_id: str) -> Brief:
        db: Store = app.state.agent.db
        if campaign_id not in db.briefs:
            raise HTTPException(404, "unknown campaign")
        return db.briefs[campaign_id]

    @app.get("/campaigns")
    def campaigns() -> list[CampaignEntry]:
        db: Store = app.state.agent.db
        samples = Counter(r.campaign_id for r in db.samples.values())
        scored = Counter(r.campaign_id for r in db.scored.values())
        return [
            CampaignEntry(
                campaign_id=brief.campaign_id,
                title=next(
                    (
                        line[2:].strip()
                        for line in brief.content.splitlines()
                        if line.startswith("# ")
                    ),
                    brief.campaign_id,
                ),
                sample_case_count=samples[brief.campaign_id],
                scored_case_count=scored[brief.campaign_id],
            )
            for brief in db.briefs.values()
        ]

    @app.get("/cases/{case_id}")
    def case(case_id: str) -> MarketingRequest:
        db: Store = app.state.agent.db
        if case_id not in db.cases:
            raise HTTPException(404, "unknown case")
        return db.cases[case_id]

    @app.get("/cases")
    def cases(
        campaign_id: ID | None = None,
        dataset: Dataset | None = None,
        limit: Limit = 25,
        offset: Offset = 0,
    ) -> Page[CaseEntry]:
        db: Store = app.state.agent.db
        if campaign_id is not None and campaign_id not in db.briefs:
            raise HTTPException(404, "unknown campaign")
        catalog = (
            db.samples if dataset == "sample" else db.scored if dataset == "scored" else db.cases
        )
        matching = [
            r for r in catalog.values() if campaign_id is None or r.campaign_id == campaign_id
        ]
        entries = [
            CaseEntry.model_validate(
                r.model_dump() | {"dataset": "sample" if r.case_id in db.samples else "scored"}
            )
            for r in matching[offset : offset + limit]
        ]
        return Page(items=entries, total=len(matching), limit=limit, offset=offset)

    @app.get("/cases/{case_id}/evidence")
    def evidence(case_id: str, include_peers: bool = False) -> CaseEvidence:
        db: Store = app.state.agent.db
        graph = db.retrieve(case(case_id), peer=include_peers)
        return CaseEvidence(
            graph=graph,
            media={
                key: [
                    AssetLink(index=i, content_type=ASSET_TYPES[path.suffix.lower()])
                    for i, path in enumerate(media(db.root, ad))
                ]
                for key, ad in graph.ads.items()
            },
        )

    @app.get(
        "/cases/{case_id}/ads/{ad_id}/media/{asset_index}",
        response_class=FileResponse,
        responses={200: {"content": MEDIA_CONTENT}, 206: {"content": MEDIA_CONTENT}},
    )
    def creative_media(
        case_id: str, ad_id: ID, asset_index: Annotated[int, Path(ge=0)]
    ) -> FileResponse:
        db: Store = app.state.agent.db
        graph = db.retrieve(case(case_id), peer=True)
        ad = graph.ads.get(ad_id)
        if ad is None:
            raise HTTPException(404, "unknown asset for this case")
        try:
            path = media(db.root, ad)[asset_index]
        except (IndexError, OSError, ValueError) as exc:
            raise HTTPException(404, "unknown asset for this case") from exc
        return FileResponse(path, media_type=ASSET_TYPES[path.suffix.lower()])

    @app.post("/decisions")
    def decide(body: Decision, request: Request) -> Trace:
        request.state.run_id = batch_run_id or uuid4().hex
        r = case(body.case_id)
        if not limit.acquire(blocking=False):
            raise HTTPException(429, "busy")
        try:
            agent: Agent = app.state.agent
            trace = agent.run(r, request.state.rid, run_id=request.state.run_id)
            if not batch:
                atomic(
                    REPORTS / "history" / (trace.run_id + ".json"),
                    trace.model_dump_json().encode(),
                )
            return trace
        finally:
            limit.release()

    def archive(run_id: str) -> ArchivedRun:
        try:
            return get_run(REPORTS, run_id)
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "run unavailable") from exc

    @app.get("/runs")
    def runs(
        kind: RunKind | None = None, limit: Limit = 25, offset: Offset = 0
    ) -> Page[RunSummary]:
        return page(list_runs(REPORTS, kind), limit, offset)

    @app.get("/runs/{run_id}")
    def run_detail(run_id: RunID) -> RunDetail:
        stored = archive(run_id)
        try:
            refs = [ref for ref, _ in stored.trace_rows()]
            return RunDetail(**stored.summary().model_dump(), cases=refs)
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "run unavailable") from exc

    @app.get("/runs/{run_id}/cases/{case_id}")
    def run_case(run_id: RunID, case_id: ID) -> Trace:
        stored = archive(run_id)
        try:
            for ref, row in stored.trace_rows():
                if ref.case_id == case_id:
                    return Trace.model_validate_json(row)
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "trace unavailable") from exc
        raise HTTPException(404, "unknown case for this run")

    @app.get(
        "/runs/{run_id}/output.csv",
        response_class=Response,
        responses={
            200: {"content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}}}
        },
    )
    def run_output(run_id: RunID) -> Response:
        stored = archive(run_id)
        try:
            data = stored.output()
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "batch output unavailable") from exc
        return Response(
            data,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="output-{run_id}.csv"'},
        )

    @app.get("/evaluation")
    def evaluation(run_id: RunID | None = None) -> EvaluationDetail | EvaluationReport:
        if run_id is not None:
            stored = archive(run_id)
            try:
                return stored.evaluation()
            except (OSError, ValueError) as exc:
                raise HTTPException(404, "evaluation unavailable") from exc
        try:
            output = ROOT / "output.csv"
            run, _ = published_run(REPORTS, output)
            report = (run.directory(REPORTS) / "evaluation.md").read_text("utf8")
            current, _ = published_run(REPORTS, output)
            if current != run or not report.startswith(
                "# Campaign evaluation\n" + report_header(run) + "\n"
            ):
                raise ValueError("report does not match the current run")
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "evaluation unavailable") from exc
        return EvaluationReport(run_id=run.run_id, report=report)

    return app


app = create_app()
