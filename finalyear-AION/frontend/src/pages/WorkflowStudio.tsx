import { useEffect, useState } from "react";
import ResultView from "../components/ResultView";
import { Button, Card, ErrorNote, Field, PageHeader, RiskBadge, StatusText, inputClass } from "../components/ui";
import { useSecureAction } from "../hooks/useSecureAction";
import { runPlanFlow } from "../services/runPlan";
import { saveLearned, securityActions, sendJSON } from "../services/features";

// Actions reserved for internal workflows (research saving, undo) are not offered here.
const HIDDEN = new Set(["save_pdf", "save_document", "generate_research_pdf", "verify_research_pdf",
  "verify_research_document", "restore_item", "discard_created", "research_web", "collect_research_sources",
  "rename_file", "delete_file", "move_file", "copy_file"]);
const LIST_PARAMS = new Set(["files", "keep", "extensions", "categories"]);
const NUMBER_PARAMS = new Set(["max_results", "max_sentences", "max_passages", "top", "limit", "min_size_kb",
  "modified_within_days", "older_than_days", "min_size_mb", "max_size_mb"]);

type Step = { id: string; action: string; params: Record<string, string> };

export default function WorkflowStudio() {
  const secure = useSecureAction();
  const [catalog, setCatalog] = useState<any[]>([]);
  const [name, setName] = useState("My workflow");
  const [steps, setSteps] = useState<Step[]>([{ id: "step_1", action: "smart_search", params: { directory: "Downloads", extensions: "pdf" } }]);
  const [plan, setPlan] = useState<any>(null);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    securityActions().then((a) => setCatalog(a.filter((x) => !HIDDEN.has(x.action) && x.risk_level !== "BLOCKED")))
      .catch((e) => setError(String(e)));
  }, []);

  const spec = (action: string) => catalog.find((c) => c.action === action);
  const setStep = (i: number, patch: Partial<Step>) => {
    setSteps((s) => s.map((x, j) => (j === i ? { ...x, ...patch } : x)));
    setPlan(null);
  };

  function toTasks() {
    return steps.map((s) => {
      const parameters: Record<string, unknown> = {};
      for (const [k, raw] of Object.entries(s.params)) {
        const v = raw.trim();
        if (!v) continue;
        if (v.startsWith("@")) parameters[k] = `__from_${v.slice(1)}__`;          // @step_1 = output of step 1
        else if (LIST_PARAMS.has(k)) parameters[k] = v.split(/[\n,]+/).map((x) => x.trim()).filter(Boolean);
        else if (NUMBER_PARAMS.has(k)) parameters[k] = Number(v);
        else if (k === "recursive") parameters[k] = v.toLowerCase() !== "false";
        else parameters[k] = v;
      }
      return { id: s.id, action: s.action, agent: spec(s.action)?.agent || "FileAgent", parameters };
    });
  }

  async function doPlan() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setPlan(await sendJSON("/api/workflow/plan-tasks", { goal: name, tasks: toTasks() }));
    } catch (e: any) {
      setError(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }

  async function doRun() {
    if (!plan) return;
    setBusy(true);
    try {
      const out = await runPlanFlow(plan, secure);
      setResult(out);
      if (!out.data) setError(out.message);
    } catch (e: any) {
      setError(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      {secure.dialogs}
      <PageHeader title="Workflow Studio" subtitle="Build a multi-step workflow from AION's allowlisted actions. Use @step_1 as a value to pass a step's file results to a later step. The planner checks every step's permissions and risk before anything runs." />
      <div className="grid gap-4 xl:grid-cols-[1.1fr_1fr]">
        <Card title="Steps" actions={<Button small onClick={() => setSteps((s) => [...s, { id: `step_${s.length + 1}`, action: "list_directory", params: { directory: "Downloads" } }])}>+ Add step</Button>}>
          <Field label="Workflow name"><input value={name} onChange={(e) => setName(e.target.value)} className={inputClass} /></Field>
          <ol className="mt-3 space-y-3">
            {steps.map((s, i) => {
              const sp = spec(s.action);
              return (
                <li key={s.id} className="rounded-xl border border-line bg-panel2 p-3">
                  <div className="mb-2 flex items-center gap-2">
                    <span className="text-xs text-slate-400">{s.id}</span>
                    <select value={s.action} onChange={(e) => setStep(i, { action: e.target.value, params: {} })} className={`${inputClass} py-1`}>
                      {catalog.map((c) => <option key={c.action} value={c.action}>{c.action.replace(/_/g, " ")} · {c.agent}</option>)}
                    </select>
                    {sp && <RiskBadge level={sp.risk_level} />}
                    <Button small kind="danger" onClick={() => setSteps((x) => x.filter((_, j) => j !== i))} disabled={steps.length === 1}>✕</Button>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {(sp?.parameters || []).map((p: string) => (
                      <Field key={p} label={p.replace(/_/g, " ")}>
                        <input value={s.params[p] || ""} onChange={(e) => setStep(i, { params: { ...s.params, [p]: e.target.value } })}
                          className={`${inputClass} py-1`} placeholder={LIST_PARAMS.has(p) ? "comma separated or @step_1" : p.includes("dir") || p === "path" || p === "parent" ? "Downloads, Desktop\\x or full path" : ""} />
                      </Field>
                    ))}
                  </div>
                </li>
              );
            })}
          </ol>
          <div className="mt-3 flex gap-2">
            <Button kind="primary" onClick={doPlan} disabled={busy}>Check plan</Button>
            <Button kind="good" onClick={doRun} disabled={busy || !plan || plan.blocked}>Approve &amp; run</Button>
          </div>
          <div className="mt-2"><ErrorNote error={error} /></div>
        </Card>

        <Card title="Plan & results">
          {!plan ? <p className="text-xs text-slate-400">Press “Check plan” to see risk, permissions and security decisions for each step.</p> : (
            <div className="space-y-2 text-xs">
              <p className="text-slate-200">Overall risk <RiskBadge level={plan.risk_level} /></p>
              {plan.missing_permissions?.length > 0 && <p className="text-warn">Will ask for: {plan.missing_permissions.map((m: any) => `${m.capability} on ${m.scope}`).join("; ")}</p>}
              {plan.tasks.map((t: any) => {
                const r = result?.data?.results?.find((x: any) => x.task_id === t.id);
                return (
                  <div key={t.id} className="rounded-lg border border-line p-2">
                    <p className="flex items-center gap-2"><b className="text-slate-100">{t.id}</b> {t.action} <RiskBadge level={t.risk_level} />
                      <span className="ml-auto"><StatusText status={r?.status || (t.security_status === "BLOCKED" ? "FAILED" : null)} /></span></p>
                    {t.depends_on?.length > 0 && <p className="text-slate-500">after {t.depends_on.join(", ")}</p>}
                    {t.security_status === "BLOCKED" && <p className="text-bad">{t.security_reason}</p>}
                    {r?.error && <p className="text-bad">{r.error}</p>}
                    {r?.output && <ResultView action={r.action} output={r.output} />}
                  </div>
                );
              })}
              {result && <p className="text-slate-300">{result.message}{result.data?.undoable ? " · undo it from History" : ""}</p>}
              {result?.data?.learning_candidates?.[0] && (
                <Button small onClick={() => saveLearned(result.data.learning_candidates[0].signature, name)}>Save as learned workflow</Button>
              )}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
