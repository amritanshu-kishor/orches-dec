import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { UploadCloud, ArrowRight } from "lucide-react";
import { PageContainer } from "@/components/layout/PageContainer";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { batches, type BatchInput, type Preview } from "@/services/api/batches";
import { BatchReview, History, Issues } from "./Results";

const names: Record<string, string> = {
  as_of: "Evidence cutoff",
  decision_deadline: "Decision deadline",
  budget_usd: "Budget (USD)",
  secondary_limit_pct: "Secondary limit (%)",
  secondary_operator: "Limit operator",
  success_event: "Qualifying outcome",
  evidence_case_id: "Archive case ID",
  outcome_value_usd: "Outcome value (USD)",
  incentive_cost_usd: "Incentive cost (USD)",
  case_id: "Client case ID",
  campaign_id: "Campaign ID",
};
export function ProcessingPage() {
  const [params] = useSearchParams();
  const id = params.get("batchId");
  return (
    <PageContainer>
      <div className="flex flex-wrap justify-between items-center gap-3">
        <h2 className="text-2xl font-medium">
          {id ? "Batch results" : "Process campaigns"}
        </h2>
        <div className="flex gap-4 text-sm underline underline-offset-4">
          {id && <Link to="/processing">New batch</Link>}
          <Link to="/campaigns">Explore campaign evidence</Link>
        </div>
      </div>
      {id ? <BatchReview id={id} key={id} /> : <ImportForm />}
      <History />
    </PageContainer>
  );
}

