import type {
  ApiResponseWithMeta,
  Brief,
  CampaignEntry,
  CaseEntry,
  CaseEvidence,
  DatasetKind,
  EvaluationDetail,
  EvaluationReport,
  HealthResponse,
  MarketingRequest,
  Page,
  RunDetail,
  RunKind,
  RunSummary,
  Trace,
} from "@/types/api";
import {
  apiDownloadBlob,
  apiRequest,
  apiRequestWithMeta,
  buildApiUrl,
} from "./client";

export const api = {
  getHealth: (signal?: AbortSignal) =>
    apiRequestWithMeta<HealthResponse>("/health", { signal }),

  getReady: (signal?: AbortSignal) =>
    apiRequestWithMeta<HealthResponse>("/ready", { signal }),

  getCampaigns: (signal?: AbortSignal) =>
    apiRequest<CampaignEntry[]>("/campaigns", { signal }),

  getCampaign: (campaignId: string, signal?: AbortSignal) =>
    apiRequest<Brief>(`/campaigns/${encodeURIComponent(campaignId)}`, {
      signal,
    }),

  getCases: (
    params: {
      campaign_id?: string;
      dataset?: DatasetKind;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal,
  ) => apiRequest<Page<CaseEntry>>("/cases", { params, signal }),

  getCase: (caseId: string, signal?: AbortSignal) =>
    apiRequest<MarketingRequest>(`/cases/${encodeURIComponent(caseId)}`, {
      signal,
    }),

  getCaseEvidence: (
    caseId: string,
    includePeers = false,
    signal?: AbortSignal,
  ) =>
    apiRequest<CaseEvidence>(`/cases/${encodeURIComponent(caseId)}/evidence`, {
      params: { include_peers: includePeers },
      signal,
    }),

  getMediaUrl: (caseId: string, adId: string, assetIndex: number): string =>
    buildApiUrl(
      `/cases/${encodeURIComponent(caseId)}/ads/${encodeURIComponent(adId)}/media/${assetIndex}`,
    ),

  runDecision: (caseId: string): Promise<ApiResponseWithMeta<Trace>> =>
    apiRequestWithMeta<Trace>("/decisions", {
      method: "POST",
      body: { case_id: caseId },
    }),

  getRuns: (
    params: {
      kind?: RunKind;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal,
  ) => apiRequest<Page<RunSummary>>("/runs", { params, signal }),

  getRunDetail: (runId: string, signal?: AbortSignal) =>
    apiRequest<RunDetail>(`/runs/${encodeURIComponent(runId)}`, { signal }),

  getRunCaseTrace: (runId: string, caseId: string, signal?: AbortSignal) =>
    apiRequestWithMeta<Trace>(
      `/runs/${encodeURIComponent(runId)}/cases/${encodeURIComponent(caseId)}`,
      { signal },
    ),

  downloadRunOutputCsv: (runId: string) =>
    apiDownloadBlob(`/runs/${encodeURIComponent(runId)}/output.csv`),

  getCurrentEvaluation: (signal?: AbortSignal) =>
    apiRequest<EvaluationReport>("/evaluation", { signal }),

  getRunEvaluation: (runId: string, signal?: AbortSignal) =>
    apiRequest<EvaluationDetail>("/evaluation", {
      params: { run_id: runId },
      signal,
    }),
};
