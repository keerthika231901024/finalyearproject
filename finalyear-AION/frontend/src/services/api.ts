import type { PlanResponse, ResearchPlanResponse } from "../types/api";

export const API_BASE = "http://127.0.0.1:8000";
const WS_BASE = API_BASE.replace(/^http/, "ws");

// The backend issues a per-launch session token that must accompany every
// /api request (X-AION-Token) and WebSocket (?token=). It is fetched once and
// refreshed automatically if the backend restarts.
let tokenPromise: Promise<string> | null = null;

async function getSessionToken(): Promise<string> {
  if (!tokenPromise) {
    tokenPromise = fetch(`${API_BASE}/api/session`)
      .then(async (response) => {
        if (!response.ok) throw new Error(`AION session unavailable (${response.status})`);
        const data = await response.json();
        return data.token as string;
      })
      .catch((error) => {
        tokenPromise = null;
        throw error;
      });
  }
  return tokenPromise;
}

export async function apiFetch(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  const token = await getSessionToken();
  const headers = new Headers(init.headers);
  headers.set("X-AION-Token", token);
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (response.status === 401 && retry) {
    tokenPromise = null; // backend restarted with a new token
    return apiFetch(path, init, false);
  }
  return response;
}

export async function socketUrl(path: string): Promise<string> {
  const token = await getSessionToken();
  return `${WS_BASE}${path}?token=${encodeURIComponent(token)}`;
}

export async function planWorkflow(goal: string): Promise<PlanResponse> {
  const response = await apiFetch(`/api/workflow/plan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ goal })
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function getResearchFeatureStatus(): Promise<{ enabled: boolean }> {
  const response = await apiFetch(`/api/research/status`);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function planResearch(goal: string): Promise<ResearchPlanResponse> {
  const response = await apiFetch(`/api/research/plan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ goal })
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function executeResearch(workflowId: string): Promise<ResearchPlanResponse> {
  const response = await apiFetch(`/api/research/${encodeURIComponent(workflowId)}/execute`, {
    method: "POST"
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function getResearchState(workflowId: string): Promise<ResearchPlanResponse> {
  const response = await apiFetch(`/api/research/${encodeURIComponent(workflowId)}`);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function authorizeResearch(
  workflowId: string,
  permanent: boolean
): Promise<ResearchPlanResponse> {
  const response = await apiFetch(`/api/research/${encodeURIComponent(workflowId)}/authorize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ permanent })
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function cancelResearch(workflowId: string): Promise<ResearchPlanResponse> {
  const response = await apiFetch(`/api/research/${encodeURIComponent(workflowId)}/cancel`, {
    method: "POST"
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function grantPermission(
  capability: string,
  scopes: string[],
  persistent = true,
  ttlMinutes?: number
) {
  const response = await apiFetch(`/api/permissions/grant`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ capability, scopes, persistent, ttl_minutes: persistent ? null : ttlMinutes ?? 30 })
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function getPermissions() {
  const response = await apiFetch(`/api/permissions`);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function approveWorkflow(workflowId: string, approved = true) {
  const response = await apiFetch(`/api/workflow/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ workflow_id: workflowId, approved })
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function executeWorkflow(workflowId: string, approved = true, confirmHighRisk = false) {
  const response = await apiFetch(`/api/workflow/execute`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ workflow_id: workflowId, approved, confirm_high_risk: confirmHighRisk })
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function fetchHistory() {
  const response = await apiFetch(`/api/workflow/history`);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function fetchMemory() {
  const response = await apiFetch(`/api/memory`);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function savePreference(key: string, value: string) {
  const response = await apiFetch(`/api/memory/preferences`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key, value })
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function cancelWorkflow(workflowId: string) {
  const response = await apiFetch(`/api/workflow/${encodeURIComponent(workflowId)}/cancel`, { method: "POST" });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function fetchSecurityAudit(limit = 200) {
  const response = await apiFetch(`/api/security/audit?limit=${limit}`);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export async function revokePermissionById(permissionId: number) {
  const response = await apiFetch(`/api/permissions/${permissionId}/revoke`, { method: "POST" });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}