function ImportForm() {
  const navigate = useNavigate();
  const cache = useQueryClient();
  const [input, setInput] = useState<BatchInput>({ source: "upload" });
  const [preview, setPreview] = useState<Preview>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [drag, setDrag] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [key, setKey] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const start = useMutation({
    mutationFn: (validated: Preview) => batches.start(input, validated, key),
    retry: false,
    onSuccess: (batch) => {
      cache.setQueryData(["batch", batch.run_id], batch);
      void cache.invalidateQueries({ queryKey: ["batch-list"] });
      void navigate("/processing?batchId=" + batch.run_id);
    },
  });
  async function validate(next: BatchInput, file?: File) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setInput(next);
    setError("");
    setLoading(true);
    setConfirm(false);
    start.reset();
    if (!next.mapping) setPreview(undefined);
    try {
      if (file) {
        if (
          !/\.csv$/i.test(file.name) ||
          ![
            "",
            "text/csv",
            "application/csv",
            "text/plain",
            "application/vnd.ms-excel",
          ].includes(file.type)
        )
          throw new Error("Choose a .csv file.");
        if (file.size === 0 || file.size > 1048576)
          throw new Error("Choose a non-empty file up to 1 MiB.");
        let content: string;
        try {
          content = new TextDecoder("utf-8", {
            fatal: true,
            ignoreBOM: true,
          }).decode(await file.arrayBuffer());
        } catch {
          throw new Error("Save the CSV as UTF-8 and try again.");
        }
        if (controller.signal.aborted) return;
        next = { source: "upload", filename: file.name, content };
        setInput(next);
      }
      if (next.source === "upload" && !next.content) return;
      const result = await batches.validate(next, controller.signal);
      if (!controller.signal.aborted) {
        setPreview(result);
        setKey(crypto.randomUUID().replaceAll("-", ""));
      }
    } catch (err) {
      if (!controller.signal.aborted) setError((err as Error).message);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }
  function pick(files: FileList) {
    if (files.length !== 1) {
      request.current?.abort();
      setLoading(false);
      setPreview(undefined);
      setError("Choose one CSV containing all your cases.");
      return;
    }
    void validate({ source: "upload" }, files[0]);
  }
  return (
    <div className="space-y-5 text-sm">
      <div className="source-picker inline-flex max-w-full flex-wrap gap-1 rounded-xl border bg-surface p-1">
        {(["upload", "sample", "scored"] as const).map((source) => (
          <Button
            key={source}
            aria-pressed={source === input.source}
            variant={source === input.source ? "default" : "ghost"}
            onClick={() => void validate({ source })}
          >
            {source === "upload"
              ? "Upload CSV"
              : source === "sample"
                ? "Challenge samples"
                : "Scored requests"}
          </Button>
        ))}
      </div>
      {input.source === "upload" && (
        <>
          <label
            className={
              "dropzone block cursor-pointer rounded-2xl border border-dashed py-12 px-5 text-center focus-within:ring-2 " +
              (drag
                ? "bg-surface-secondary border-accent"
                : "bg-surface border-border hover:border-accent")
            }
            onDragOver={(event) => {
              event.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDrag(false);
              pick(event.dataTransfer.files);
            }}
          >
            <input
              className="sr-only"
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => {
                if (e.target.files?.length) pick(e.target.files);
                e.target.value = "";
              }}
            />
            <span className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl border bg-bg">
              <UploadCloud className="h-6 w-6" strokeWidth={1.6} />
            </span>
            <span className="block break-all text-base font-medium">
              {input.filename || "Drop a campaign CSV here"}
            </span>
            <span className="mt-3 inline-block rounded-lg bg-accent px-4 py-2 text-xs font-medium text-accent-foreground">
              {input.filename ? "Choose another file" : "Browse files"}
            </span>
            <span className="mt-2 block text-xs text-text-secondary">
              UTF-8 · Up to 1 MiB · 500 cases
            </span>
          </label>
          <p className="text-text-secondary">
            Match each row to a campaign and archive case. For a custom case ID,
            map the archive ID separately. Use YYYY-MM-DD for dates.
          </p>
        </>
      )}
      {loading && <p role="status">Checking requests and evidence…</p>}
      {error && (
        <p role="alert" className="border-l-2 border-accent pl-3">
          {error}
        </p>
      )}
      {preview && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-surface p-5">
            <div>
              <h3 className="font-medium">
                {preview.valid} valid · {preview.invalid} rejected
              </h3>
              <p className="mt-1 text-xs text-text-secondary">
                {preview.filename} · {preview.headers.length} columns ·{" "}
                {preview.valid + preview.invalid} rows
              </p>
            </div>
            <Button
              disabled={!preview.valid || loading || !!error || start.isPending}
              onClick={() => setConfirm(true)}
            >
              Review and start <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
          <details open={input.source === "upload"} className="space-y-3">
            <summary className="cursor-pointer font-medium">
              Preview first rows
            </summary>
            <div className="overflow-auto rounded-lg border">
              <table className="batch-table">
                <thead>
                  <tr>
                    {preview.headers.map((h) => (
                      <th key={h}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preview.preview.map((row, i) => (
                    <tr key={i}>
                      {row.map((cell, j) => (
                        <td key={j} className="max-w-64 truncate" title={cell}>
                          {cell || "—"}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
          {input.source === "upload" && (
            <section className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h3 className="font-medium">Column mapping</h3>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    void validate({
                      ...input,
                      mapping: Object.fromEntries(
                        preview.fields
                          .filter((f) => preview.headers.includes(f))
                          .map((f) => [f, f]),
                      ),
                    })
                  }
                >
                  Use challenge column names
                </Button>
              </div>
              <p className="text-xs text-text-secondary">
                Required fields are marked *. Objectives use cost_per_outcome,
                max_confirmed_outcomes or net_value. Enter percentage limits
                from 0 to 100.
              </p>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {preview.fields.map((field) => {
                  const map = input.mapping ?? preview.mapping;
                  return (
                    <label
                      key={field}
                      className="flex min-w-0 flex-col gap-1 text-xs capitalize"
                    >
                      {names[field] ?? field.replaceAll("_", " ")}{" "}
                      {preview.required.includes(field) ? "*" : ""}
                      <select
                        className="batch-select"
                        value={map[field] ?? ""}
                        onChange={(e) => {
                          const mapping = Object.fromEntries(
                            Object.entries(map).filter(
                              ([name]) => name !== field,
                            ),
                          );
                          if (e.target.value) mapping[field] = e.target.value;

                          void validate({ ...input, mapping });
                        }}
                      >
                        <option value="">Unmapped</option>
                        {preview.headers.map((header) => (
                          <option key={header} value={header}>
                            {header}
                          </option>
                        ))}
                      </select>
                    </label>
                  );
                })}
              </div>
              {preview.missing.length > 0 && (
                <p role="alert">
                  Missing required columns — {preview.missing.join(", ")}
                </p>
              )}
              {preview.warnings.map((w) => (
                <p key={w}>{w}</p>
              ))}
            </section>
          )}
          <Issues preview={preview} />
          <Dialog
            open={confirm}
            onClose={() => {
              if (!start.isPending) setConfirm(false);
            }}
            title="Start campaign processing?"
            description={
              preview.filename +
              " · " +
              String(preview.valid) +
              " valid cases will run through the agent and evaluator. " +
              String(preview.invalid) +
              " rejected rows will stay in the validation report."
            }
            footer={
              <>
                <Button
                  variant="outline"
                  disabled={start.isPending}
                  onClick={() => setConfirm(false)}
                >
                  Cancel
                </Button>
                <Button
                  disabled={start.isPending}
                  onClick={() => start.mutate(preview)}
                >
                  {start.isPending ? "Starting…" : "Start batch"}
                </Button>
              </>
            }
          >
            {start.error && <p role="alert">{start.error.message}</p>}
          </Dialog>
        </>
      )}
    </div>
  );
}
