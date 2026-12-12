"""Exercise the real batch, evaluator, and FastAPI publication paths."""

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from backend import api, batch
from backend.agent import Trace
from backend.output import published_run, sha256
from evaluation import report


def assert_error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error", "code", "id"}
    assert body["code"] == code and body["error"]
    assert body["id"] == response.headers["X-Request-ID"]


def test_identical_runs_have_distinct_artifacts_and_hide_stale_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "audit"
    folder = root / "samples"
    output = folder / "output.csv"
    monkeypatch.setattr(batch, "REPORTS", root)
    monkeypatch.setattr(report, "REPORTS", root)
    monkeypatch.setattr(api, "REPORTS", folder)
    monkeypatch.setattr(api, "ROOT", folder)
    with TestClient(api.create_app()) as client:
        assert_error(client.get("/evaluation"), 404, "not_found")
        assert asyncio.run(batch.run(sample=True)) == 37
        first, first_csv = published_run(folder, output)
        assert report.evaluate(sample=True) == 0
        served_first = client.get("/evaluation")
        assert served_first.status_code == 200 and served_first.json()["run_id"] == first.run_id
        first_report = served_first.json()["report"]
        assert first.trace_sha256 in first_report

        assert asyncio.run(batch.run(sample=True)) == 37
        second, second_csv = published_run(folder, output)
        assert first_csv == second_csv and first.csv_sha256 == second.csv_sha256
        assert first.run_id != second.run_id and first.trace_sha256 != second.trace_sha256
        assert (first.directory(folder) / "output.csv").read_bytes() == first_csv
        assert (second.directory(folder) / "output.csv").read_bytes() == second_csv
        assert_error(client.get("/evaluation"), 404, "not_found")
        second_directory = second.directory(folder)
        (second_directory / "evaluation.md").write_text(first_report, encoding="utf8")
        assert_error(client.get("/evaluation"), 404, "not_found")

        first_trace = (first.directory(folder) / "trace.jsonl").read_bytes()
        second_file = second_directory / "trace.jsonl"
        second_trace = second_file.read_bytes()
        first_ids = {
            Trace.model_validate_json(row).correlation_id for row in first_trace.splitlines()
        }
        second_rows = [Trace.model_validate_json(row) for row in second_trace.splitlines()]
        assert {row.run_id for row in second_rows} == {second.run_id}
        assert len(first_ids) == len({row.correlation_id for row in second_rows}) == 37
        assert first_ids.isdisjoint(row.correlation_id for row in second_rows)

        marker = folder / "current_run.json"
        second_file.write_bytes(first_trace)
        wrong = second.model_copy(update={"trace_sha256": sha256(first_trace)})
        marker.write_text(wrong.model_dump_json(), encoding="utf8")
        with pytest.raises(ValueError, match="trace run or request ID mismatch"):
            report.evaluate(sample=True)
        second_file.write_bytes(second_trace)
        marker.write_text(second.model_dump_json(), encoding="utf8")

        assert report.evaluate(sample=True) == 0
        served_second = client.get("/evaluation")
        assert served_second.status_code == 200 and served_second.json()["run_id"] == second.run_id
        second_report = served_second.json()["report"]
        assert second.trace_sha256 in second_report
        assert all(row.correlation_id in second_report for row in second_rows)
        assert not any(key in second_report for key in first_ids)
        output.write_bytes(second_csv + b"\n")
        assert_error(client.get("/evaluation"), 404, "not_found")


def test_api_errors_keep_status_shape_and_correlation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "REPORTS", tmp_path)
    with TestClient(api.create_app()) as client:
        assert_error(client.get("/cases/case_9999999"), 404, "not_found")
        assert_error(client.get("/route-does-not-exist"), 404, "not_found")
        assert_error(client.post("/decisions", json={"case_id": "case_9999999"}), 404, "not_found")
        assert_error(
            client.post("/decisions", json={"case_id": "private invalid value"}),
            422,
            "invalid_request",
        )
        invalid_json = client.post(
            "/decisions", content=b"{", headers={"Content-Type": "application/json"}
        )
        assert_error(invalid_json, 422, "invalid_request")

        first = client.post("/decisions", json={"case_id": "case_08"})
        second = client.post("/decisions", json={"case_id": "case_08"})
        assert first.status_code == second.status_code == 200
        assert first.headers["X-Run-ID"] != second.headers["X-Run-ID"]
        for response in (first, second):
            run_id = response.headers["X-Run-ID"]
            record = Trace.model_validate_json(
                (tmp_path / "history" / f"{run_id}.json").read_bytes()
            )
            assert record.run_id == run_id
            assert record.correlation_id == response.headers["X-Request-ID"]

        blocked = tmp_path / "private-failure-path"
        blocked.write_bytes(b"history parent is a file")
        monkeypatch.setattr(api, "REPORTS", blocked)
        failed = client.post("/decisions", json={"case_id": "case_08"})
        assert_error(failed, 503, "internal_error")
        assert failed.headers["X-Run-ID"] not in (
            first.headers["X-Run-ID"],
            second.headers["X-Run-ID"],
        )
        assert blocked.name not in failed.text
