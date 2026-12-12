"""CSV wire format, atomic publication and local audit storage."""

import csv
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import Field

from .domain import Plan, Record
from .store import ROOT

REPORTS = ROOT / "code" / "evaluation"
HEADER = list(Plan.model_fields)


def atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(delete=False, dir=path.parent, suffix=".tmp") as f:
        tmp = Path(f.name)
    try:
        with tmp.open("wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def encode(plans: list[Plan], expected: list[str]) -> bytes:
    if (
        not expected
        or len(expected) != len(set(expected))
        or [p.case_id for p in plans] != expected
    ):
        raise ValueError("case coverage")
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=HEADER, lineterminator="\n")
    writer.writeheader()
    for p in plans:
        row = p.model_dump(mode="json")
        row["comparisons_json"] = [
            c.model_dump(mode="json", exclude_none=True) | {"comparison_id": c.comparison_id}
            for c in p.comparisons_json
        ]
        writer.writerow(
            {
                k: json.dumps(v, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                if k.endswith("_json")
                else v
                for k, v in row.items()
            }
        )
    return stream.getvalue().encode("utf8")


class RunManifest(Record):
    run_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    csv_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    trace_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    case_count: int = Field(gt=0)

    def directory(self, folder: Path) -> Path:
        return folder / "traces" / self.run_id


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def published_run(folder: Path, output: Path) -> tuple[RunManifest, bytes]:
    marker = folder / "current_run.json"
    before = marker.read_bytes()
    run = RunManifest.model_validate_json(before)
    data = output.read_bytes()
    if sha256(data) != run.csv_sha256 or before != marker.read_bytes():
        raise ValueError("output does not match the current run")
    return run, data


def report_header(run: RunManifest) -> str:
    return (
        f"Run ID `{run.run_id}`\nCSV SHA-256 `{run.csv_sha256}`\nTrace SHA-256 `{run.trace_sha256}`"
    )
