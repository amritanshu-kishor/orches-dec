"""Drive the same ASGI decisions route in process. Publish only a complete run."""

from uuid import uuid4

import httpx

from .agent import Trace
from .api import create_app
from .output import REPORTS, RunManifest, atomic, encode, sha256
from .store import ROOT, Store


async def run(sample: bool = False) -> int:
    run_id = uuid4().hex
    app = create_app(batch=True, run_id=run_id)
    async with app.router.lifespan_context(app):
        db: Store = app.state.agent.db
        ids = list(db.samples if sample else db.scored)
        traces = []
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local"
        ) as client:
            for key in ids:
                result = await client.post("/decisions", json={"case_id": key})
                if not result.is_success:
                    raise RuntimeError(
                        f"case {key} failed, request {result.headers.get('X-Request-ID')}"
                    )
                t = Trace.model_validate_json(result.content)
                if (
                    t.run_id != run_id
                    or result.headers.get("X-Run-ID") != run_id
                    or t.correlation_id != result.headers.get("X-Request-ID")
                ):
                    raise ValueError("decision is not bound to this run and request")
                traces.append(t)
        data = encode([trace.plan for trace in traces], ids)
        out = REPORTS / "samples" if sample else ROOT
        folder = out if sample else REPORTS
        if len({t.correlation_id for t in traces}) != len(ids):
            raise ValueError("duplicate request IDs")
        trace_data = b"".join(t.model_dump_json().encode() + b"\n" for t in traces)
        run = RunManifest(
            run_id=run_id,
            csv_sha256=sha256(data),
            trace_sha256=sha256(trace_data),
            case_count=len(ids),
        )
        directory = run.directory(folder)
        directory.mkdir(parents=True, exist_ok=False)
        atomic(directory / "trace.jsonl", trace_data)
        atomic(directory / "output.csv", data)
        atomic(directory / "manifest.json", run.model_dump_json().encode())
        atomic(out / "output.csv", data)
        atomic(folder / "current_run.json", run.model_dump_json().encode())
        return len(ids)
