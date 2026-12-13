"""Exercise browser batches with archived requests, real evaluation and exports."""

import csv
import hashlib
import io
import json
import time
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend import api
from backend.jobs import Batch
from backend.store import DATA


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(api, "REPORTS", tmp_path)
    with TestClient(api.create_app()) as session:
        yield session


def sample() -> dict[str, str]:
    with (DATA / "sample_marketing_requests.csv").open(encoding="utf8", newline="") as stream:
        return next(csv.DictReader(stream))


def upload(*rows: dict[str, str]) -> dict[str, str]:
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return {"source": "upload", "filename": "requests.csv", "content": stream.getvalue()}


def submit(client: TestClient, body: dict[str, str]) -> str:
    preview = client.post("/batches/validate", json=body)
    assert preview.status_code == 200
    payload = dict(
        body,
        submission_id=uuid4().hex,
        confirmed=True,
        preview_sha256=preview.json()["preview_sha256"],
    )
    response = client.post("/batches", json=payload)
    assert response.status_code == 202
    key = response.json()["run_id"]
    assert response.headers["X-Run-ID"] == key
    assert response.json()["pending"] == preview.json()["valid"]
    assert client.post("/batches", json=payload).json()["run_id"] == key
    return str(key)


def finish(client: TestClient, key: str) -> Batch:
    for _ in range(600):
        response = client.get("/batches/" + key)
        assert response.status_code == 200 and response.headers["X-Run-ID"] == key
        batch = Batch.model_validate_json(response.content)
        assert batch.completed + batch.failed + batch.pending == batch.total
        if not batch.pending:
            return batch
        time.sleep(0.1)
    pytest.fail("batch did not finish")


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("../evil.csv", "a\nb"),
        ("test.csv", "a,b\n1,\x00"),
        ("not.csv.exe", "a\nb"),
        ("test.csv", "a,a\n1,2"),
        ("test.csv", 'a,b\n"broken'),
        ("test.csv", "x\n" + "a" * 1048576),
        ("test.csv", "x\n" + "1\n" * 501),
    ],
    ids=["path", "binary", "extension", "headers", "quoting", "size", "rows"],
)
def test_invalid_upload(client: TestClient, filename: str, content: str) -> None:
    response = client.post(
        "/batches/validate", json={"source": "upload", "filename": filename, "content": content}
    )
    assert response.status_code == 422 and response.json()["id"] == response.headers["X-Request-ID"]
    assert client.get("/batches").json()["total"] == 0


def test_mapping_missing_columns_and_rejected_rows(client: TestClient) -> None:
    row = sample()
    row["Request"] = row.pop("question")
    row["Request"] += "\nSecond line"
    body = upload(row, {**row, "case_id": "case_02", "budget_usd": "bad"})
    preview = client.post("/batches/validate", json=body).json()
    assert preview["missing"] == ["question"] and preview["invalid"] == 2
    mapped = {**body, "mapping": {**preview["mapping"], "question": "Request"}}
    valid = client.post("/batches/validate", json=mapped).json()
    assert valid["valid"] == valid["invalid"] == 1
    assert valid["rejected"][0]["row"] == 4
    assert "budget_usd" in str(valid["rejected"])
    duplicate = client.post("/batches/validate", json=upload(sample(), sample())).json()
    assert duplicate["invalid"] == 2 and "Duplicate" in str(duplicate["rejected"])
    unknown = client.post("/batches/validate", json=upload({**sample(), "case_id": "unknown"}))
    assert "evidence_case_id" in str(unknown.json()["rejected"])


def test_mixed_concurrent_replay_and_export_integrity(client: TestClient, tmp_path: Path) -> None:
    original = sample()
    item = {
        **original,
        "case_id": "client1",
        "evidence_case_id": original["case_id"],
        "budget_usd": "100",
    }
    invalid = {**item, "case_id": "client2", "as_of": "2026-02-31"}
    first = submit(client, upload(item, invalid))
    second = submit(client, upload({**item, "budget_usd": "80"}))
    assert first != second
    for key, amount in [(first, 100), (second, 80)]:
        batch = finish(client, key)
        assert batch.passed == batch.completed == 1
        assert batch.rejected == int(key == first)
        row = batch.results[0]
        assert len(row.passed) == 4 and row.verdict == "PASS"
        base = "/batches/" + key
        trace = client.get(base + "/cases/client1").json()
        assert trace["run_id"] == key and trace["correlation_id"] == row.correlation_id
        assert trace["evidence"]["request"]["budget_usd"] == amount
        assert trace["plan"]["evidence_refs_json"][0]["source"].startswith("upload:")
        response = client.post(base + "/export", json={"case_ids": ["client1"]})
        assert response.status_code == 200 and response.headers["X-Run-ID"] == key
        assert hashlib.sha256(response.content).hexdigest() == response.headers["X-Content-SHA256"]
        exported = list(csv.DictReader(io.StringIO(response.text)))
        assert len(exported) == 1 and exported[0]["run_id"] == key
        assert client.post(base + "/export", json={"case_ids": ["unknown"]}).status_code == 422
    assert client.get("/batches").json()["total"] == 2
    assert client.get("/runs").json()["total"] == 0
    directory = tmp_path / "history" / "batches"
    a = next((directory / first).glob("*.json"))
    a.write_bytes(next((directory / second).glob("*.json")).read_bytes())
    assert client.post("/batches/" + first + "/export", json={}).status_code == 409
    assert client.get("/batches/" + first + "/cases/client1").status_code == 409


