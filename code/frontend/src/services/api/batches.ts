import type { Goal, Page, Trace } from "@/types/api";
import { apiRequest, apiRequestWithMeta, buildApiUrl } from "./client";
import { parseApiError } from "./errors";

export interface BatchInput {
  source: "upload" | "sample" | "scored";
  filename?: string;
  content?: string;
  mapping?: Record<string, string>;
}
export interface Preview {
  filename: string;
  headers: string[];
  fields: string[];
  required: string[];
  mapping: Record<string, string>;
  preview: string[][];
  missing: string[];
  warnings: string[];
  rejected: { row: number; case_id: string; errors: string[] }[];
  valid: number;
  invalid: number;
  input_sha256: string;
  preview_sha256: string;
}
export interface Result {
  row: number;
  case_id: string;
  evidence_case_id: string;
  campaign_id: string;
  objective: Goal;
  correlation_id: string;
  status: "pending" | "running" | "completed" | "failed";
  error: string | null;
  allocated_usd: number | null;
  unallocated_usd: number | null;
  decision: string | null;
  verdict: "PASS" | "FAIL" | null;
  passed: string[];
  failures: string[];
  warnings: string[];
  references: string[];
  trace_sha256: string | null;
}
export interface Summary {
  run_id: string;
  source: BatchInput["source"];
  filename: string;
  timestamp: string;
  status: "running" | "completed" | "partial" | "failed";
  total: number;
  pending: number;
  completed: number;
  failed: number;
  passed: number;
  rejected: number;
}
export interface Batch extends Summary {
  validation: Preview;
  results: Result[];
}
const route = (id: string) => "/batches/" + encodeURIComponent(id);
export const batches = {
  validate: (body: BatchInput, signal: AbortSignal) =>
    apiRequest<Preview>("/batches/validate", { method: "POST", body, signal }),
  async start(input: BatchInput, preview: Preview, key: string) {
    const response = await apiRequestWithMeta<Batch>("/batches", {
      method: "POST",
      body: {
        ...input,
        preview_sha256: preview.preview_sha256,
        submission_id: key,
        confirmed: true,
      },
    });
    if (
      response.meta.runId !== response.data.run_id ||
      response.data.validation.preview_sha256 !== preview.preview_sha256
    )
      throw new Error("Batch confirmation mismatch");
    return response.data;
  },
  list: (offset: number, signal: AbortSignal) =>
    apiRequest<Page<Summary>>("/batches", {
      params: { limit: 10, offset },
      signal,
    }),
  matching: (digest: string, signal: AbortSignal) =>
    apiRequest<Page<Summary>>("/batches", {
      params: { preview_sha256: digest, limit: 10 },
      signal,
    }),
  async get(id: string, signal: AbortSignal) {
    const response = await apiRequestWithMeta<Batch>(route(id), { signal });
    if (response.data.run_id !== id || response.meta.runId !== id)
      throw new Error("Invalid run reference");
    return response.data;
  },
  async trace(id: string, row: Result, signal: AbortSignal) {
    const response = await apiRequestWithMeta<Trace>(
      route(id) + "/cases/" + encodeURIComponent(row.case_id),
      { signal },
    );
    if (
      response.data.run_id !== id ||
      response.data.correlation_id !== row.correlation_id ||
      response.data.plan.case_id !== row.evidence_case_id
    )
      throw new Error("Invalid saved decision");
    return response;
  },
  async download(run: Batch, selection?: string[]) {
    const response = await fetch(buildApiUrl(route(run.run_id) + "/export"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_ids: selection }),
    });
    if (!response.ok) throw await parseApiError(response);
    const blob = await response.blob();
    const digest = await crypto.subtle.digest(
      "SHA-256",
      await blob.arrayBuffer(),
    );
    const hash = Array.from(new Uint8Array(digest), (v) =>
      v.toString(16).padStart(2, "0"),
    ).join("");
    if (
      response.headers.get("X-Run-ID") !== run.run_id ||
      response.headers.get("X-Content-SHA256") !== hash
    )
      throw new Error("Export integrity check failed");
    const link = document.createElement("a");
    link.download =
      (run.source === "upload" ? "client-results" : run.source) +
      "-" +
      run.run_id +
      ".csv";
    link.href = URL.createObjectURL(blob);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  },
};
