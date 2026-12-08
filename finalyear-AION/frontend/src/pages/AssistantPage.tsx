import Icon from "../components/Icon";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import ResearchWorkflow from "../components/ResearchWorkflow";
import ResultView from "../components/ResultView";
import { Button, RiskBadge, StatusText, shortPath } from "../components/ui";
import { useSecureAction } from "../hooks/useSecureAction";
import { speak, useVoice } from "../hooks/useVoice";
import { approveWorkflow, executeWorkflow, planWorkflow, socketUrl } from "../services/api";
import { dismissCandidate, saveLearned, undoWorkflow } from "../services/features";

type Task = {
  id: string; action: string; agent: string; parameters: Record<string, unknown>;
  requires_confirmation?: boolean; risk_level?: string | null; security_status?: string | null; security_reason?: string | null;
};
type Plan = {
  intent?: string; workflow_id: string; goal: string; tasks: Task[]; risk_level?: string | null; blocked?: boolean;
  missing_permissions?: Array<{ capability: string; scope: string; task_id?: string }>; context_used?: boolean;
};
type Result = { task_id: string; action?: string; agent?: string; status: string; message: string; error?: string | null; output?: any };
type Msg =
  | { id: number; kind: "user"; text: string }
  | { id: number; kind: "aion"; text: string; tone?: "info" | "warn" | "error" }
  | { id: number; kind: "plan"; plan: Plan; state: "ready" | "running" | "done" | "cancelled"; progress: Record<string, string>;
      results?: Result[]; undoable?: boolean; undone?: string; candidates?: any[] }
  | { id: number; kind: "undo"; workflowId: string; steps: any[]; state: "ready" | "done"; result?: any }
  | { id: number; kind: "research"; goal: string };
// Omit that distributes over the union, so each message kind keeps its own fields.
type NewMsg = Msg extends infer M ? (M extends Msg ? Omit<M, "id"> : never) : never;

const EXAMPLES = [
  "Play some music",
  "Open WhatsApp",
  "Volume to 40",
  "Remind me in 10 minutes to check the oven",
  "Weather in Chennai",
  "Add milk and eggs to my shopping list",
  "How is my PC doing?",
  "Organize my Downloads",
  "Find duplicate files in Downloads",
  "Compare electric cars and petrol cars",
  "Undo that",
];

let nextId = 1;

