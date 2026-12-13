"""Map CSV requests onto case-scoped, read-only archive evidence."""

import csv
import io
import re
from collections import Counter
from datetime import date
from typing import Literal

from pydantic import Field, ValidationError

from .domain import Record, Request
from .output import sha256
from .security import detect_prompt_injection
from .settings import get_settings
from .store import Store

Source = Literal["upload", "sample", "scored"]
COLUMNS = [*Request.model_fields, "evidence_case_id"]
OPTIONAL = {"outcome_value_usd", "incentive_cost_usd", "evidence_case_id"}
REQUIRED = [name for name in COLUMNS if name not in OPTIONAL]
MAX_BYTES = get_settings().max_upload_bytes


class Input(Record):
    source: Source
    filename: str = Field(default="", max_length=255)
    content: str = Field(default="", max_length=MAX_BYTES)
    mapping: dict[str, str] | None = Field(default=None, max_length=len(COLUMNS))


class Submission(Input):
    submission_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    preview_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]


class Issue(Record):
    row: int
    case_id: str
    errors: list[str]


class Preview(Record):
    filename: str
    headers: list[str]
    fields: list[str] = COLUMNS
    required: list[str] = REQUIRED
    mapping: dict[str, str]
    preview: list[list[str]]
    missing: list[str]
    warnings: list[str]
    rejected: list[Issue]
    valid: int
    invalid: int
    input_sha256: str
    preview_sha256: str


class CaseInput(Record):
    row: int
    case_id: str
    request: Request


class InvalidCSV(ValueError):
    pass


def read_csv(data: Input) -> tuple[list[str], list[tuple[int, list[str]]]]:
    settings = get_settings()
    if not re.fullmatch(r"[^/\\:\x00-\x1f]+\.csv", data.filename, re.I):
        raise InvalidCSV("Choose a CSV filename without directories.")
    if len(data.content.encode()) > settings.max_upload_bytes:
        raise InvalidCSV("CSV exceeds 1 MiB.")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", data.content):
        raise InvalidCSV("Binary content is not supported.")
    reader = csv.reader(io.StringIO(data.content.removeprefix("\ufeff"), newline=""), strict=True)
    rows = []
    start = 1
    try:
        headers = [name.strip() for name in next(reader, [])]
        if not headers or not all(headers) or len(headers) != len(set(headers)):
            raise InvalidCSV("Provide one header row with unique, non-empty column names.")
        if len(headers) > settings.max_upload_columns or any(len(name) > 128 for name in headers):
            raise InvalidCSV("Use up to 64 columns with names of at most 128 characters.")
        while True:
            start = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            rows.append((start, values))
            if len(rows) > settings.max_upload_rows:
                raise InvalidCSV("Maximum 500 data rows. Split this file before uploading.")
    except csv.Error as exc:
        raise InvalidCSV(f"Malformed CSV at row {start}. Check quoting and field sizes.") from exc
    if not rows:
        raise InvalidCSV("CSV contains no data rows.")
    return headers, rows


