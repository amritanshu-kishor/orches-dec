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
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import jobs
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
from .imports import Input, InvalidCSV, Preview, Submission, prepare
from .output import REPORTS, atomic, published_run, report_header, sha256
from .provider import ChatVision, Config
from .security import install_log_redaction
from .settings import get_settings
from .store import ROOT, Store, media

logger = logging.getLogger("campaign")
install_log_redaction(logger)
install_log_redaction(jobs.logger)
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
    settings = get_settings()
    batch_run_id = (run_id or uuid4().hex) if batch else None
    limit = BoundedSemaphore(settings.decision_concurrency)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        cfg = Config.load()
        db = Store()
        try:
            if not db.ready():
                raise RuntimeError("archive unavailable")
            app.state.agent = Agent(db, ChatVision(cfg) if cfg.provider == "chat" else None)
            if not batch:
                app.state.jobs = jobs.Jobs(app.state.agent, REPORTS / "history" / "batches")
            try:
                yield
            finally:
                if not batch:
                    app.state.jobs.close()
        finally:
            db.close()

    app = FastAPI(
        title="Campaign decisions",
        lifespan=lifespan,
        responses={status: {"model": ErrorResponse} for status in (404, 409, 413, 422, 429, 503)},
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-Run-ID", "X-Content-SHA256"],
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
        response: Response
        rid = uuid4().hex
        request.state.rid = rid
        request.state.run_id = None
        try:
            if request.method == "POST" and request.url.path.startswith("/batches"):
                length = request.headers.get("content-length", "")
                if not length.isdigit() or int(length) > settings.max_request_body_bytes:
                    response = error(request, 413, "invalid_request", "Use a CSV up to 1 MiB.")
                    response.headers["X-Request-ID"] = rid
                    return response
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
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if response.status_code >= 400 or request.url.path.startswith(
            ("/decisions", "/batches", "/evaluation")
        ):
            response.headers.setdefault("Cache-Control", "no-store")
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

    if not batch:
        register_batches(app)
    return app


class ExportSelection(Record):
    case_ids: list[ID] | None = Field(default=None, min_length=1, max_length=500)


def register_batches(app: FastAPI) -> None:
    def manager() -> jobs.Jobs:
        service: jobs.Jobs = app.state.jobs
        return service

    @app.exception_handler(InvalidCSV)
    async def invalid_csv(request: Request, exc: InvalidCSV) -> JSONResponse:
        return JSONResponse(
            {"error": str(exc), "code": "invalid_csv", "id": request.state.rid}, status_code=422
        )

    @app.exception_handler(jobs.JobError)
    async def job_error(request: Request, exc: jobs.JobError) -> JSONResponse:
        code = {404: "not_found", 409: "conflict", 422: "invalid_request", 429: "busy"}[exc.status]
        return JSONResponse(
            {"error": str(exc), "code": code, "id": request.state.rid}, status_code=exc.status
        )

    @app.post("/batches/validate")
    def validate_batch(data: Input) -> Preview:
        return prepare(manager().agent.db, data)[0]

    @app.post("/batches", status_code=202)
    def submit_batch(data: Submission, request: Request) -> jobs.Batch:
        result = manager().start(data)
        request.state.run_id = result.run_id
        return result

    @app.get("/batches")
    def batches(
        limit: Limit = 25,
        offset: Offset = 0,
        preview_sha256: Annotated[str | None, Query(pattern=r"^[a-f0-9]{64}$")] = None,
    ) -> Page[jobs.Summary]:
        summaries = []
        for path in manager().root.glob("*/status"):
            try:
                batch = jobs.load(path.parent)
                if preview_sha256 and batch.validation.preview_sha256 != preview_sha256:
                    continue
                summaries.append(
                    jobs.Summary.model_validate(batch.model_dump(exclude={"results", "validation"}))
                )
            except jobs.JobError:
                continue
        return page(sorted(summaries, key=lambda x: x.timestamp, reverse=True), limit, offset)

    @app.get("/batches/{run_id}")
    def batch_detail(run_id: RunID, request: Request) -> jobs.Batch:
        request.state.run_id = run_id
        return jobs.load(manager().root / run_id)

    @app.get("/batches/{run_id}/cases/{case_id}")
    def batch_trace(run_id: RunID, case_id: ID, request: Request) -> Trace:
        batch = batch_detail(run_id, request)
        row = next((r for r in batch.results if r.case_id == case_id), None)
        if not row:
            raise jobs.JobError(404, "Unknown case for this batch")
        return jobs.replay(manager().root / run_id, row)

    @app.post(
        "/batches/{run_id}/export",
        response_class=Response,
        responses={
            200: {"content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}}}
        },
    )
    def batch_export(run_id: RunID, selection: ExportSelection, request: Request) -> Response:
        batch = batch_detail(run_id, request)
        data = jobs.export(manager().root / run_id, batch, selection.case_ids)
        name = "client-results" if batch.source == "upload" else batch.source
        return Response(
            data,
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{name}-{run_id}.csv"',
                "X-Content-SHA256": sha256(data),
            },
        )


app = create_app()
