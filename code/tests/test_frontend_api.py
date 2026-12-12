"""Browser-facing read paths against the actual archive and local run artifacts."""

import asyncio
import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from backend import api, batch
from backend.agent import Trace
from backend.output import published_run
from backend.store import Store
from evaluation import report


def assert_error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status
    assert set(response.json()) == {"error", "code", "id"}
    assert response.json()["code"] == code
    assert response.json()["id"] == response.headers["X-Request-ID"]


def test_catalog_discovery_filters_and_legacy_detail_contracts() -> None:
    app = api.create_app(batch=True)
    with TestClient(app) as client:
        db: Store = app.state.agent.db
        briefs = client.get("/campaigns").json()
        assert {b["campaign_id"] for b in briefs} == set(db.briefs)
        assert all(b["title"] for b in briefs)
        assert sum(b["sample_case_count"] for b in briefs) == len(db.samples)
        assert sum(b["scored_case_count"] for b in briefs) == len(db.scored)

        first = client.get("/cases", params={"limit": 5}).json()
        second = client.get("/cases", params={"limit": 5, "offset": 5}).json()
        assert first["total"] == second["total"] == len(db.cases)
        assert [c["case_id"] for c in first["items"] + second["items"]] == list(db.cases)[:10]
        assert client.get("/cases", params={"offset": len(db.cases)}).json()["items"] == []
        campaign_id = db.cases["case_08"].campaign_id
        samples = client.get("/cases", params={"campaign_id": campaign_id, "dataset": "sample"})
        expected = [r.case_id for r in db.samples.values() if r.campaign_id == campaign_id]
        assert samples.status_code == 200 and samples.json()["total"] == len(expected)
        entries = samples.json()["items"]
        assert [row["case_id"] for row in entries] == expected
        assert all(row["dataset"] == "sample" for row in entries)
        assert client.get(f"/campaigns/{campaign_id}").json() == db.briefs[campaign_id].model_dump(
            mode="json"
        )
        assert client.get("/cases/case_08").json() == db.samples["case_08"].model_dump(mode="json")
        assert_error(client.get("/cases?dataset=other"), 422, "invalid_request")
        assert_error(client.get("/cases?limit=101"), 422, "invalid_request")
        assert_error(client.get("/cases?campaign_id=unknown"), 404, "not_found")


def test_case_evidence_exposes_scoped_archived_records_without_running_decision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "REPORTS", tmp_path)
    app = api.create_app()
    with TestClient(app) as client:
        db: Store = app.state.agent.db
        own = client.get("/cases/case_131/evidence")
        peers = client.get("/cases/case_131/evidence?include_peers=true")
        assert own.status_code == peers.status_code == 200
        assert own.json()["graph"] == db.retrieve(db.scored["case_131"], False).model_dump(
            mode="json"
        )
        assert peers.json()["graph"] == db.retrieve(db.scored["case_131"], True).model_dump(
            mode="json"
        )
        assert all(a["ad_source"] == "campaign" for a in own.json()["graph"]["ads"].values())
        peer = next(
            key for key, ad in peers.json()["graph"]["ads"].items() if ad["ad_source"] == "peer"
        )
        assert peer not in own.json()["media"] and peers.json()["media"][peer]
        assert client.get(f"/cases/case_131/ads/{peer}/media/0").status_code == 200
        assert client.get("/runs").json()["total"] == 0


def test_image_carousel_video_ranges_and_case_scoping() -> None:
    with TestClient(api.create_app(batch=True)) as client:
        trace = Trace.model_validate_json(
            client.post("/decisions", json={"case_id": "case_08"}).content
        )
        assets = client.get("/cases/case_08/evidence").json()["media"]["ad_36"]
        assert assets == [{"index": n, "content_type": "image/jpeg"} for n in range(8)]
        delivery = next(d for d in trace.evidence.deliveries.values() if d.ad_id == "ad_36")
        for i in (0, 7):
            jpeg = client.get(f"/cases/case_08/ads/ad_36/media/{i}")
            assert jpeg.status_code == 200 and jpeg.headers["Content-Type"] == "image/jpeg"
            assert (
                hashlib.sha256(jpeg.content).hexdigest()
                == trace.inspections[delivery.delivery_id].assets[i].sha256
            )
        video = client.get("/cases/case_01/ads/ad_13/media/0", headers={"Range": "bytes=0-31"})
        assert video.status_code == 206 and video.headers["Content-Type"] == "video/mp4"
        assert video.headers["Content-Range"].startswith("bytes 0-31/")
        assert len(video.content) == 32 and b"ftyp" in video.content
        assert client.get("/cases/case_01/evidence").json()["media"]["ad_12"] == []
        assert_error(client.get("/cases/case_01/ads/ad_12/media/0"), 404, "not_found")
        assert_error(client.get("/cases/case_08/ads/ad_36/media/8"), 404, "not_found")
        assert_error(client.get("/cases/case_08/ads/ad_13/media/0"), 404, "not_found")
        assert_error(client.get("/cases/case_08/ads/ad_36/media/-1"), 422, "invalid_request")


