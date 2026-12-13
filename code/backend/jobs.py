"""Bounded browser batches. Official CLI publication is a separate operation."""

import csv
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Literal
from uuid import uuid4

from evaluation.checks import check

from .agent import Agent, Trace
from .domain import ID, Record
from .history import RunID
from .imports import CaseInput, InvalidCSV, Preview, Source, Submission, prepare
from .output import atomic, encode, sha256
from .settings import get_settings

logger = logging.getLogger("campaign.jobs")
status_lock = Lock()


class Result(Record):
    row: int
    case_id: ID
    evidence_case_id: ID
    campaign_id: ID
    objective: str
    correlation_id: RunID
    status: Literal["pending", "running", "completed", "failed"] = "pending"
    error: str | None = None
    allocated_usd: float | None = None
    unallocated_usd: float | None = None
    decision: str | None = None
    verdict: Literal["PASS", "FAIL"] | None = None
    passed: list[str] = []
    failures: list[str] = []
    warnings: list[str] = []
    references: list[str] = []
    trace_sha256: str | None = None


class Summary(Record):
    run_id: RunID
    source: Source
    filename: str
    timestamp: datetime
    status: Literal["running", "completed", "partial", "failed"]
    total: int
    pending: int
    completed: int
    failed: int
    passed: int
    rejected: int


class Batch(Summary):
    validation: Preview
    results: list[Result]


class JobError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


def summarize(
    run_id: str, source: Source, preview: Preview, created: datetime, rows: list[Result]
) -> Batch:
    done = sum(row.status == "completed" for row in rows)
    failed = sum(row.status == "failed" for row in rows)
    pending = len(rows) - done - failed
    return Batch(
        run_id=run_id,
        source=source,
        filename=preview.filename,
        timestamp=created,
        status="running"
        if pending
        else "completed"
        if not failed
        else "partial"
        if done
        else "failed",
        total=len(rows),
        pending=pending,
        completed=done,
        failed=failed,
        passed=sum(row.verdict == "PASS" for row in rows),
        rejected=preview.invalid,
        validation=preview,
        results=rows,
    )


def save(folder: Path, batch: Batch) -> None:
    payload = batch.model_dump_json().encode()
    # Windows disallows replacing an open file during concurrent progress polls.
    with status_lock:
        atomic(folder / "status", sha256(payload).encode() + b"\n" + payload)


def load(folder: Path) -> Batch:
    try:
        with status_lock:
            digest, payload = (folder / "status").read_bytes().split(b"\n", 1)
        if digest != sha256(payload).encode():
            raise ValueError
        batch = Batch.model_validate_json(payload)
        if batch.run_id != folder.name:
            raise ValueError
        return batch
    except FileNotFoundError as exc:
        raise JobError(404, "Unknown batch") from exc
    except ValueError as exc:
        raise JobError(409, "Batch integrity check failed") from exc


def replay(folder: Path, row: Result) -> Trace:
    if not row.trace_sha256:
        raise JobError(404, "This case has no saved decision")
    try:
        data = (folder / f"{row.correlation_id}.json").read_bytes()
        if sha256(data) != row.trace_sha256:
            raise ValueError
        trace = Trace.model_validate_json(data)
        if (trace.run_id, trace.correlation_id, trace.plan.case_id) != (
            folder.name,
            row.correlation_id,
            row.evidence_case_id,
        ):
            raise ValueError
        return trace
    except (OSError, ValueError) as exc:
        raise JobError(409, "Decision integrity check failed") from exc


