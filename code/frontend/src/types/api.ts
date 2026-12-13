export type DatasetKind = "sample" | "scored";
export type RunKind = "standalone" | "sample" | "scored";
export type Operator = "<=" | ">=";
export type Goal = "cost_per_outcome" | "max_confirmed_outcomes" | "net_value";
export type MetricState =
  "confirmed" | "pending" | "unavailable" | "partial_window" | "projected";
export type MediaContentType = "image/jpeg" | "video/mp4";

export interface HealthResponse {
  ready: boolean;
}

export interface ApiErrorBody {
  error: string;
  code: string;
  id: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface CampaignEntry {
  campaign_id: string;
  title: string;
  scored_case_count: number;
  sample_case_count: number;
}

export interface Brief {
  campaign_id: string;
  file: string;
  content: string;
}

export interface MarketingRequest {
  case_id: string;
  campaign_id: string;
  question: string;
  as_of: string;
  decision_deadline: string;
  budget_usd: number;
  objective: Goal;
  success_event: string;
  outcome_value_usd: number | null;
  incentive_cost_usd: number | null;
  secondary_metric: string;
  secondary_operator: Operator;
  secondary_limit_pct: number;
}

export interface CaseEntry extends MarketingRequest {
  dataset: DatasetKind;
}

export interface Ad {
  ad_id: string;
  campaign_id: string;
  ad_copy: string | null;
  cta: string | null;
  media_path: string;
  ad_source: "campaign" | "peer";
  brand: string;
}

export interface Scope {
  scope_id: string;
  case_id: string | null;
  country: string;
  region: string | null;
  audience: string;
  platform: string;
  channel: string;
  device: string | null;
  os: string | null;
  language: string | null;
  age_band: string | null;
  eligible: boolean | null;
  max_spend_usd: number | null;
}

export interface Delivery {
  delivery_id: string;
  scope_id: string;
  delivery_date: string;
  ad_id: string;
  impressions: number;
  clicks: number;
  interactions: number | null;
  video_starts: number | null;
  spend_usd: number;
}

export interface OutcomeReport {
  report_id: string;
  delivery_id: string;
  reported_on: string;
  settles_on: string | null;
  event: string;
  stage: "funnel" | "outcome";
  count: number | null;
  measurement_definition: string | null;
}

export interface SecondaryReport {
  report_id: string;
  delivery_id: string;
  reported_on: string;
  settles_on: string | null;
  metric: string;
  numerator: number | null;
  denominator: number | null;
  window_days: number;
}

export interface AdLimit {
  limit_id: string;
  scope_id: string;
  ad_id: string;
  max_spend_usd: number | null;
  remaining_capacity: number | null;
  effective_on: string;
  reported_on: string;
  reason: string;
}

export interface ComparisonArm {
  delivery_id: string;
  reported_on: string;
  comparison_id: string;
  arm_id: string;
  assignment_method: string;
  changed_element: string;
  held_fixed: string;
}

export interface VideoSegment {
  delivery_id: string;
  reported_on: string;
  segment_report_id: string;
  segment_start_ms: number;
  segment_end_ms: number;
  playbacks_at_start: number;
  playbacks_at_end: number;
  cta_clicks: number | null;
}

export interface Graph {
  request: MarketingRequest;
  brief: Brief;
  scopes: Record<string, Scope>;
  ads: Record<string, Ad>;
  deliveries: Record<string, Delivery>;
  outcomes: OutcomeReport[];
  reviews: SecondaryReport[];
  limits: AdLimit[];
  arms: ComparisonArm[];
  segments: VideoSegment[];
}

export interface AssetLink {
  index: number;
  content_type: MediaContentType;
}

export interface CaseEvidence {
  graph: Graph;
  media: Record<string, AssetLink[]>;
}

export interface EvidenceRef {
  source_id: string;
  detail: string;
  source: string;
}

export interface Allocation {
  ad_variant_id: string;
  scope: { scope_id: string };
  allocation_usd: number;
}

export interface MetricValue {
  name: string;
  value: number | null;
  unit: "USD" | "percent" | "count";
  status: MetricState;
}

export interface SecondaryCheck extends MetricValue {
  operator: Operator;
  limit: number;
  meets_limit: boolean | null;
  numerator: number | null;
  denominator: number | null;
  window_days: number | null;
  best_case_pct?: number | null;
  worst_case_pct?: number | null;
  tolerable_additional?: number | null;
}

export interface PerformanceRow {
  ad_variant_id: string;
  scope: { scope_id: string };
  delivery_ids: string[];
  spend_usd: number;
  qualifying_outcomes: number | null;
  outcome_status: MetricState;
  primary: MetricValue;
  secondary: SecondaryCheck;
  impressions: number;
  clicks: number;
  interactions: number | null;
  ctr_pct: number | null;
  engagement_pct: number | null;
  video_starts: number | null;
  funnel: Record<string, number | null>;
  conversion_pct: Record<string, number | null>;
  cost_per_outcome: number | null;
  outcomes_per_100_usd: number | null;
  contribution_per_unit: number | null;
  incentive_cost_usd?: number | null;
  net_contribution_per_unit?: number | null;
  net_per_dollar: number | null;
  projected_outcomes: number | null;
  quote_usd: number | null;
  evidence: string[];
  review_margin_pp: number | null;
  adverse_event_rate_pct: number | null;
  allowed_numerator: number | null;
  market: string;
  decision: string;
  available_usd: number;
}

export interface CreativeRecommendation {
  ad_variant_id: string | null;
  element: string;
  proposed_change: string;
  reference: string;
  evidence: string[];
}

export interface TestSlot {
  name: string;
  estimated_cost_usd: number;
  available_for_test_usd: number;
  fits_budget: boolean;
  required_per_arm?: number | null;
  available_per_arm?: number | null;
  daily_per_arm?: number | null;
  fits_inventory?: boolean | null;
  start?: string | null;
  review_days?: number | null;
  result_date?: string | null;
  deadline?: string | null;
  fits_deadline?: boolean | null;
  recommended?: boolean;
}

export interface Comparison {
  status: "analyzed" | "proposed";
  comparison_id: string | null;
  arms: string[];
  varied: string[];
  held_fixed: string[];
  finding?: string | null;
  decision_rule?: string | null;
  estimated_cost_usd?: number | null;
  available_for_test_usd?: number | null;
  fits_budget?: boolean | null;
  fits_deadline?: boolean | null;
  slots?: TestSlot[] | null;
  evidence: string[];
}

export interface Plan {
  case_id: string;
  allocations_json: Allocation[];
  unallocated_budget_usd: number;
  decision_metrics_json: PerformanceRow[];
  creative_recommendations_json: CreativeRecommendation[];
  comparisons_json: Comparison[];
  evidence_refs_json: EvidenceRef[];
  rationale: string;
}

export interface AssetInspection {
  sha256: string;
  width: number;
  height: number;
  cues: Record<string, string>;
}

export interface DeliveryInspection {
  assets: AssetInspection[];
  visible: string;
  copy_language: string;
  clearance: string | null;
  eligible: boolean;
  segments: string[];
  clearance_failures: string[];
}

export interface TraceStep {
  stage: string;
  detail: string;
}

export interface ModelUsage {
  provider: string;
  model: string;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_usd: number | null;
  calls: number;
  cue: number;
}

export interface Trace {
  run_id: string;
  correlation_id: string;
  timestamp: string;
  steps: TraceStep[];
  evidence: Graph;
  inspections: Record<string, DeliveryInspection>;
  usage: ModelUsage[];
  plan: Plan;
}

export interface RunCaseRef {
  case_id: string;
  correlation_id: string;
  timestamp: string;
}

export interface RunSummary {
  run_id: string;
  kind: RunKind;
  timestamp: string;
  case_count: number;
  evaluated: boolean;
  csv_sha256: string | null;
}

export interface RunDetail extends RunSummary {
  cases: RunCaseRef[];
}

export interface EvaluationReport {
  run_id: string;
  report: string;
}

export interface Verdict {
  case_id: string;
  correlation_id: string;
  verdict: "PASS" | "FAIL";
  detail: string;
}

export interface EvaluationDetail extends EvaluationReport {
  usage_report: string | null;
  passed: number;
  failed: number;
  verdicts: Verdict[];
}

export interface ApiMeta {
  requestId: string | null;
  runId: string | null;
  status: number;
}

export interface ApiResponseWithMeta<T> {
  data: T;
  meta: ApiMeta;
}
