import { type ChangeEvent, useEffect, useMemo, useRef, useState } from "react";
import { approveWorkflow, executeWorkflow, grantPermission, planWorkflow, getPermissions } from "../services/api";
import PermissionDialog, { PermissionRequest } from "./PermissionDialog";
import DeleteConfirmDialog from "./DeleteConfirmDialog";
import ResearchWorkflow from "./ResearchWorkflow";

type ProgressEvent = { task_id?: string; status: string; message: string; error?: string };
type PlanTask = {
  id: string;
  action: string;
  agent: string;
  parameters: Record<string, unknown>;
  requires_confirmation?: boolean;
  risk_level?: string | null;
  security_status?: string | null;
  security_reason?: string | null;
};
type MissingPermission = { capability: string; scope: string; task_id?: string };
type PlanData = {
  workflow_id: string;
  goal: string;
  tasks: PlanTask[];
  required_capabilities: Record<string, string[]>;
  missing_permissions?: MissingPermission[];
  risk_level?: string | null;
  blocked?: boolean;
};
type TaskResult = { task_id: string; action?: string; status: string; message: string; error?: string | null };

export default function FloatingAssistant() {
  const [goal, setGoal] = useState("");
  const [plan, setPlan] = useState<PlanData | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [showDetails, setShowDetails] = useState(false);
  const [minimized, setMinimized] = useState(true);
  const [activeView, setActiveView] = useState<"workflow" | "research">("workflow");
  const [researchActivity, setResearchActivity] = useState<"idle" | "running" | "waiting">("idle");
  const [pendingPermission, setPendingPermission] = useState<PermissionRequest | null>(null);
  const [pendingDelete, setPendingDelete] = useState<{ path: string; type: "file" | "folder" } | null>(null);
  const [currentPermissions, setCurrentPermissions] = useState<Array<{ capability: string; scope: string; granted: boolean }>>([]);

  // Load initial permissions
  useEffect(() => {
    const loadPermissions = async () => {
      try {
        const perms = await getPermissions();
        // Handle both array and object responses
        const permArray = Array.isArray(perms) ? perms : perms.value || [];
        setCurrentPermissions(permArray.map((p: any) => ({
          capability: p.capability,
          scope: p.resource_path || p.scope,
          granted: p.granted
        })));
      } catch (err) {
        // Silently fail - permissions start empty
        console.log("Failed to load permissions:", err);
      }
    };
    loadPermissions();
  }, []);

  const iconState = useMemo(() => {
    if (busy || researchActivity === "running") return "EXECUTING";
    if (plan || researchActivity === "waiting") return "WAITING FOR PERMISSION";
    return "IDLE";
  }, [busy, plan, researchActivity]);

  const pushLog = (entry: string) =>
    setLog((prev: string[]) => [`${new Date().toLocaleTimeString()} ${entry}`, ...prev].slice(0, 40));

  const onPlan = async () => {
    console.log("onPlan called with goal:", goal);
    if (!goal.trim()) {
      console.log("Goal is empty, returning");
      return;
    }
    setBusy(true);
    try {
      console.log("Calling planWorkflow API...");
      const response = await planWorkflow(goal);
      console.log("API response received:", response);
      setPlan(response);
      onPlanReset();
      pushLog(
        response.blocked
          ? "Plan contains actions blocked by the security policy"
          : `Goal interpreted and workflow planned (risk: ${response.risk_level ?? "unknown"})`
      );
    } catch (error: any) {
      console.error("Planning error:", error);
      pushLog(`Planning failed: ${String(error)}`);
    } finally {
      setBusy(false);
    }
  };

  // Refs avoid stale state when the flow resumes after a dialog closes.
  const grantedThisRun = useRef<Set<string>>(new Set());
  const highRiskConfirmed = useRef(false);

  const onPlanReset = () => {
    grantedThisRun.current = new Set();
    highRiskConfirmed.current = false;
  };

  const onApproveAndRun = async () => {
    if (!plan) return;
    setBusy(true);

    try {
      if (plan.blocked) {
        const reasons = plan.tasks
          .filter((t) => t.security_status === "BLOCKED")
          .map((t) => `${t.action}: ${t.security_reason}`);
        pushLog(`Blocked by security policy - ${reasons.join("; ")}`);
        setBusy(false);
        return;
      }

      // 1. Explicit confirmation for HIGH-risk tasks (e.g. deletion).
      const highRisk = plan.tasks.find((t) => t.requires_confirmation);
      if (highRisk && !highRiskConfirmed.current) {
        const itemPath = String(highRisk.parameters.path ?? highRisk.parameters.source ?? highRisk.action);
        setPendingDelete({ path: itemPath, type: "file" });
        pushLog(`HIGH-risk step (${highRisk.action}) - awaiting confirmation`);
        setBusy(false);
        return;
      }

      // 2. Permissions the backend reported as missing for this plan.
      const missing = (plan.missing_permissions || []).find(
        (m) => !grantedThisRun.current.has(`${m.capability}|${m.scope}`)
      );
      if (missing) {
        const task = plan.tasks.find((t) => t.id === missing.task_id);
        setPendingPermission({
          action: task?.action || plan.tasks[0]?.action || "unknown",
          path: missing.scope,
          capability: missing.capability,
          message: `I need ${missing.capability} access to ${missing.scope} for this workflow`,
        });
        pushLog(`Permission required: ${missing.capability} on ${missing.scope}`);
        setBusy(false);
        return;
      }

      await executeWorkflowNow();
    } catch (error: any) {
      pushLog(`Workflow failed: ${String(error)}`);
      setBusy(false);
    }
  };

  const executeWorkflowNow = async () => {
    if (!plan) return;

    try {
      pushLog("Approving workflow...");
      await approveWorkflow(plan.workflow_id, true);

      pushLog("Executing workflow...");
      const result = await executeWorkflow(plan.workflow_id, true, highRiskConfirmed.current);
      const results: TaskResult[] = result.results || [];
      const succeeded = results.filter((r) => r.status === "COMPLETED" || r.status === "RECOVERED").length;
      for (const r of results) {
        pushLog(`${r.status}: ${r.action ?? r.task_id} - ${r.error || r.message}`);
      }
      pushLog(
        succeeded === results.length
          ? `Workflow completed: ${succeeded}/${results.length} tasks succeeded`
          : `Workflow did not complete: ${succeeded}/${results.length} tasks succeeded`
      );

      if (result.learning_candidates?.length) {
        pushLog("Workflow pattern detected for learning");
      }

      setGoal("");
      setPlan(null);
      onPlanReset();
    } catch (error: any) {
      pushLog(`Execution failed: ${String(error)}`);
    } finally {
      setBusy(false);
    }
  };

  const handlePermissionAllow = async (capability: string, scope: string, permanent: boolean) => {
    setBusy(true);
    try {
      pushLog(`Granting ${capability} access to ${scope}${permanent ? " (permanent)" : " (30 minutes)"}...`);
      await grantPermission(capability, [scope], permanent, 30);
      grantedThisRun.current.add(`${capability}|${scope}`);

      setCurrentPermissions([
        ...currentPermissions.filter((p) => !(p.capability === capability && p.scope === scope)),
        { capability, scope, granted: true },
      ]);

      pushLog(`Permission granted for ${capability}`);
      setPendingPermission(null);
      setTimeout(() => {
        onApproveAndRun();
      }, 300);
    } catch (error: any) {
      pushLog(`Failed to grant permission: ${String(error)}`);
      setBusy(false);
    }
  };

  const handlePermissionCancel = () => {
    setPendingPermission(null);
    pushLog("Permission denied. Workflow cancelled.");
    setBusy(false);
  };

  const handleDeleteConfirm = async () => {
    highRiskConfirmed.current = true;
    setPendingDelete(null);
    pushLog("High-risk step confirmed.");
    setTimeout(() => {
      onApproveAndRun();
    }, 100);
  };

  const handleDeleteCancel = () => {
    setPendingDelete(null);
    pushLog("Deletion cancelled. Workflow stopped.");
    setBusy(false);
  };

  return (
    <>
      {pendingPermission && (
        <PermissionDialog
          permission={pendingPermission}
          currentPermissions={currentPermissions}
          onAllow={handlePermissionAllow}
          onCancel={handlePermissionCancel}
          loading={busy}
        />
      )}

      {pendingDelete && (
        <DeleteConfirmDialog
          itemPath={pendingDelete.path}
          itemType={pendingDelete.type}
          onConfirm={handleDeleteConfirm}
          onCancel={handleDeleteCancel}
          loading={busy}
        />
      )}

      <div className="fixed bottom-6 right-6 z-40">
        {minimized ? (
          <button
            type="button"
            onClick={() => setMinimized(false)}
            className="flex items-center gap-2 rounded-full border border-[#5cc8ff]/40 bg-[#101b2a]/95 px-4 py-2 text-sm font-semibold text-slate-100 shadow-lg shadow-slate-950/40 transition hover:scale-[1.02]"
            aria-label="Open AION"
          >
            <span className="inline-flex h-2.5 w-2.5 rounded-full bg-emerald-400 shadow-[0_0_10px_rgba(52,211,153,0.9)]" />
            <span>AION</span>
          </button>
        ) : (
          <div className="w-[380px] max-w-[92vw] rounded-card border border-line bg-panel/95 shadow-float backdrop-blur">
            <div className="flex items-center justify-between rounded-t-card bg-gradient-to-r from-[#1e2d3f] via-[#163949] to-[#0c2231] px-4 py-3">
              <div>
                <p className="text-sm uppercase tracking-[0.2em] text-neon">AION</p>
                <p className="text-xs text-slate-300">State: {iconState}</p>
              </div>
              <button
                type="button"
                onClick={() => setMinimized(true)}
                className="rounded-full border border-line px-2 py-1 text-[10px] uppercase tracking-wide text-slate-300"
              >
                Minimize
              </button>
            </div>

            <div className="space-y-3 p-4">
              <div className="grid grid-cols-2 gap-2" role="tablist" aria-label="AION features">
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeView === "workflow"}
                  className={`rounded-lg border px-2 py-2 text-xs font-semibold ${
                    activeView === "workflow" ? "border-neon text-neon" : "border-line text-slate-400"
                  }`}
                  onClick={() => setActiveView("workflow")}
                >
                  Workflow
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeView === "research"}
                  className={`rounded-lg border px-2 py-2 text-xs font-semibold ${
                    activeView === "research" ? "border-neon text-neon" : "border-line text-slate-400"
                  }`}
                  onClick={() => setActiveView("research")}
                >
                  Research &amp; PDF
                </button>
              </div>

              <div hidden={activeView !== "workflow"}>
              <p className="text-sm text-slate-200">What would you like me to accomplish?</p>

              <textarea
                value={goal}
                onChange={(e: ChangeEvent<HTMLTextAreaElement>) => setGoal(e.target.value)}
                rows={3}
                placeholder="Type your goal..."
                className="w-full resize-none rounded-xl border border-line bg-panel2 px-3 py-2 text-sm text-slate-100 outline-none focus:border-neon"
              />

              <div className="flex gap-2">
                <button
                  className="rounded-lg bg-neon px-3 py-2 text-xs font-semibold text-slate-900 disabled:opacity-60"
                  onClick={onPlan}
                  disabled={busy}
                >
                  Plan Workflow
                </button>
                <button
                  className="rounded-lg border border-good px-3 py-2 text-xs font-semibold text-good disabled:opacity-60"
                  onClick={onApproveAndRun}
                  disabled={busy || !plan}
                >
                  Approve and Run
                </button>
                <button
                  className="rounded-lg border border-line px-3 py-2 text-xs text-slate-300"
                  onClick={() => setShowDetails((s: boolean) => !s)}
                >
                  {showDetails ? "Hide Details" : "View Details"}
                </button>
              </div>

              {plan && (
                <div className="rounded-xl border border-line bg-panel2 p-3 text-xs text-slate-300">
                  <p className="mb-2 font-semibold text-slate-100">Workflow Ready</p>
                  <p className="mb-2">Goal: {plan.goal}</p>
                  <ul className="space-y-1">
                    {plan.tasks.map((task: PlanTask) => (
                      <li key={task.id}>
                        - {task.action} via {task.agent}
                        {task.risk_level ? ` [${task.risk_level}]` : ""}
                        {task.security_status === "BLOCKED" ? ` - blocked: ${task.security_reason}` : ""}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="max-h-40 space-y-1 overflow-auto rounded-xl border border-line bg-[#0d1117] p-2 text-[11px] text-slate-400">
                {log.length === 0 ? <p>No execution log yet.</p> : log.map((entry: string) => <p key={entry}>{entry}</p>)}
              </div>

              {showDetails && (
                <div className="rounded-xl border border-line bg-panel2 p-3 text-xs text-slate-300">
                  <p className="font-semibold text-slate-100">Expanded View</p>
                  <p>Workflow history, memory, learning, and settings are available through API-backed pages.</p>
                </div>
              )}
              </div>

              <div hidden={activeView !== "research"}>
                <ResearchWorkflow onActivityChange={setResearchActivity} />
              </div>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