def process_case(
    agent: Agent, folder: Path, source: Source, preview: Preview, item: CaseInput, row: Result
) -> Result:
    origin = f"upload:{preview.input_sha256}:row:{row.row}" if source == "upload" else None
    stage = "Decision"
    try:
        trace = agent.run(
            item.request, row.correlation_id, run_id=folder.name, request_source=origin
        )
        raw = trace.model_dump_json().encode()
        atomic(folder / f"{row.correlation_id}.json", raw)
        row = row.model_copy(update={"trace_sha256": sha256(raw)})
        stage = "Evaluation"
        saved = replay(folder, row)
        passed: list[str] = []
        original = item.request
        if (
            origin
            and item.request.objective.value == "net_value"
            and "incentive_cost_usd" in preview.mapping
        ):
            # Re-read the confirmed CSV independently of the agent and its trace.
            raw_input = (folder / "input.csv").read_bytes()
            if sha256(raw_input) != preview.input_sha256:
                raise ValueError("upload digest mismatch")
            reader = csv.reader(io.StringIO(raw_input.decode("utf-8-sig"), newline=""))
            headers = [name.strip() for name in next(reader)]
            while reader.line_num + 1 < row.row:
                next(reader)
            cells = next(reader)
            if cells[headers.index(preview.mapping["case_id"])].strip() != row.case_id:
                raise ValueError("upload row mismatch")
            amount = cells[headers.index(preview.mapping["incentive_cost_usd"])].strip()
            original = original.model_copy(
                update={"incentive_cost_usd": float(amount) if amount else None}
            )
        errors = check(agent.db, original, saved, saved.plan, request_source=origin, passed=passed)
        plan = saved.plan
        warnings = sorted(
            {
                f"{metric.market} · {metric.ad_variant_id} has an unresolved "
                f"{metric.secondary.name} review"
                for metric in plan.decision_metrics_json
                if metric.secondary.meets_limit is None
                and metric.secondary.status.value != "projected"
            }
        )
        placements = [
            f"{a.ad_variant_id} in {scope.region or scope.country}"
            for a in plan.allocations_json
            for scope in [saved.evidence.scopes[a.scope.scope_id]]
        ]
        return row.model_copy(
            update={
                "status": "completed",
                "verdict": "FAIL" if errors else "PASS",
                "passed": passed,
                "failures": errors,
                "warnings": warnings,
                "allocated_usd": round(sum(a.allocation_usd for a in plan.allocations_json), 2),
                "unallocated_usd": plan.unallocated_budget_usd,
                "decision": "Fund " + ", ".join(placements)
                if placements
                else "Hold the full budget",
                "references": [ref.source_id for ref in plan.evidence_refs_json],
            }
        )
    except Exception as exc:
        logger.error(
            "run=%s request=%s stage=%s failure=%s",
            folder.name,
            row.correlation_id,
            stage,
            type(exc).__name__,
        )
        reason = "could not complete processing"
        if isinstance(exc, ValueError):
            reason = "could not verify the request or its evidence"
            if str(exc) == "missing requested reference":
                reason = (
                    "could not find a requested delivery in the evidence available by the cutoff"
                )
        return row.model_copy(update={"status": "failed", "error": f"{stage} {reason}."})


