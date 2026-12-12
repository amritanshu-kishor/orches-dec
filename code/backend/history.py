"""Read published run artifacts for the local API."""

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from .agent import Trace
from .domain import ID, Record
from .output import RunManifest, report_header, sha256

RUN_ID_PATTERN = r"^[0-9a-f]{32}$"
RunID = Annotated[str, Field(pattern=RUN_ID_PATTERN)]
RunKind = Literal["standalone", "sample", "scored"]


class RunCase(Record):
    case_id: ID
    correlation_id: str
    timestamp: datetime


class RunSummary(Record):
    run_id: RunID
    kind: RunKind
    timestamp: datetime
    case_count: int
    evaluated: bool
    csv_sha256: str | None


class RunDetail(RunSummary):
    cases: list[RunCase]


class EvaluationReport(Record):
    run_id: RunID
    report: str


class Verdict(Record):
    case_id: ID
    correlation_id: str
    verdict: Literal["PASS", "FAIL"]
    detail: str


class EvaluationDetail(EvaluationReport):
    usage_report: str | None
    passed: int
    failed: int
    verdicts: list[Verdict]


@dataclass(frozen=True)
class ArchivedRun:
    path: Path
    kind: RunKind
    manifest: RunManifest | None = None
    single: Trace | None = None

    def summary(self) -> RunSummary:
        if self.single is not None:
            return RunSummary(
                run_id=self.single.run_id,
                kind=self.kind,
                timestamp=self.single.timestamp,
                case_count=1,
                evaluated=False,
                csv_sha256=None,
            )
        assert self.manifest is not None
        return RunSummary(
            run_id=self.manifest.run_id,
            kind=self.kind,
            timestamp=datetime.fromtimestamp(self.path.stat().st_mtime, timezone.utc),
            case_count=self.manifest.case_count,
            evaluated=self.saved_report() is not None,
            csv_sha256=self.manifest.csv_sha256,
        )

    def trace_rows(self) -> list[tuple[RunCase, bytes]]:
        if self.single is not None:
            case = RunCase(
                case_id=self.single.plan.case_id,
                correlation_id=self.single.correlation_id,
                timestamp=self.single.timestamp,
            )
            return [(case, self.single.model_dump_json().encode())]
        assert self.manifest is not None
        data = (self.path.parent / "trace.jsonl").read_bytes()
        if sha256(data) != self.manifest.trace_sha256:
            raise ValueError("trace digest mismatch")
        rows = []
        for row in data.splitlines():
            data_row = json.loads(row)
            if data_row["run_id"] != self.manifest.run_id:
                raise ValueError("trace run mismatch")
            ref = RunCase(
                case_id=data_row["plan"]["case_id"],
                correlation_id=data_row["correlation_id"],
                timestamp=data_row["timestamp"],
            )
            rows.append((ref, row))
        if (
            len(rows) != self.manifest.case_count
            or len({ref.case_id for ref, _ in rows}) != len(rows)
            or len({ref.correlation_id for ref, _ in rows}) != len(rows)
        ):
            raise ValueError("invalid trace coverage")
        return rows

    def output(self) -> bytes:
        if self.manifest is None:
            raise ValueError("no batch output")
        data = (self.path.parent / "output.csv").read_bytes()
        if sha256(data) != self.manifest.csv_sha256:
            raise ValueError("output digest mismatch")
        return data

    def saved_report(self) -> str | None:
        if self.manifest is None:
            return None
        try:
            report = (self.path.parent / "evaluation.md").read_text("utf8")
        except (OSError, ValueError):
            return None
        if report.startswith("# Campaign evaluation\n" + report_header(self.manifest) + "\n"):
            return report
        return None

    def evaluation(self) -> EvaluationDetail:
        report = self.saved_report()
        if self.manifest is None or report is None:
            raise ValueError("no matching evaluation")
        self.output()
        expected = [(ref.case_id, ref.correlation_id) for ref, _ in self.trace_rows()]
        verdicts = [
            Verdict.model_validate(match.groupdict())
            for match in re.finditer(
                r"^\| (?P<case_id>[\w-]+) \| (?P<verdict>PASS|FAIL) \| "
                r"(?P<detail>.*) Trace (?P<correlation_id>[0-9a-f]{32}) \|$",
                report,
                re.M,
            )
        ]
        if [(row.case_id, row.correlation_id) for row in verdicts] != expected:
            raise ValueError("evaluation trace coverage mismatch")
        passed = sum(row.verdict == "PASS" for row in verdicts)
        if not report.endswith(f"\n{passed}/{len(verdicts)} passed.\n"):
            raise ValueError("evaluation footer mismatch")
        try:
            usage = (self.path.parent / "usage_report.md").read_text("utf8")
        except (OSError, ValueError):
            usage = None
        prefix = (
            f"# Runtime usage\nRun ID `{self.manifest.run_id}`\n"
            f"CSV SHA-256 `{self.manifest.csv_sha256}`\n"
        )
        return EvaluationDetail(
            run_id=self.manifest.run_id,
            report=report,
            usage_report=usage if usage and usage.startswith(prefix) else None,
            passed=passed,
            failed=len(verdicts) - passed,
            verdicts=verdicts,
        )


def read_run(path: Path, kind: RunKind) -> ArchivedRun:
    run_id = path.stem if kind == "standalone" else path.parent.name
    if not re.fullmatch(RUN_ID_PATTERN, run_id):
        raise ValueError("invalid archive run ID")
    if kind == "standalone":
        trace = Trace.model_validate_json(path.read_bytes())
        if trace.run_id != run_id:
            raise ValueError("standalone run ID mismatch")
        return ArchivedRun(path, kind, single=trace)
    manifest = RunManifest.model_validate_json(path.read_bytes())
    if manifest.run_id != run_id:
        raise ValueError("manifest run ID mismatch")
    return ArchivedRun(path, kind, manifest=manifest)


def get_run(folder: Path, run_id: str) -> ArchivedRun:
    if not re.fullmatch(RUN_ID_PATTERN, run_id):
        raise ValueError("invalid run ID")
    locations: tuple[tuple[Path, RunKind], ...] = (
        (folder / "history" / f"{run_id}.json", "standalone"),
        (folder / "traces" / run_id / "manifest.json", "scored"),
        (folder / "samples" / "traces" / run_id / "manifest.json", "sample"),
    )
    for path, kind in locations:
        if path.is_file():
            return read_run(path, kind)
    raise FileNotFoundError("unknown run")


def list_runs(folder: Path, kind: RunKind | None) -> list[RunSummary]:
    locations: tuple[tuple[Path, str, RunKind], ...] = (
        (folder / "history", "*.json", "standalone"),
        (folder / "traces", "*/manifest.json", "scored"),
        (folder / "samples" / "traces", "*/manifest.json", "sample"),
    )
    entries = []
    for directory, pattern, source in locations:
        if kind is not None and kind != source:
            continue
        for path in directory.glob(pattern):
            try:
                entries.append(read_run(path, source).summary())
            except (OSError, ValueError):
                continue
    return sorted(entries, key=lambda item: (item.timestamp, item.run_id), reverse=True)