def row_request(db: Store, values: dict[str, str], errors: list[str]) -> Request | None:
    key = values.get("evidence_case_id") or values.get("case_id", "")
    original = db.cases.get(key)
    if not original:
        errors.append("No archived evidence for this case. Map a known evidence_case_id.")
    for name in REQUIRED:
        if not values.get(name):
            errors.append(f"{name} is required")
    for field in ("as_of", "decision_deadline"):
        try:
            day = values.get(field, "")
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            errors.append(f"{field} must be a valid YYYY-MM-DD date")
    if errors or original is None:
        return None
    try:
        client = Request.model_validate(
            {key: values.get(key) or None for key in Request.model_fields}
        )
    except ValidationError as exc:
        for item in exc.errors():
            field = ".".join(map(str, item["loc"]))
            errors.append(f"{field} {item['msg']}" if field else "decision_deadline precedes as_of")
        return None
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", client.case_id):
        errors.append(
            "case_id must start with a letter, digit or underscore and use safe ID characters"
        )
    if client.case_id in db.cases and client.case_id != key:
        errors.append("case_id conflicts with a different archived case")
    if len(client.question) > get_settings().max_question_chars:
        errors.append("question exceeds 8000 characters")
    if "script_or_uri_payload" in detect_prompt_injection(client.question):
        errors.append("question contains unsupported script or HTML URI payload")
    if client.budget_usd > 1_000_000_000 or round(client.budget_usd, 2) != client.budget_usd:
        errors.append("budget_usd must be at most one billion with at most two decimal places")
    for name in ("campaign_id", "success_event", "secondary_metric", "secondary_operator"):
        if getattr(client, name) != getattr(original, name):
            errors.append(f"{name} does not match the selected evidence case")
    if client.as_of > original.as_of:
        errors.append(f"as_of exceeds evidence cutoff {original.as_of}")
    request = client.model_copy(update={"case_id": key})
    if (
        client.objective.value == "net_value"
        and client.outcome_value_usd is None
        and request != original
    ):
        errors.append("outcome_value_usd is required for a custom net-value request")
    if original.incentive_cost_usd is not None and client.incentive_cost_usd is None:
        errors.append("incentive_cost_usd is required for this campaign")
    if errors:
        return None
    graph = db.retrieve(request, False)
    if not graph.deliveries:
        errors.append("No historical deliveries by as_of")
    if not any(x.event == request.success_event and x.stage == "outcome" for x in graph.outcomes):
        errors.append("No matching outcome report by as_of")
    if not any(x.metric == request.secondary_metric for x in graph.reviews):
        errors.append("No matching secondary report by as_of")
    return request


def prepare(db: Store, data: Input) -> tuple[Preview, list[CaseInput]]:
    accepted = []
    rejected = []
    warnings = []
    if data.source == "upload":
        headers, rows = read_csv(data)
        filename = re.sub(r"[^a-zA-Z0-9._ -]", "_", data.filename)
        digest = sha256(data.content.encode())
        mapping = (
            data.mapping
            if data.mapping is not None
            else {field: field for field in COLUMNS if field in headers}
        )
        if any(k not in COLUMNS or v not in headers for k, v in mapping.items()):
            raise InvalidCSV("Map only detected headers to supported fields.")
        if len(set(mapping.values())) != len(mapping):
            raise InvalidCSV("Use each input column only once.")
        missing = [name for name in REQUIRED if name not in mapping]
        for field in OPTIONAL - mapping.keys():
            if field != "evidence_case_id" and field in headers:
                warnings.append(f"Unmapped {field} will be treated as missing.")
        indexes = {name: headers.index(value) for name, value in mapping.items()}
        mapped = [
            {name: cells[i].strip() if i < len(cells) else "" for name, i in indexes.items()}
            for _, cells in rows
        ]
        ids = Counter(item.get("case_id", "") for item in mapped)
        for (row, cells), values in zip(rows, mapped, strict=True):
            errors: list[str] = []
            key = values.get("case_id", "")
            if len(cells) != len(headers):
                errors.append(f"Expected {len(headers)} columns, received {len(cells)}")
            if key and ids[key] > 1:
                errors.append("Duplicate case_id. Correct all occurrences.")
            request = row_request(db, values, errors)
            if request is None or errors:
                rejected.append(Issue(row=row, case_id=key[:96], errors=errors))
            else:
                accepted.append(CaseInput(row=row, case_id=key, request=request))
    else:
        if data.filename or data.content or data.mapping is not None:
            raise InvalidCSV("Choose either a built-in dataset or a CSV upload.")
        filename = ("sample_" if data.source == "sample" else "") + "marketing_requests.csv"
        content = (db.root / filename).read_bytes()
        digest = sha256(content)
        headers, rows = read_csv(
            Input(source="upload", filename=filename, content=content.decode("utf8"))
        )
        catalog = db.samples if data.source == "sample" else db.scored
        mapping = {name: name for name in headers}
        missing = []
        accepted = [
            CaseInput(row=row, case_id=values[0], request=catalog[values[0]])
            for row, values in rows
        ]
    signature = sha256((data.source + digest + repr(sorted(mapping.items()))).encode())
    return Preview(
        filename=filename,
        headers=headers,
        mapping=mapping,
        missing=missing,
        preview=[[cell[:250] for cell in values[:64]] for _, values in rows[:5]],
        valid=len(accepted),
        invalid=len(rejected),
        rejected=rejected,
        warnings=warnings,
        input_sha256=digest,
        preview_sha256=signature,
    ), accepted