def test_partial_failure_continues_and_exports(client: TestClient) -> None:
    original = sample()
    row = {**original, "evidence_case_id": original["case_id"]}
    unsupported = {
        **row,
        "case_id": "missing",
        "question": "Compare peer reference extract delivery_999999999.",
    }
    key = submit(client, upload(unsupported, row))
    batch = finish(client, key)
    assert batch.status == "partial" and batch.failed == batch.completed == 1
    assert "requested delivery" in (batch.results[0].error or "")
    assert batch.results[0].verdict is None
    assert batch.results[1].verdict == "PASS"
    result = client.post("/batches/" + key + "/export", json={})
    assert len(list(csv.DictReader(io.StringIO(result.text)))) == 2


def test_official_browser_batch(client: TestClient) -> None:
    key = submit(client, {"source": "sample"})
    result = finish(client, key)
    assert result.passed == 37
    response = client.post("/batches/" + key + "/export", json={})
    assert response.status_code == 200
    assert response.text.splitlines()[0] == (DATA / "output.csv").read_text("utf8").strip()
    assert len(list(csv.DictReader(io.StringIO(response.text)))) == 37
    assert (
        client.post("/batches/" + key + "/export", json={"case_ids": ["case_01"]}).status_code
        == 409
    )
    assert client.get("/evaluation").status_code == 404


def test_confirmation_and_evaluation_identity(client: TestClient, tmp_path: Path) -> None:
    data = upload(sample())
    digest = client.post("/batches/validate", json=data).json()["preview_sha256"]
    confirm = dict(confirmed=True, submission_id=uuid4().hex, preview_sha256=digest)
    changed = upload({**sample(), "budget_usd": "33"})
    assert client.post("/batches", json={**changed, **confirm}).status_code == 422
    first = client.post("/batches", json={**data, **confirm}).json()["run_id"]
    assert client.post("/batches", json={**changed, **confirm}).status_code == 409
    second = submit(client, data)
    assert first != second
    assert finish(client, first).passed == finish(client, second).passed == 1
    root = tmp_path / "history" / "batches"
    (root / first / "status").write_bytes((root / second / "status").read_bytes())
    response = client.get("/batches/" + first)
    assert response.status_code == 409 and response.headers["X-Run-ID"] == first
    assert response.json()["id"] == response.headers["X-Request-ID"]
    assert client.post("/batches/" + first + "/export", json={}).status_code == 409
    assert client.get("/batches/" + second).json()["passed"] == 1


def test_uploaded_reservation_csv_matches_saved_finance_terms(client: TestClient) -> None:
    with (DATA / "marketing_requests.csv").open(encoding="utf8", newline="") as stream:
        row = next(r for r in csv.DictReader(stream) if r["case_id"] == "case_59")
    payload = upload(row)
    before = submit(client, payload)
    first = finish(client, before)
    current = submit(client, payload)
    assert finish(client, current).passed == 1
    history = client.get("/batches", params={"preview_sha256": first.validation.preview_sha256})
    assert [b["run_id"] for b in history.json()["items"]] == [current, before]
    assert client.get("/batches", params={"preview_sha256": "0" * 64}).json()["total"] == 0
    base = "/batches/" + current
    response = client.post(base + "/export", json={})
    saved = client.get(base + "/cases/case_59").json()
    exported = next(csv.DictReader(io.StringIO(response.text)))
    assert exported["run_id"] == current
    plan = json.loads(exported["plan_json"])
    assert plan == saved["plan"]
    metric = plan["decision_metrics_json"][0]
    assert metric["contribution_per_unit"] == 9.20
    assert metric["incentive_cost_usd"] == 0.55
    assert metric["net_contribution_per_unit"] == 8.65
    assert metric["primary"]["value"] == 46.65
