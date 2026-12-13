"""Parse the published bytes, bind them to a trace and produce per-case verdicts."""

import csv
import io
import json
from collections import defaultdict
from collections.abc import Sequence

from backend.agent import Trace
from backend.domain import Plan
from backend.output import REPORTS, atomic, published_run, report_header, sha256
from backend.provider import Usage
from backend.store import DATA, ROOT, Store

from .checks import check


def parse(data: bytes, expected: list[str]) -> list[Plan]:
    if b"\r" in data or not data.endswith(b"\n"):
        raise ValueError("expected LF")
    reader = csv.DictReader(io.StringIO(data.decode("utf8"), newline=""))
    header = (DATA / "output.csv").read_text("utf8").strip().split(",")
    if reader.fieldnames != header:
        raise ValueError("incorrect columns")
    plans = []
    for row in reader:
        content: dict[str, object] = {}
        for k, v in row.items():
            if k.endswith("_json"):
                if "\n" in v:
                    raise ValueError("multiline JSON")
                val = json.loads(v)
                if not isinstance(val, list) or not all(isinstance(x, dict) for x in val):
                    raise ValueError("invalid array")
                content[k] = val
            else:
                content[k] = v
        plans.append(Plan.model_validate(content))
    if [x.case_id for x in plans] != expected or len(set(expected)) != len(expected):
        raise ValueError("case coverage")
    return plans


def usage_report(rows: list[Usage], count: int, digest: str, run_id: str | None = None) -> str:
    groups: dict[tuple[str, str], list[Usage]] = defaultdict(list)
    for row in rows:
        groups[row.provider, row.model].append(row)
    report = [
        "# Runtime usage",
        *([f"Run ID `{run_id}`"] if run_id else []),
        f"CSV SHA-256 `{digest}`",
        f"{count} requests. Development tooling is excluded.",
        "",
        "| Provider | Model | Calls | Input | Output | Tokens | Tokens/request "
        "| Cost USD | USD/request |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]

    estimated = False

    def cost(row: Usage) -> float | None:
        nonlocal estimated
        if (
            row.cost_usd is None
            and (row.provider, row.model) == ("OpenAI", "gpt-4o-mini")
            and row.input_tokens is not None
            and row.output_tokens is not None
        ):
            estimated = True
            return (row.input_tokens * 0.15 + row.output_tokens * 0.60) / 1_000_000
        return row.cost_usd

    def describe(provider: str, model: str, items: list[Usage]) -> str:
        calls = sum(x.calls for x in items)

        def fmt(values: Sequence[int | float | None], div: int = 1) -> str:
            if any(v is None for v in values):
                return "unavailable"
            return f"{sum(v for v in values if v is not None) / div:.8g}"

        inputs = [x.input_tokens for x in items]
        outputs = [x.output_tokens for x in items]
        costs = [cost(x) for x in items]
        return (
            f"| {provider} | {model} | {calls} | {fmt(inputs)} | {fmt(outputs)} | "
            f"{fmt(inputs + outputs)} | {fmt(inputs + outputs, count)} | "
            f"{fmt(costs)} | {fmt(costs, count)} |"
        )

    for key, items in groups.items():
        report.append(describe(*key, items))
    if not rows:
        report.append(describe("Local rules and verified media", "No model", []))
    report.append(describe("Overall", "All", rows))
    report.append("\nCalls include retries. Tokens and estimated costs cover returned usage only.")
    if estimated:
        report.append(
            "Missing GPT-4o mini costs were estimated retrospectively using "
            "[OpenAI list pricing](https://developers.openai.com/api/docs/models/gpt-4o-mini) "
            "of $0.15 per million input tokens and $0.60 per million output tokens. "
            "Assumes uncached input and standard service. Actual billing may differ. "
            "Provider and model are trace labels. The endpoint was not recorded."
        )
    return "\n".join(report) + "\n"


def evaluate(sample: bool = False) -> int:
    db = Store()
    try:
        folder = REPORTS / "samples" if sample else REPORTS
        output = (folder if sample else ROOT) / "output.csv"
        run, data = published_run(folder, output)
        plans = parse(data, list(db.samples if sample else db.scored))
        directory = run.directory(folder)
        trace = (directory / "trace.jsonl").read_bytes()
        if (
            run.case_count != len(plans)
            or sha256(trace) != run.trace_sha256
            or (directory / "output.csv").read_bytes() != data
        ):
            raise ValueError("archived artifacts do not match the current run")
        lines = [
            "# Campaign evaluation",
            report_header(run),
            "",
            "Checks cover cutoff, joins, citation details, asset references, metrics, "
            "eligibility, optimization, budget and the agent's controlled claim format. "
            "The evaluator checks comparison evidence and requested creative and test coverage. "
            "Open-ended interpretation, creative quality and statistical claims "
            "need human judgment.",
            "",
            "| Case | Verdict | Evidence and decision |",
            "|---|---|---|",
        ]
        failed = 0
        funded_cases = hold_cases = test_cases = change_cases = 0
        usage = []
        correlations = set()
        with io.BytesIO(trace) as stream:
            for plan, row in zip(plans, stream, strict=True):
                t = Trace.model_validate_json(row)
                if t.run_id != run.run_id or t.correlation_id in correlations:
                    raise ValueError("trace run or request ID mismatch")
                correlations.add(t.correlation_id)
                problems = check(db, db.cases[plan.case_id], t, plan)
                usage.extend(t.usage)
                if problems:
                    failed += 1
                if plan.allocations_json:
                    funded_cases += 1
                else:
                    hold_cases += 1
                if any(c.status == "proposed" for c in plan.comparisons_json):
                    test_cases += 1
                if any(
                    not (
                        c.proposed_change.startswith("Keep the served version.")
                        or c.proposed_change.startswith("Hold this placement")
                    )
                    for c in plan.creative_recommendations_json
                ):
                    change_cases += 1
                g = t.evidence
                detail = (
                    ", ".join(problems)
                    if problems
                    else (
                        f"{g.request.as_of}, {len(g.deliveries)} deliveries, "
                        f"{len(g.outcomes)} outcome/funnel reports, {len(g.reviews)} reviews, "
                        f"{len(g.arms)} assignments. "
                        f"{g.request.objective.value}, {len(plan.allocations_json)} bookings, "
                        f"${plan.unallocated_budget_usd:g} held."
                    )
                )
                lines.append(
                    f"| {plan.case_id} | {'FAIL' if problems else 'PASS'} | "
                    f"{detail} Trace {t.correlation_id} |"
                )
        total = len(plans)
        passed_count = total - failed
        pass_pct = (100.0 * passed_count / total) if total else 0.0
        lines.insert(
            5,
            f"Evaluation score: {passed_count}/{total} ({pass_pct:.1f}%) · "
            f"Funded: {funded_cases} · Full hold: {hold_cases} · "
            f"Proposed tests: {test_cases} · Creative edits/crops: {change_cases}.\n",
        )
        lines.append(f"\n{passed_count}/{total} passed.")
        verdicts = ("\n".join(lines) + "\n").encode()
        runtime = usage_report(usage, len(plans), run.csv_sha256, run.run_id).encode()
        atomic(directory / "usage_report.md", runtime)
        atomic(directory / "evaluation.md", verdicts)
        if published_run(folder, output)[0] == run:
            atomic(folder / "usage_report.md", runtime)
            atomic(folder / "evaluation.md", verdicts)
        print(lines[-1])
        return failed
    finally:
        db.close()
