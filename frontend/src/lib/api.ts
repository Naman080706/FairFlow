// Types and calls for the FairFlow API. Paths are proxied to the backend by Vite.

export type Flow = "purchase" | "subscription" | "cancellation" | "account_deletion";
export type ReviewStatus = "confirmed" | "false_positive" | "needs_review";
export type Confidence = "low" | "medium" | "high";

export type FlowRun = {
  id: number; flow: Flow; status: string; steps: number; stop_reason: string; effort: number;
  video: string | null; trace: string | null;
};
export type Audit = {
  id: number; url: string; flows: Flow[]; goal: string; status: "queued" | "running" | "done" | "failed";
  error: string | null; step_limit: number; time_limit_s: number; created_at: string; started_at: string | null; finished_at: string | null;
  llm_model: string; prompt_version: string; temperature: number; app_version: string;
  findings: number; findings_by_category: Record<string, number>;
  findings_by_confidence: Partial<Record<Confidence, number>>; flow_runs: FlowRun[];
};
export type Element = { id: number; text: string };
export type Action = { action: string; id?: number; text?: string; reason?: string } | null;
export type Step = {
  id: number; index: number; url: string; action: Action; prices: number[]; total: number | null;
  cart: { count: number | null; items: [string, number, number[]?][] }; screenshot: string;
};
export type FlowSteps = { flow_run_id: number; flow: Flow; steps: Step[] };
export type Finding = {
  id: number; step_id: number | null; ccpa_category: string; detector: string; confidence: Confidence;
  bbox: [number, number, number, number] | null; explanation: string; evidence: string[]; url: string | null;
  review_status: ReviewStatus; review_note: string;
};
export type Probe = {
  flow: Flow; step_id: number; url: string; elapsed_s: number; screenshots: string[];
  before: { text: string }[]; after_reload: { text: string }[]; fresh_context: { text: string }[];
};
export type Card = {
  key: string; name: string; status: "found" | "not_found" | "not_tested"; findings: number;
  confirmed: number; needs_review: number; note: string;
};
export type Progress = { flow: Flow; step: number; url: string; screenshot: string; log: string[] } | null;

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${r.status})`);
  }
  return r.json();
}

export const api = {
  audits: () => call<Audit[]>("/api/audits"),
  audit: (id: number) => call<Audit>(`/api/audits/${id}`),
  create: (body: { url: string; flows: Flow[]; goal: string; step_limit: number; time_limit_s: number; start: boolean }) =>
    call<Audit>("/api/audits", { method: "POST", body: JSON.stringify(body) }),
  start: (id: number) => call<Audit>(`/api/audits/${id}/start`, { method: "POST" }),
  stop: (id: number) => call(`/api/audits/${id}/stop`, { method: "POST" }),
  openLogin: (id: number) => call<{ open: boolean; saved: boolean }>(`/api/audits/${id}/session`, { method: "POST" }),
  loginStatus: (id: number) => call<{ open: boolean; saved: boolean }>(`/api/audits/${id}/session`),
  steps: (id: number) => call<FlowSteps[]>(`/api/audits/${id}/steps`),
  findings: (id: number) => call<Finding[]>(`/api/audits/${id}/findings`),
  probes: (id: number) => call<Probe[]>(`/api/audits/${id}/probes`),
  summary: (id: number) => call<Card[]>(`/api/audits/${id}/summary`),
  review: (id: number, review_status: ReviewStatus, review_note = "") =>
    call<Finding>(`/api/findings/${id}`, { method: "PATCH", body: JSON.stringify({ review_status, review_note }) }),
  report: (id: number) => call<{ pdf: string }>(`/api/audits/${id}/report`, { method: "POST" }),
  compare: (a: number, b: number) =>
    call<{ new: Finding[]; fixed: Finding[]; unchanged: Finding[] }>(`/api/compare?a=${a}&b=${b}`),
};

export const FLOW_LABELS: Record<Flow, string> = {
  purchase: "Purchase", subscription: "Subscription", cancellation: "Cancellation", account_deletion: "Account deletion",
};
export const CONFIDENCE_LABELS: Record<Confidence, string> = { low: "Low", medium: "Medium", high: "High" };
export const REVIEW_LABELS: Record<ReviewStatus, string> = {
  confirmed: "Confirmed", false_positive: "False positive", needs_review: "Needs review",
};
