import { apiFetch, socketUrl } from "./api";

/** Error carrying the HTTP status and parsed detail of a failed API call. */
export class ApiError extends Error {
  status: number;
  detail: any;
  constructor(status: number, detail: any) {
    super(typeof detail === "string" ? detail : detail?.reason || detail?.detail || `Request failed (${status})`);
    this.status = status;
    this.detail = detail;
  }
}

async function handle<T>(response: Response): Promise<T> {
  if (response.ok) return response.json() as Promise<T>;
  let detail: any = await response.text();
  try {
    detail = JSON.parse(detail).detail ?? detail;
  } catch {
    /* plain text */
  }
  throw new ApiError(response.status, detail);
}

export const getJSON = <T = any>(path: string) => apiFetch(path).then((r) => handle<T>(r));

export const sendJSON = <T = any>(path: string, body?: unknown, method = "POST") =>
  apiFetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body)
  }).then((r) => handle<T>(r));

// Tools (direct agent use) ---------------------------------------------------
export const runTool = (action: string, parameters: Record<string, unknown>, confirm = false) =>
  sendJSON("/api/tools/run", { action, parameters, confirm });

// Undo -----------------------------------------------------------------------
export const undoHistory = () => getJSON<any[]>("/api/undo/history");
export const undoPreview = (workflowId: string) => getJSON(`/api/undo/${encodeURIComponent(workflowId)}`);
export const undoWorkflow = (workflowId: string) => sendJSON(`/api/undo/${encodeURIComponent(workflowId)}`);

// Context ----------------------------------------------------------------------
export const getContext = () => getJSON("/api/context");
export const clearContext = () => sendJSON("/api/context", undefined, "DELETE");

// Learning ---------------------------------------------------------------------
export const learningCandidates = () => getJSON<{ candidates: any[]; suggestions: any[] }>("/api/learning/candidates");
export const learnedWorkflows = () => getJSON<any[]>("/api/learning/workflows");
export const saveLearned = (signature: string, name?: string) => sendJSON("/api/learning/learned", { signature, name });
export const dismissCandidate = (signature: string) => sendJSON("/api/learning/dismiss", { signature });
export const planLearned = (id: number) => sendJSON(`/api/learning/learned/${id}/plan`);
export const renameLearned = (id: number, name: string) => sendJSON(`/api/learning/learned/${id}/rename`, { name });
export const forgetLearned = (id: number) => sendJSON(`/api/learning/learned/${id}`, undefined, "DELETE");

// Schedules --------------------------------------------------------------------
export const listSchedules = () => getJSON<any[]>("/api/schedules");
export const createSchedule = (learned_id: number, interval_minutes: number) =>
  sendJSON("/api/schedules", { learned_id, interval_minutes });
export const toggleSchedule = (id: number, enabled: boolean) => sendJSON(`/api/schedules/${id}/toggle`, { enabled });
export const runScheduleNow = (id: number) => sendJSON(`/api/schedules/${id}/run`);
export const deleteSchedule = (id: number) => sendJSON(`/api/schedules/${id}`, undefined, "DELETE");

// Monitoring, agents, runs -----------------------------------------------------------
export const monitorOverview = () => getJSON("/api/monitor/overview");
export const listAgents = () => getJSON<any[]>("/api/agents");
export const workflowRuns = () => getJSON<any[]>("/api/workflow/runs");
export const monitorSocketUrl = () => socketUrl("/ws/monitor");

// Evaluation ---------------------------------------------------------------------
export const evaluationMetrics = () => getJSON("/api/evaluation/metrics");
export const runEvaluation = () => sendJSON("/api/evaluation/run");
export const latestEvaluation = () => getJSON("/api/evaluation/latest");

// Security -----------------------------------------------------------------------
export const securityActions = () => getJSON<any[]>("/api/security/actions");

// Voice (done by the AION backend) ---------------------------------------------
export type VoiceStatus = {
  language: string; replies: boolean; home_city: string; hands_free: boolean; speaking?: boolean;
  engine?: "online" | "offline";
  offline?: { installed: boolean; model: string; size_mb: number; state: string; error: string | null; folder: string };
  languages: Record<string, string>;
  microphone: { available: boolean; name: string | null; error?: string };
  voices: string[]; spoken_language_available: boolean; privacy: string;
};
export const voiceStatus = () => getJSON<VoiceStatus>("/api/voice/status");
export const saveVoiceSettings = (settings: { language?: string; replies?: boolean; home_city?: string; hands_free?: boolean; engine?: string }) =>
  sendJSON<VoiceStatus>("/api/voice/settings", settings);
