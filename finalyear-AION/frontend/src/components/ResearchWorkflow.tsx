import { useEffect, useRef, useState } from "react";
import {
  authorizeResearch,
  cancelResearch,
  executeResearch,
  getResearchState,
  getPermissions,
  getResearchFeatureStatus,
  planResearch,
  socketUrl
} from "../services/api";
import type { ResearchPlanResponse, ResearchSource } from "../types/api";
import PermissionDialog, { type PermissionRequest } from "./PermissionDialog";

type StepStatus = "pending" | "active" | "completed" | "failed" | "waiting";
type ResearchEvent = {
  stage?: string;
  status?: string;
  message?: string;
  error?: string;
  permission?: PermissionRequest;
  saved_path?: string;
  stage_status?: string;
  sources?: ResearchSource[];
};
type ActivityStatus = "idle" | "running" | "waiting";

const STEPS = [
  { id: "GOAL_UNDERSTOOD", label: "Goal Understood" },
  { id: "RESEARCHING", label: "Researching" },
  { id: "COLLECTING_INFORMATION", label: "Collecting Information" },
  { id: "GENERATING_PDF", label: "Writing Research Paper" },
  { id: "REQUESTING_PERMISSION", label: "Requesting Permission" },
  { id: "SAVING_TO_DOWNLOADS", label: "Saving Document" },
  { id: "VERIFYING", label: "Verifying" },
  { id: "COMPLETED", label: "Completed" }
];

const INITIAL_STEPS = Object.fromEntries(
  STEPS.map((step) => [step.id, "pending" as StepStatus])
);