class Jobs:
    def __init__(self, agent: Agent, root: Path):
        workers = get_settings().batch_workers
        self.agent = agent
        self.root = root
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="campaign-batch")
        self.capacity = BoundedSemaphore(workers)
        self.lock = Lock()
        self.submissions: dict[str, str] = {}
        for path in root.glob("*/submission"):
            try:
                batch = load(path.parent)
            except JobError:
                continue
            self.submissions[path.read_text("ascii")] = batch.run_id
            if batch.pending:
                self.interrupted(path.parent, batch)

    def close(self) -> None:
        self.executor.shutdown(wait=True)

    def interrupted(self, folder: Path, batch: Batch) -> None:
        rows = [
            row.model_copy(
                update={"status": "failed", "error": "Processing interrupted before completion."}
            )
            if row.status in {"pending", "running"}
            else row
            for row in batch.results
        ]
        save(folder, summarize(batch.run_id, batch.source, batch.validation, batch.timestamp, rows))

    def start(self, data: Submission) -> Batch:
        with self.lock:
            existing = self.submissions.get(data.submission_id)
            if existing:
                batch = load(self.root / existing)
                if (
                    batch.validation.preview_sha256 != data.preview_sha256
                    or prepare(self.agent.db, data)[0].preview_sha256 != data.preview_sha256
                ):
                    raise JobError(409, "Submission ID already used for another preview")
                return batch
            if not self.capacity.acquire(blocking=False):
                raise JobError(429, "Two batches are running. Wait for a slot.")
            try:
                preview, items = prepare(self.agent.db, data)
                if not items or preview.preview_sha256 != data.preview_sha256:
                    raise InvalidCSV(
                        "Validate the current mapping and confirm at least one valid case."
                    )
                folder = self.root / uuid4().hex
                folder.mkdir(parents=True, exist_ok=False)
                rows = [
                    Result(
                        row=item.row,
                        case_id=item.case_id,
                        evidence_case_id=item.request.case_id,
                        campaign_id=item.request.campaign_id,
                        objective=item.request.objective.value,
                        correlation_id=uuid4().hex,
                    )
                    for item in items
                ]
                batch = summarize(
                    folder.name, data.source, preview, datetime.now(timezone.utc), rows
                )
                if data.source == "upload":
                    atomic(folder / "input.csv", data.content.encode())
                atomic(folder / "submission", data.submission_id.encode())
                save(folder, batch)
                self.executor.submit(self.execute, folder, batch, items)
                self.submissions[data.submission_id] = batch.run_id
                return batch
            except Exception:
                self.capacity.release()
                raise

    def execute(self, folder: Path, initial: Batch, items: list[CaseInput]) -> None:
        rows = initial.results.copy()
        try:
            for index, item in enumerate(items):
                row = rows[index].model_copy(update={"status": "running"})
                rows[index] = row
                save(
                    folder,
                    summarize(
                        folder.name, initial.source, initial.validation, initial.timestamp, rows
                    ),
                )
                rows[index] = process_case(
                    self.agent, folder, initial.source, initial.validation, item, row
                )
            save(
                folder,
                summarize(folder.name, initial.source, initial.validation, initial.timestamp, rows),
            )
        except Exception as exc:
            logger.error(
                "Batch storage interrupted run=%s failure=%s", folder.name, type(exc).__name__
            )
            self.interrupted(folder, load(folder))
        finally:
            self.capacity.release()


def export(folder: Path, batch: Batch, selection: list[str] | None) -> bytes:
    if batch.pending:
        raise JobError(409, "Wait for processing to finish")
    if batch.source != "upload" and (batch.failed or selection is not None):
        raise JobError(409, "Challenge exports require the complete dataset")
    chosen = set(selection) if selection is not None else {row.case_id for row in batch.results}
    rows = [row for row in batch.results if row.case_id in chosen]
    if not rows or len(rows) != len(chosen):
        raise JobError(422, "Select cases belonging to this batch")
    if batch.source != "upload":
        plans = [replay(folder, row).plan for row in rows]
        return encode(plans, [row.case_id for row in rows])
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "run_id",
            "input_sha256",
            "row",
            "case_id",
            "evidence_case_id",
            "campaign_id",
            "objective",
            "status",
            "error",
            "allocated_usd",
            "unallocated_usd",
            "verdict",
            "evaluation_errors",
            "plan_json",
        ]
    )
    for row in rows:
        trace = replay(folder, row) if row.trace_sha256 else None
        writer.writerow(
            [
                batch.run_id,
                batch.validation.input_sha256,
                row.row,
                row.case_id,
                row.evidence_case_id,
                row.campaign_id,
                row.objective,
                row.status,
                row.error,
                row.allocated_usd,
                row.unallocated_usd,
                row.verdict,
                ", ".join(row.failures),
                trace.plan.model_dump_json() if trace else None,
            ]
        )
    return stream.getvalue().encode()