export default function AssistantPage() {
  const [messages, setMessages] = useState<Msg[]>([{
    id: 0, kind: "aion",
    text: "Hi, I'm AION. Tell me what to do on this PC - type or press the microphone. I show you the plan, ask for any permission I need, and every change can be undone.",
  }]);
  const [goal, setGoal] = useState("");
  const [busy, setBusy] = useState(false);
  const secure = useSecureAction();
  const bottom = useRef<HTMLDivElement | null>(null);

  // Braces matter: newer browsers return a Promise from scrollIntoView, and React
  // would try to call any returned value as a cleanup function.
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const add = (m: NewMsg) => {
    const id = nextId++;
    setMessages((prev) => [...prev, { ...m, id } as Msg]);
    return id;
  };
  const update = (id: number, patch: Partial<Msg>) =>
    setMessages((prev) => prev.map((m) => (m.id === id ? ({ ...m, ...patch } as Msg) : m)));
  const say = (text: string, tone: "info" | "warn" | "error" = "info") => {
    add({ kind: "aion", text, tone });
    if (tone !== "error") speak(text);
  };

  const submit = useCallback(async (text: string) => {
    const g = text.trim();
    if (!g || busy) return;
    setGoal("");
    add({ kind: "user", text: g });
    setBusy(true);
    try {
      const res: any = await planWorkflow(g);
      if (res.intent === "clarify") say(res.message, "warn");
      else if (res.intent === "research") {
        say("This is a research request. I'll search scholarly and public sources and write a cited paper.");
        add({ kind: "research", goal: g });
      } else if (res.intent === "undo") {
        if (!res.undo?.steps?.length) say("There is nothing to undo.", "warn");
        else add({ kind: "undo", workflowId: res.undo.workflow_id, steps: res.undo.steps, state: "ready" });
      } else {
        add({ kind: "plan", plan: res, state: "ready", progress: {} });
        speak(`I planned ${res.tasks.length} step${res.tasks.length === 1 ? "" : "s"}: ${res.goal}.`);
      }
    } catch (e: any) {
      say(`I could not plan that: ${e.message || e}`, "error");
    } finally {
      setBusy(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy]);

  const voice = useVoice(useCallback((text: string) => void submit(text), [submit]));

  async function runPlan(msg: Extract<Msg, { kind: "plan" }>) {
    const plan = msg.plan;
    if (plan.blocked) {
      say("This plan is blocked by the security policy: " +
        plan.tasks.filter((t) => t.security_status === "BLOCKED").map((t) => t.security_reason).join("; "), "error");
      return;
    }
    const risky = plan.tasks.filter((t) => t.requires_confirmation);
    if (risky.length) {
      const target = String(risky[0].parameters.path ?? risky[0].parameters.source ?? `${risky.length} item(s): ${risky[0].action}`);
      if (!(await secure.confirm(target))) return say("Cancelled. Nothing was changed.");
    }
    if (plan.missing_permissions?.length && !(await secure.grantAll(plan.missing_permissions, plan.tasks[0]?.action))) {
      return say("Cancelled because a permission was not granted. Nothing was changed.");
    }
    update(msg.id, { state: "running" });
    let socket: WebSocket | null = null;
    try {
      socket = new WebSocket(await socketUrl(`/ws/workflow/${plan.workflow_id}`));
      socket.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === "task" && data.task_id) {
          setMessages((prev) => prev.map((m) => m.id === msg.id && m.kind === "plan"
            ? { ...m, progress: { ...m.progress, [data.task_id]: data.status } } : m));
        }
      };
      await new Promise((r) => setTimeout(r, 150));
    } catch {
      /* progress is optional */
    }
    try {
      await approveWorkflow(plan.workflow_id, true);
      const out = await executeWorkflow(plan.workflow_id, true, risky.length > 0);
      const results: Result[] = out.results || [];
      const ok = results.filter((r) => r.status === "COMPLETED" || r.status === "RECOVERED").length;
      update(msg.id, { state: "done", results, undoable: out.undoable, candidates: out.learning_candidates });
      const summary = results.find((r) => r.output?.message)?.output?.message;
      speak(ok === results.length ? `Done. ${summary || ""}` : `${ok} of ${results.length} steps succeeded.`);
    } catch (e: any) {
      update(msg.id, { state: "ready" });
      say(`Execution failed: ${e.message || e}`, "error");
    } finally {
      socket?.close();
    }
  }

  async function undo(workflowId: string, onDone: (r: any) => void) {
    try {
      const result = await secure.run("undo", () => undoWorkflow(workflowId));
      if (result) {
        onDone(result);
        speak(result.message || "Undone.");
      }
    } catch (e: any) {
      say(`Undo failed: ${e.message || e}`, "error");
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void submit(goal);
  };

  return (
    <div className="flex h-[calc(100vh-2rem)] flex-col">
      {secure.dialogs}
      <div className="flex-1 space-y-3 overflow-auto pr-1">
        {messages.map((m) => (
          <MessageView key={m.id} msg={m} onRun={runPlan}
            onCancel={(id) => update(id, { state: "cancelled" })}
            onUndo={(wf, id) => undo(wf, (r) => update(id, m.kind === "plan" ? { undone: r.message } : { state: "done", result: r }))}
            onSaveCandidate={async (c, id) => {
              await saveLearned(c.signature);
              update(id, { candidates: [] });
              say(`Saved "${c.name}" as a learned workflow. Find it under Learned Workflows.`);
            }}
            onDismissCandidate={async (c, id) => {
              await dismissCandidate(c.signature);
              update(id, { candidates: [] });
            }}
          />
        ))}
        <div ref={bottom} />
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        {EXAMPLES.map((e) => (
          <button key={e} onClick={() => void submit(e)} disabled={busy}
            className="rounded-full border border-line px-3 py-1 text-[11px] text-slate-300 hover:border-neon/60">{e}</button>
        ))}
      </div>
      <form onSubmit={onSubmit} className="mt-2 flex items-end gap-2 rounded-card border border-line bg-panel p-2">
        <textarea value={voice.listening && voice.interim ? voice.interim : goal} onChange={(e) => setGoal(e.target.value)} rows={2}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void submit(goal); } }}
          placeholder={voice.listening ? "Listening..." : "Tell AION what to do (Enter to send, Shift+Enter for a new line)"}
          className="flex-1 resize-none bg-transparent px-2 py-1 text-sm text-slate-100 outline-none" />
        <button type="button" onClick={voice.toggle} title={voice.supported ? "Push to talk" : "Voice input not supported in this browser"}
          className={`h-10 w-10 rounded-full border text-lg ${voice.listening ? "animate-pulse border-bad text-bad" : "border-line text-slate-300 hover:border-neon"}`}
          aria-label={voice.listening ? "Stop listening" : "Start voice input"}>
          <Icon name={voice.listening ? "stop" : "mic"} size={18} />
        </button>
        <Button kind="primary" type="submit" disabled={busy || !goal.trim()}>{busy ? "Planning..." : "Send"}</Button>
      </form>
      {voice.error && <p className="mt-1 text-[11px] text-warn">{voice.error}</p>}
    </div>
  );
}

