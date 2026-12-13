import { useBatch } from "./useBatch";
import {
  ArrowUpRight,
  FileSpreadsheet,
  Download,
  CheckCircle2,
} from "lucide-react";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api/endpoints";
import {
  batches,
  type Result,
  type Preview,
  type Batch,
} from "@/services/api/batches";
import { Button } from "@/components/ui/button";
import { formatTimestamp, formatUsd } from "@/lib/utils";
import { LoadingPanel } from "@/components/shared/StateViews";

export function Issues({ preview }: { preview: Preview }) {
  if (!preview.invalid) return null;
  return (
    <details open className="space-y-3 text-sm">
      <summary className="cursor-pointer font-medium">
        Rejected rows ({preview.invalid})
      </summary>
      <div className="max-h-72 overflow-auto rounded-lg border">
        <table className="batch-table">
          <thead>
            <tr>
              <th>CSV row</th>
              <th>Case</th>
              <th>Validation errors</th>
            </tr>
          </thead>
          <tbody>
            {preview.rejected.map((issue) => (
              <tr key={issue.row}>
                <td>{issue.row}</td>
                <td>{issue.case_id || "Missing"}</td>
                <td>{issue.errors.join(" · ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export function History({ evaluation = false }: { evaluation?: boolean }) {
  const [offset, setOffset] = useState(0);
  const list = useQuery({
    queryKey: ["batch-list", offset],
    queryFn: ({ signal }) => batches.list(offset, signal),
    refetchInterval: (q) =>
      q.state.data?.items.some((item) => item.pending) ? 2000 : false,
  });
  if (list.error) return <p role="alert">{list.error.message}</p>;
  if (!list.data) return <LoadingPanel rows={2} />;
  const { items, total, limit } = list.data;
  return (
    <section className="space-y-3 border-t pt-5 text-sm">
      <h3 className="font-medium">Batch history</h3>
      {items.length === 0 && (
        <p className="text-text-secondary">
          No browser batches yet.{" "}
          <Link className="underline" to="/processing">
            Process campaigns
          </Link>
        </p>
      )}
      {items.map((row) => (
        <Link
          className="history-entry grid grid-cols-[auto_1fr_auto] items-center gap-3 rounded-lg border p-3 sm:grid-cols-[auto_1fr_auto_auto]"
          key={row.run_id}
          to={(evaluation ? "/runs" : "/processing") + "?batchId=" + row.run_id}
        >
          <FileSpreadsheet size={18} className="text-text-secondary" />
          <span className="min-w-0">
            <span className="block truncate font-medium">{row.filename}</span>
            <span className="text-xs text-text-secondary">
              {row.source} · {row.total} cases · {row.status}
            </span>
          </span>
          <span className="col-start-2 row-start-2 text-xs text-text-secondary sm:col-start-auto sm:row-start-auto">
            {formatTimestamp(row.timestamp)} ·{" "}
            <span className="font-mono">{row.run_id.slice(0, 8)}</span>
          </span>
          <ArrowUpRight size={16} aria-hidden="true" />
        </Link>
      ))}
      {total > limit && (
        <div className="flex gap-3">
          <Button
            size="sm"
            disabled={!offset}
            onClick={() => setOffset(offset - limit)}
          >
            Previous
          </Button>
          <Button
            size="sm"
            disabled={offset + limit >= total}
            onClick={() => setOffset(offset + limit)}
          >
            Next
          </Button>
        </div>
      )}
    </section>
  );
}

export function BatchReview({
  id,
  evaluation = false,
}: {
  id: string;
  evaluation?: boolean;
}) {
  const query = useBatch(id);
  const digest = query.data?.validation.preview_sha256;
  const matches = useQuery({
    queryKey: ["batch-list", "matching", digest],
    queryFn: ({ signal }) => batches.matching(digest ?? "", signal),
    enabled: !!digest && query.data?.pending === 0,
    refetchOnMount: "always",
  });
  if (query.error) return <p role="alert">{query.error.message}</p>;
  if (!query.data) return <LoadingPanel />;
  const batch = query.data;
  const newer = matches.data?.items.find(
    (run) =>
      run.status === "completed" &&
      run.passed === run.total &&
      new Date(run.timestamp) > new Date(batch.timestamp),
  );
  const outcome = batch.pending
    ? "Evaluation in progress"
    : batch.completed > batch.passed
      ? "Evaluation failed"
      : batch.failed
        ? "Evaluation incomplete"
        : "All submitted cases passed";
  return (
    <section className="space-y-5 text-sm">
      {newer && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-accent bg-surface-secondary p-4"
        >
          <span>
            This is an earlier run. A newer verified run uses the same input and
            mapping.
          </span>
          <Link
            className="inline-flex items-center gap-2 font-medium underline underline-offset-4"
            to={"/processing?batchId=" + newer.run_id}
          >
            Open newer results <ArrowUpRight size={15} />
          </Link>
        </div>
      )}
      <div className="space-y-3 rounded-xl border bg-surface p-5">
        <div className="flex flex-wrap justify-between gap-3">
          <div>
            <h3 className="font-medium break-all">
              {batch.filename} · {batch.source}
            </h3>
            <p className="mt-1 break-all font-mono text-xs text-text-secondary">
              {batch.run_id}
            </p>
          </div>
          <Link
            className="underline underline-offset-4"
            to={(evaluation ? "/processing" : "/runs") + "?batchId=" + id}
          >
            {evaluation ? "View decisions and export" : "Open evaluator"}
          </Link>
        </div>
        <div
          className="h-1.5 overflow-hidden rounded bg-surface-secondary"
          role="progressbar"
          aria-label="Cases processed"
          aria-valuemin={0}
          aria-valuemax={batch.total}
          aria-valuenow={batch.total - batch.pending}
        >
          <div
            className="h-full bg-accent"
            style={{
              width:
                String((100 * (batch.total - batch.pending)) / batch.total) +
                "%",
            }}
          />
        </div>
        <p aria-live="polite" className="tabular-nums">
          {batch.pending ? "Processing" : "Finished"} · {batch.completed}{" "}
          completed · {batch.failed} failed · {batch.pending} remaining ·{" "}
          {batch.rejected} rejected
        </p>
        {evaluation && <h3 className="font-medium">{outcome}</h3>}
        <p className="text-text-secondary">
          {batch.passed} passed evaluation · {batch.completed - batch.passed}{" "}
          failed evaluation ·{" "}
          {batch.results.filter((r) => r.warnings.length).length} cases with
          warnings
        </p>
      </div>
      <Issues preview={batch.validation} />
      <Results batch={batch} evaluation={evaluation} archived={!!newer} />
    </section>
  );
}

function CaseLink({ row, id }: { row: Result; id: string }) {
  return row.trace_sha256 ? (
    <Link
      className="underline underline-offset-4"
      to={
        "/workbench?batchId=" +
        id +
        "&caseId=" +
        encodeURIComponent(row.case_id)
      }
    >
      {row.case_id}
    </Link>
  ) : (
    <>{row.case_id}</>
  );
}

function Checks({ row, id }: { row: Result; id: string }) {
  return (
    <details className="border-b py-3">
      <summary className="cursor-pointer font-medium">
        {row.case_id} · {row.verdict ?? row.status} · {row.warnings.length}{" "}
        warnings
      </summary>
      <div className="mt-3 space-y-2 pl-3 text-sm">
        {row.error && <p>{row.error}</p>}
        {row.passed.map((f) => (
          <p key={f}>Passed — {f}</p>
        ))}
        {row.failures.map((f) => (
          <p key={f}>Failed — {f}</p>
        ))}
        {row.warnings.map((w) => (
          <p key={w}>Warning — {w.replaceAll("_", " ")}</p>
        ))}
        {row.trace_sha256 && (
          <p>
            Decision and evidence · <CaseLink row={row} id={id} />
          </p>
        )}
        {row.references.length > 0 && (
          <details>
            <summary className="cursor-pointer">
              Evidence references ({row.references.length})
            </summary>
            <p className="mt-2 font-mono text-xs">
              {row.references.join(", ")}
            </p>
          </details>
        )}
        <p className="break-all font-mono text-xs text-text-secondary">
          Request {row.correlation_id}
        </p>
      </div>
    </details>
  );
}

function Results({
  batch,
  evaluation,
  archived,
}: {
  batch: Batch;
  evaluation: boolean;
  archived: boolean;
}) {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [verdict, setVerdict] = useState("");
  const [sort, setSort] = useState("row");
  const [desc, setDesc] = useState(false);
  const [page, setPage] = useState(0);
  const download = useMutation({
    mutationFn: (ids?: string[]) => batches.download(batch, ids),
  });
  const campaigns = useQuery({
    queryKey: ["campaigns"],
    queryFn: ({ signal }) => api.getCampaigns(signal),
  });
  const names = new Map(campaigns.data?.map((c) => [c.campaign_id, c.title]));
  const title = (r: Result) => names.get(r.campaign_id) ?? r.campaign_id;
  const rows = batch.results.filter(
    (r) =>
      (!status || r.status === status) &&
      (!verdict || (r.verdict ?? "unchecked") === verdict) &&
      [r.case_id, title(r), r.objective, r.decision]
        .join(" ")
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  const value = (r: Result) =>
    sort === "campaign"
      ? title(r)
      : sort === "case"
        ? r.case_id
        : sort === "allocated"
          ? r.allocated_usd
          : sort === "held"
            ? r.unallocated_usd
            : r.row;
  rows.sort((a, b) => {
    const x = value(a),
      y = value(b);
    if (x === null || y === null)
      return Number(x === null) - Number(y === null);
    return (
      (desc ? -1 : 1) *
      (typeof x === "number" && typeof y === "number"
        ? x - y
        : String(x).localeCompare(String(y), undefined, { numeric: true }))
    );
  });
  const index = Math.min(page, Math.max(0, Math.ceil(rows.length / 15) - 1));
  const visible = rows.slice(index * 15, index * 15 + 15);
  const disabled =
    !!batch.pending ||
    download.isPending ||
    (batch.source !== "upload" && !!batch.failed);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium">
          {evaluation ? "Evaluation report" : "Decisions"} ({rows.length})
        </h3>
        {!evaluation && (
          <div className="flex flex-wrap gap-2">
            {batch.source === "upload" && (
              <Button
                variant="outline"
                size="sm"
                disabled={disabled || !rows.length}
                onClick={() => download.mutate(rows.map((r) => r.case_id))}
              >
                Export filtered
              </Button>
            )}
            <Button
              size="sm"
              disabled={disabled}
              onClick={() => download.mutate(undefined)}
            >
              <Download size={15} />
              {download.isPending
                ? "Verifying CSV…"
                : archived
                  ? "Export earlier run"
                  : "Export all results"}
            </Button>
          </div>
        )}
      </div>
      {download.error && <p role="alert">{download.error.message}</p>}
      {download.isSuccess && (
        <p
          role="status"
          className="flex items-center gap-2 text-xs text-text-secondary"
        >
          <CheckCircle2 size={15} /> Verified CSV for run{" "}
          {batch.run_id.slice(0, 8)} ·{" "}
          {download.variables?.length ?? batch.total} cases
        </p>
      )}
      <div className="flex flex-wrap gap-2" onChange={() => setPage(0)}>
        <input
          aria-label="Search results"
          type="search"
          className="batch-select flex-1"
          placeholder="Search cases or campaigns"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          aria-label="Processing status"
          className="batch-select"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          <option value="">All statuses</option>
          {["pending", "running", "completed", "failed"].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
        <select
          aria-label="Verdict"
          className="batch-select"
          value={verdict}
          onChange={(e) => setVerdict(e.target.value)}
        >
          <option value="">All verdicts</option>
          {["PASS", "FAIL", "unchecked"].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
        <select
          aria-label="Sort by"
          className="batch-select"
          value={sort}
          onChange={(e) => setSort(e.target.value)}
        >
          <option value="row">Source order</option>
          <option value="case">Case ID</option>
          <option value="campaign">Campaign</option>
          <option value="allocated">Allocated</option>
          <option value="held">Held</option>
        </select>
        <Button variant="outline" onClick={() => setDesc(!desc)}>
          {desc ? "Descending" : "Ascending"}
        </Button>
      </div>
      {rows.length === 0 ? (
        <p>No matching cases</p>
      ) : evaluation ? (
        <div>
          {visible.map((r) => (
            <Checks key={r.case_id} row={r} id={batch.run_id} />
          ))}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <table className="batch-table">
            <thead>
              <tr>
                {[
                  "Case ID",
                  "Campaign & objective",
                  "Decision",
                  "Allocated",
                  "Held",
                  "Status",
                  "Verdict",
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => (
                <tr key={r.case_id}>
                  <td>
                    <CaseLink row={r} id={batch.run_id} />
                    <div className="text-text-secondary">Row {r.row}</div>
                  </td>
                  <td>
                    {title(r)}
                    <div className="text-text-secondary">
                      {r.objective.replaceAll("_", " ")}
                    </div>
                  </td>
                  <td>{r.error ?? r.decision ?? "Awaiting decision"}</td>
                  <td>{formatUsd(r.allocated_usd)}</td>
                  <td>{formatUsd(r.unallocated_usd)}</td>
                  <td>{r.status}</td>
                  <td>{r.verdict ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > 15 && (
        <div className="flex items-center justify-end gap-3">
          <Button
            variant="outline"
            size="sm"
            disabled={!index}
            onClick={() => setPage(index - 1)}
          >
            Previous
          </Button>{" "}
          Page {index + 1} of {Math.ceil(rows.length / 15)}{" "}
          <Button
            variant="outline"
            size="sm"
            disabled={(index + 1) * 15 >= rows.length}
            onClick={() => setPage(index + 1)}
          >
            Next
          </Button>
        </div>
      )}
    </div>
  );
}