export default function ResearchWorkflow({
  onActivityChange = () => undefined,
  initialGoal,
  onCompleted
}: {
  onActivityChange?: (status: ActivityStatus) => void;
  /** When set (e.g. forwarded from the Assistant), the research starts automatically. */
  initialGoal?: string;
  onCompleted?: (savedPath: string) => void;
}) {
  const [goal, setGoal] = useState("");
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [workflow, setWorkflow] = useState<ResearchPlanResponse | null>(null);
  const [steps, setSteps] = useState<Record<string, StepStatus>>(INITIAL_STEPS);
  const [permission, setPermission] = useState<PermissionRequest | null>(null);
  const [permissions, setPermissions] = useState<Array<{ capability: string; scope: string; granted: boolean }>>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activity, setActivity] = useState<string[]>([]);
  const [sources, setSources] = useState<ResearchSource[]>([]);
  const socketRef = useRef<WebSocket | null>(null);
  const lastMessageRef = useRef<string | null>(null);
  const autoStartRef = useRef<string | null>(null);
  const completedRef = useRef<string | null>(null);

  useEffect(() => {
    getResearchFeatureStatus()
      .then(({ enabled: isEnabled }) => setEnabled(isEnabled))
      .catch((reason: unknown) => {
        setEnabled(false);
        setError(`Could not check research feature availability: ${String(reason)}`);
      });

    getPermissions()
      .then((response) => {
        const list = Array.isArray(response) ? response : response.value || [];
        setPermissions(list.map((item: { capability: string; resource_path?: string; scope?: string; granted: boolean }) => ({
          capability: item.capability,
          scope: item.resource_path || item.scope || "",
          granted: item.granted
        })));
      })
      .catch((reason: unknown) => {
        setError(`Could not load saved permissions: ${String(reason)}`);
      });

    return () => socketRef.current?.close();
  }, []);

  useEffect(() => {
    onActivityChange(busy ? "running" : permission ? "waiting" : "idle");
  }, [busy, permission, onActivityChange]);

  const log = (message: string) => {
    setActivity((current) => [`${new Date().toLocaleTimeString()} ${message}`, ...current].slice(0, 10));
  };

  const applyEvent = (event: ResearchEvent) => {
    if (event.message && event.message !== lastMessageRef.current) {
      lastMessageRef.current = event.message;
      log(event.message);
    }
    if (event.error) setError(event.error);
    if (event.saved_path && onCompleted && completedRef.current !== event.saved_path) {
      completedRef.current = event.saved_path;
      onCompleted(event.saved_path);
    }
    if (event.saved_path) {
      setWorkflow((current) => current ? { ...current, saved_path: event.saved_path || null, status: "COMPLETED" } : current);
    }

    if (event.stage === "FAILED") {
      setSteps((current) => {
        const active = Object.keys(current).find((id) => current[id] === "active" || current[id] === "waiting");
        return active ? { ...current, [active]: "failed" } : current;
      });
      setBusy(false);
      return;
    }
    if (event.stage === "CANCELLED") {
      setSteps((current) => ({
        ...current,
        REQUESTING_PERMISSION: current.REQUESTING_PERMISSION === "waiting" ? "failed" : current.REQUESTING_PERMISSION
      }));
      setBusy(false);
      return;
    }

    const stageIndex = STEPS.findIndex((step) => step.id === event.stage);
    if (stageIndex < 0) return;
    setSteps((current) => {
      const next = { ...current };
      for (let index = 0; index < stageIndex; index += 1) {
        if (next[STEPS[index].id] !== "failed") next[STEPS[index].id] = "completed";
      }
      const stepId = STEPS[stageIndex].id;
      if (event.status === "COMPLETED") next[stepId] = "completed";
      else if (event.status === "AWAITING_PERMISSION") next[stepId] = "waiting";
      else if (event.status === "FAILED") next[stepId] = "failed";
      else next[stepId] = "active";
      return next;
    });

    if (event.sources?.length) setSources(event.sources);
    if (event.permission) setPermission(event.permission);
    else if (event.stage === "REQUESTING_PERMISSION" && event.status !== "AWAITING_PERMISSION") {
      setPermission(null);
    }
    if (event.stage === "COMPLETED") {
      setWorkflow((current) => current ? { ...current, status: "COMPLETED" } : current);
      setBusy(false);
    }
  };

  const subscribe = async (workflowId: string): Promise<boolean> => {
    let url: string;
    try {
      url = await socketUrl(`/ws/research/${encodeURIComponent(workflowId)}`);
    } catch {
      return false; // fall back to status polling
    }
    return openSocket(url);
  };

  const openSocket = (url: string): Promise<boolean> => new Promise((resolve) => {
    const socket = new WebSocket(url);
    socketRef.current = socket;
    let opened = false;
    let settled = false;
    const timeout = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      socket.close();
      resolve(false);
    }, 2500);
    socket.onopen = () => {
      opened = true;
      settled = true;
      window.clearTimeout(timeout);
      resolve(true);
    };
    socket.onmessage = (message) => {
      try {
        applyEvent(JSON.parse(message.data) as ResearchEvent);
      } catch (reason) {
        setError(`Could not read workflow progress: ${String(reason)}`);
      }
    };
    socket.onerror = () => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timeout);
      resolve(false);
    };
    socket.onclose = () => {
      if (opened || settled) return;
      settled = true;
      window.clearTimeout(timeout);
      resolve(false);
    };
  });

  const startStatusPolling = (workflowId: string): (() => void) => {
    let stopped = false;
    let timer = 0;

    const poll = async () => {
      if (stopped) return;
      try {
        const state = await getResearchState(workflowId);
        const stage = state.stage || (
          state.status === "AWAITING_PERMISSION" ? "REQUESTING_PERMISSION" :
            state.status === "COMPLETED" ? "COMPLETED" :
              state.status === "FAILED" ? "FAILED" :
                state.status === "RUNNING" ? "RESEARCHING" : undefined
        );
        applyEvent({
          stage,
          status: state.stage_status || (
            state.status === "AWAITING_PERMISSION" ? "AWAITING_PERMISSION" : state.status
          ),
          message: state.message,
          error: state.error || undefined,
          saved_path: state.saved_path || undefined,
          sources: state.sources,
          permission: state.permission || (state.status === "AWAITING_PERMISSION" ? {
            action: "save_pdf",
            path: state.downloads_path,
            capability: "file_access",
            message: `AION needs permission to save the generated research document in ${state.downloads_path}.`
          } : undefined)
        });
        if (["COMPLETED", "FAILED", "CANCELLED"].includes(state.status) ||
            state.status === "AWAITING_PERMISSION") {
          stopped = true;
          return;
        }
      } catch (reason) {
        if (!stopped) {
          setError(`Could not read research progress: ${String(reason)}`);
          setBusy(false);
          stopped = true;
          return;
        }
      }
      if (!stopped) timer = window.setTimeout(poll, 700);
    };

    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  };

  useEffect(() => {
    if (initialGoal && initialGoal.trim()) {
      autoStartRef.current = initialGoal.trim();
      setGoal(initialGoal.trim());
    }
  }, [initialGoal]);

  useEffect(() => {
    if (autoStartRef.current && enabled && goal === autoStartRef.current && !busy) {
      autoStartRef.current = null;
      void handleStart();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [goal, enabled]);

  const handleStart = async () => {
    if (!goal.trim() || !enabled || busy) return;
    setBusy(true);
    setError(null);
    setPermission(null);
    setWorkflow(null);
    setSteps(INITIAL_STEPS);
    setActivity([]);
    setSources([]);
    lastMessageRef.current = null;
    try {
      const planned = await planResearch(goal.trim());
      setWorkflow(planned);
      setSteps((current) => ({ ...current, GOAL_UNDERSTOOD: "completed" }));
      log(`Understood research topic: ${planned.topic}`);
      const liveProgressAvailable = await subscribe(planned.workflow_id);
      if (!liveProgressAvailable) {
        log("Live progress stream unavailable; tracking progress through the status API.");
        startStatusPolling(planned.workflow_id);
      }
      const result = await executeResearch(planned.workflow_id);
      setWorkflow(result);
      if (result.sources?.length) setSources(result.sources);
      if (result.status === "AWAITING_PERMISSION") {
        setPermission(result.permission || {
          action: "save_pdf",
          path: result.downloads_path,
          capability: "file_access",
          message: `AION needs permission to save the generated research document in ${result.downloads_path}.`
        });
      } else if (result.status === "FAILED") {
        setError(result.error || "The research workflow failed.");
      }
      setBusy(false);
    } catch (reason) {
      setError(String(reason));
      log(`Research workflow failed: ${String(reason)}`);
      setBusy(false);
    }
  };

  const handleAllow = async (_capability: string, _scope: string, permanent: boolean) => {
    if (!workflow) return;
    setBusy(true);
    try {
      const result = await authorizeResearch(workflow.workflow_id, permanent);
      setWorkflow(result);
      setPermission(null);
      if (permanent) {
        setPermissions((current) => [
          ...current.filter((item) => !(item.capability === "file_access" && item.scope === workflow.downloads_path)),
          { capability: "file_access", scope: workflow.downloads_path, granted: true }
        ]);
      }
      if (result.status === "FAILED") setError(result.error || "The document could not be saved.");
      if (result.status !== "COMPLETED") setBusy(false);
    } catch (reason) {
      setError(String(reason));
      setBusy(false);
    }
  };

  const handleCancelPermission = async () => {
    if (!workflow) return;
    setBusy(true);
    try {
      const result = await cancelResearch(workflow.workflow_id);
      setWorkflow(result);
      setPermission(null);
      setBusy(false);
    } catch (reason) {
      setError(String(reason));
      setBusy(false);
    }
  };

  return (
    <>
      {permission && (
        <PermissionDialog
          permission={permission}
          currentPermissions={permissions}
          onAllow={handleAllow}
          onCancel={handleCancelPermission}
          loading={busy}
        />
      )}

      <section className="space-y-3" aria-label="Autonomous Research and Document Generation">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">Autonomous Research &amp; Documents</h2>
          <p className="mt-1 text-xs text-slate-400">
            Researches Wikipedia, scholarly indexes (OpenAlex, arXiv) and the public web, then writes an
            IEEE-style paper with citations. Say where to save it and whether you want PDF or Word.
          </p>
        </div>

        <textarea
          value={goal}
          onChange={(event) => setGoal(event.target.value)}
          rows={3}
          maxLength={1500}
          placeholder="Research artificial intelligence in cybersecurity and save the PDF in a new folder called Research on my desktop."
          className="w-full resize-none rounded-xl border border-line bg-panel2 px-3 py-2 text-sm text-slate-100 outline-none focus:border-neon"
          disabled={busy || enabled === false}
        />

        <button
          type="button"
          className="w-full rounded-lg bg-neon px-3 py-2 text-xs font-semibold text-slate-900 disabled:opacity-60"
          onClick={handleStart}
          disabled={!goal.trim() || busy || !enabled}
        >
          {enabled === null ? "Checking availability..." : busy ? "Working..." : "Research and Write Paper"}
        </button>

        {enabled === false && (
          <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
            Autonomous Research is disabled or unavailable. Set AION_RESEARCH_ENABLED=true and restart the backend.
          </p>
        )}

        {workflow && (
          <div className="rounded-xl border border-line bg-panel2 p-3">
            <p className="text-xs text-slate-300">
              Topic: <span className="font-semibold text-slate-100">{workflow.topic}</span>
            </p>
            {workflow.title && <p className="text-xs text-slate-400">Title: {workflow.title}</p>}
            <p className="mb-3 break-all text-xs text-slate-400">
              Output: {(workflow.output_format || "pdf").toUpperCase()} in {workflow.output_dir || workflow.downloads_path}
            </p>
            <ol className="space-y-2" aria-live="polite">
              {STEPS.map((step, index) => {
                const status = steps[step.id] || "pending";
                const marker = status === "completed" ? "✓" : status === "active" ? "…" : status === "waiting" ? "!" : status === "failed" ? "×" : `${index + 1}`;
                const color = status === "completed" ? "text-emerald-300" : status === "failed" ? "text-red-300" : status === "active" || status === "waiting" ? "text-neon" : "text-slate-500";
                return (
                  <li key={step.id} className={`flex items-center gap-2 text-xs ${color}`}>
                    <span className="flex h-5 w-5 items-center justify-center rounded-full border border-current text-[10px]">{marker}</span>
                    <span>{step.label}</span>
                    {status === "waiting" && <span className="text-slate-400">— approval needed</span>}
                  </li>
                );
              })}
            </ol>
          </div>
        )}

        {workflow?.saved_path && workflow.status === "COMPLETED" && (
          <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs">
            <p className="font-semibold text-emerald-200">Research paper created and verified</p>
            <p className="mt-1 break-all font-mono text-slate-100">{workflow.saved_path}</p>
          </div>
        )}

        {sources.length > 0 && (
          <div className="rounded-xl border border-line bg-panel2 p-3 text-xs">
            <p className="mb-2 font-semibold text-slate-100">Sources found ({sources.length})</p>
            <ol className="max-h-40 list-decimal space-y-1 overflow-auto pl-4 text-slate-300">
              {sources.map((source) => (
                <li key={source.url}>
                  <a href={source.url} target="_blank" rel="noreferrer noopener" className="text-neon hover:underline">
                    {source.title}
                  </a>
                  <span className="text-slate-500">
                    {" "}- {source.kind ?? "web"}{source.year ? `, ${source.year}` : ""}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        )}

        {error && <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-200">{error}</p>}

        {activity.length > 0 && (
          <div className="max-h-24 space-y-1 overflow-auto rounded-xl border border-line bg-[#0d1117] p-2 text-[11px] text-slate-400">
            {activity.map((entry, index) => <p key={`${index}-${entry}`}>{entry}</p>)}
          </div>
        )}
      </section>
    </>
  );
}