function MessageView({ msg, onRun, onCancel, onUndo, onSaveCandidate, onDismissCandidate }: {
  msg: Msg;
  onRun: (m: Extract<Msg, { kind: "plan" }>) => void;
  onCancel: (id: number) => void;
  onUndo: (workflowId: string, id: number) => void;
  onSaveCandidate: (c: any, id: number) => void;
  onDismissCandidate: (c: any, id: number) => void;
}) {
  if (msg.kind === "user") {
    return <div className="ml-auto max-w-[75%] rounded-2xl rounded-br-sm bg-neon/15 px-3 py-2 text-sm text-slate-100">{msg.text}</div>;
  }
  if (msg.kind === "aion") {
    const tone = msg.tone === "error" ? "border-bad/50 text-bad" : msg.tone === "warn" ? "border-warn/50 text-warn" : "border-line text-slate-200";
    return <div className={`max-w-[80%] rounded-2xl rounded-bl-sm border bg-panel px-3 py-2 text-sm ${tone}`}>{msg.text}</div>;
  }
  if (msg.kind === "research") {
    return <div className="max-w-[90%] rounded-card border border-line bg-panel p-4"><ResearchWorkflow initialGoal={msg.goal} /></div>;
  }
  if (msg.kind === "undo") {
    return (
      <div className="max-w-[85%] rounded-card border border-line bg-panel p-3 text-xs text-slate-300">
        <p className="mb-2 font-semibold text-slate-100">Undo the last workflow ({msg.steps.length} step{msg.steps.length === 1 ? "" : "s"})</p>
        <ul className="mb-2 space-y-0.5">{msg.steps.slice(0, 12).map((s: any, i: number) => <li key={i}>↶ {s.description}</li>)}</ul>
        {msg.state === "ready" ? (
          <Button kind="primary" onClick={() => onUndo(msg.workflowId, msg.id)}>Undo now</Button>
        ) : <p className="text-neon">{msg.result?.message}</p>}
      </div>
    );
  }
  const { plan } = msg;
  return (
    <div className="max-w-[92%] rounded-card border border-line bg-panel p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <p className="text-sm font-semibold text-slate-100">{plan.goal}</p>
        <RiskBadge level={plan.risk_level} />
        {plan.context_used && <span className="rounded-full border border-neon/50 px-2 text-[10px] text-neon">uses earlier result</span>}
      </div>
      <ol className="space-y-2">
        {plan.tasks.map((t, i) => {
          const result = msg.results?.find((r) => r.task_id === t.id);
          const live = msg.progress[t.id];
          return (
            <li key={t.id} className="rounded-lg border border-line/70 bg-panel2 p-2">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="text-slate-500">{i + 1}.</span>
                <span className="font-semibold text-slate-100">{t.action.replace(/_/g, " ")}</span>
                <span className="text-slate-500">· {t.agent}</span>
                <RiskBadge level={t.risk_level} />
                <span className="ml-auto"><StatusText status={result?.status || live || null} /></span>
              </div>
              <p className="mt-0.5 truncate text-[11px] text-slate-500">
                {Object.entries(t.parameters).filter(([, v]) => v !== null && v !== "").slice(0, 3)
                  .map(([k, v]) => `${k}: ${Array.isArray(v) ? `${v.length} item(s)` : shortPath(String(v))}`).join(" · ")}
              </p>
              {t.security_status === "BLOCKED" && <p className="text-[11px] text-bad">Blocked: {t.security_reason}</p>}
              {result && (
                <div className="mt-1">
                  {result.error && <p className="text-[11px] text-bad">{result.error}</p>}
                  {result.output ? <ResultView action={result.action} output={result.output} /> :
                    !result.error && <p className="text-[11px] text-slate-400">{result.message}</p>}
                </div>
              )}
            </li>
          );
        })}
      </ol>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {msg.state === "ready" && (
          <>
            <Button kind="primary" onClick={() => onRun(msg)} disabled={plan.blocked}>Approve &amp; run</Button>
            <Button onClick={() => onCancel(msg.id)}>Cancel</Button>
            {(plan.missing_permissions?.length ?? 0) > 0 && (
              <span className="text-[11px] text-warn">Needs permission: {plan.missing_permissions!.map((m) => `${m.capability} on ${shortPath(m.scope)}`).join(", ")}</span>
            )}
          </>
        )}
        {msg.state === "running" && <span className="text-xs text-neon">Running…</span>}
        {msg.state === "cancelled" && <span className="text-xs text-slate-400">Cancelled - nothing was changed.</span>}
        {msg.state === "done" && msg.undoable && !msg.undone && (
          <Button onClick={() => onUndo(plan.workflow_id, msg.id)}>↶ Undo these changes</Button>
        )}
        {msg.undone && <span className="text-xs text-neon">↶ {msg.undone}</span>}
      </div>
      {msg.candidates && msg.candidates.length > 0 && (
        <div className="mt-3 rounded-lg border border-neon/40 bg-neon/5 p-2 text-xs text-slate-200">
          <p>{msg.candidates[0].message}</p>
          <div className="mt-2 flex gap-2">
            <Button small kind="primary" onClick={() => onSaveCandidate(msg.candidates![0], msg.id)}>Save as shortcut</Button>
            <Button small onClick={() => onDismissCandidate(msg.candidates![0], msg.id)}>Not now</Button>
          </div>
        </div>
      )}
    </div>
  );
}