def test_standalone_run_history_reopens_exact_decision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "REPORTS", tmp_path)
    with TestClient(api.create_app()) as client:
        created = client.post("/decisions", json={"case_id": "case_30"})
        assert created.status_code == 200
        trace = created.json()
        run_id = trace["run_id"]
        case_id = trace["plan"]["case_id"]
        matches = client.get("/runs?kind=standalone&limit=1").json()
        assert matches["total"] == 1
        assert matches["items"][0]["run_id"] == run_id
        assert client.get("/runs?kind=scored").json()["items"] == []
        info = client.get(f"/runs/{run_id}").json()
        assert info["cases"] == [
            {
                "case_id": case_id,
                "correlation_id": trace["correlation_id"],
                "timestamp": trace["timestamp"],
            }
        ]
        assert info["kind"] == "standalone" and not info["evaluated"]
        saved = client.get(f"/runs/{run_id}/cases/{case_id}")
        assert saved.status_code == 200 and saved.json() == trace
        assert saved.headers["X-Request-ID"] != created.headers["X-Request-ID"]
        assert_error(client.get(f"/runs/{run_id}/cases/case_08"), 404, "not_found")
        assert_error(client.get(f"/runs/{run_id}/output.csv"), 404, "not_found")
        assert_error(client.get(f"/evaluation?run_id={run_id}"), 404, "not_found")
        assert_error(client.get("/runs/invalid"), 422, "invalid_request")
        assert_error(client.get(f"/runs/{'0' * 32}"), 404, "not_found")


def test_batch_artifacts_and_legacy_evaluation_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "REPORTS", tmp_path)
    monkeypatch.setattr(batch, "REPORTS", tmp_path)
    monkeypatch.setattr(report, "REPORTS", tmp_path)
    assert asyncio.run(batch.run(sample=True)) == 37
    folder = tmp_path / "samples"
    run, data = published_run(folder, folder / "output.csv")
    with TestClient(api.create_app()) as client:
        assert_error(client.get(f"/evaluation?run_id={run.run_id}"), 404, "not_found")
        assert report.evaluate(sample=True) == 0
        listed = client.get("/runs?kind=sample").json()
        assert listed["total"] == 1 and listed["items"][0]["evaluated"]
        assert listed["items"][0]["csv_sha256"] == run.csv_sha256
        detail = client.get(f"/runs/{run.run_id}").json()
        assert len(detail["cases"]) == detail["case_count"] == 37
        selected = client.get(f"/runs/{run.run_id}/cases/case_08").json()
        assert selected["plan"]["case_id"] == "case_08" and selected["run_id"] == run.run_id
        archived = client.get(f"/evaluation?run_id={run.run_id}")
        assert archived.status_code == 200
        result = archived.json()
        assert result["passed"] == 37 and result["failed"] == 0
        assert [(r["case_id"], r["correlation_id"]) for r in result["verdicts"]] == [
            (r["case_id"], r["correlation_id"]) for r in detail["cases"]
        ]
        assert run.run_id in result["usage_report"]
        export = client.get(f"/runs/{run.run_id}/output.csv")
        assert export.status_code == 200 and export.content == data
        assert export.headers["Content-Type"].startswith("text/csv")
        assert run.run_id in export.headers["Content-Disposition"]
        with monkeypatch.context() as current:
            current.setattr(api, "REPORTS", folder)
            current.setattr(api, "ROOT", folder)
            legacy = client.get("/evaluation")
            assert legacy.status_code == 200
            assert legacy.json() == {"run_id": run.run_id, "report": result["report"]}

        archived_output = run.directory(folder) / "output.csv"
        archived_output.write_bytes(data + b"\n")
        assert_error(client.get(f"/runs/{run.run_id}/output.csv"), 404, "not_found")
        assert_error(client.get(f"/evaluation?run_id={run.run_id}"), 404, "not_found")
        archived_output.write_bytes(data)
        trace = run.directory(folder) / "trace.jsonl"
        trace.write_bytes(trace.read_bytes() + b"\n")
        assert_error(client.get(f"/runs/{run.run_id}/cases/case_08"), 404, "not_found")


def test_openapi_errors_match_existing_error_envelope() -> None:
    with TestClient(api.create_app(batch=True)) as client:
        schema = client.get("/openapi.json").json()
        bad = schema["paths"]["/decisions"]["post"]["responses"]["422"]
        assert bad["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")
        assert set(schema["components"]["schemas"]["ErrorResponse"]["properties"]) == {
            "error",
            "code",
            "id",
        }
        assert (
            "video/mp4"
            in schema["paths"]["/cases/{case_id}/ads/{ad_id}/media/{asset_index}"]["get"][
                "responses"
            ]["206"]["content"]
        )
        assert_error(
            client.post("/decisions", json={"case_id": "not a valid ID"}), 422, "invalid_request"
        )
