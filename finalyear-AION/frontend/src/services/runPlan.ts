import { approveWorkflow, executeWorkflow } from "./api";
import { EMERGENCY } from "../components/DeleteConfirmDialog";

type SecureFlow = {
  confirm: (what: string) => Promise<boolean>;
  grantAll: (missing: Array<{ capability: string; scope: string }>, action: string) => Promise<boolean>;
};

/** Confirm HIGH-risk steps, request missing permissions, then approve and execute a plan. */
export async function runPlanFlow(plan: any, secure: SecureFlow): Promise<{ ok: boolean; message: string; data?: any }> {
  if (plan.blocked) {
    return { ok: false, message: "Blocked by the security policy: " +
      plan.tasks.filter((t: any) => t.security_status === "BLOCKED").map((t: any) => t.security_reason).join("; ") };
  }
  const risky = plan.tasks.filter((t: any) => t.requires_confirmation);
  if (risky.length) {
    const p = risky[0].parameters;
    const what = risky[0].action === "emergency_alert" ? EMERGENCY
      : risky[0].action === "send_whatsapp"
      ? `WhatsApp message to ${p.contact}: “${p.message}”`
      : String(p.path ?? p.source ?? `${risky[0].action} (${risky.length} step(s))`);
    if (!(await secure.confirm(what))) return { ok: false, message: "Cancelled. Nothing was changed." };
  }
  if (plan.missing_permissions?.length && !(await secure.grantAll(plan.missing_permissions, plan.tasks[0]?.action))) {
    return { ok: false, message: "A permission was not granted. Nothing was changed." };
  }
  await approveWorkflow(plan.workflow_id, true);
  const data = await executeWorkflow(plan.workflow_id, true, risky.length > 0);
  const results = data.results || [];
  const done = results.filter((r: any) => r.status === "COMPLETED" || r.status === "RECOVERED").length;
  return { ok: done === results.length, message: `${done}/${results.length} step(s) succeeded`, data };
}
