import { useEffect, useState } from "react";
import { Button, Card, Empty, ErrorNote, PageHeader, fmtTime, inputClass } from "../components/ui";
import { useSecureAction } from "../hooks/useSecureAction";
import { runPlanFlow } from "../services/runPlan";
import {
  createSchedule, deleteSchedule, dismissCandidate, forgetLearned, learnedWorkflows, learningCandidates,
  listSchedules, planLearned, renameLearned, runScheduleNow, saveLearned, toggleSchedule,
} from "../services/features";

const INTERVALS = [
  { label: "Every hour", minutes: 60 }, { label: "Every 6 hours", minutes: 360 },
  { label: "Daily", minutes: 1440 }, { label: "Weekly", minutes: 10080 },
];

export default function LearnedPage() {
  const secure = useSecureAction();
  const [candidates, setCandidates] = useState<any[]>([]);
  const [suggestions, setSuggestions] = useState<any[]>([]);
  const [learned, setLearned] = useState<any[]>([]);
  const [schedules, setSchedules] = useState<any[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [interval, setIntervalChoice] = useState<Record<number, number>>({});

  const load = async () => {
    try {
      const [c, l, s] = await Promise.all([learningCandidates(), learnedWorkflows(), listSchedules()]);
      setCandidates(c.candidates);
      setSuggestions(c.suggestions);
      setLearned(l);
      setSchedules(s);
    } catch (e: any) {
      setError(e.message || String(e));
    }
  };
  useEffect(() => { void load(); }, []);

  const act = async (fn: () => Promise<any>, ok?: string) => {
    setError(null);
    try {
      await fn();
      if (ok) setNote(ok);
      await load();
    } catch (e: any) {
      setError(e.message || String(e));
    }
  };

  async function run(item: any) {
    setNote(null);
    try {
      const plan = await planLearned(item.id);
      const out = await runPlanFlow(plan, secure);
      setNote(`${item.name}: ${out.message}`);
      await load();
    } catch (e: any) {
      setError(e.message || String(e));
    }
  }

  return (
    <div className="space-y-4">
      {secure.dialogs}
      <PageHeader title="Learned Workflows"
        subtitle="AION notices workflows you repeat (three or more successful runs of the same steps) and offers to keep them as one-click shortcuts. This is pattern detection on your own history - no AI model is trained." />
      <ErrorNote error={error} />
      {note && <p className="rounded-lg border border-neon/40 bg-neon/5 p-2 text-xs text-slate-200">{note}</p>}

      {suggestions.length > 0 && (
        <Card title="Suggested for now">
          <ul className="space-y-2 text-xs">
            {suggestions.map((s) => (
              <li key={s.signature} className="flex flex-wrap items-center gap-2">
                <span className="text-slate-100">{s.name}</span><span className="text-slate-400">{s.reason}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title="Patterns AION noticed">
        {candidates.length === 0 ? <Empty>No repeated workflows yet. Run the same task three times and it will appear here.</Empty> : (
          <ul className="space-y-2">
            {candidates.map((c) => (
              <li key={c.signature} className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-panel2 p-2 text-xs">
                <div className="flex-1">
                  <p className="text-slate-100">{c.name}</p>
                  <p className="text-slate-400">{c.execution_count} runs · {Math.round(c.success_rate * 100)}% successful · {c.task_count} step(s) · ~{c.avg_duration}s</p>
                </div>
                <Button small kind="primary" onClick={() => act(() => saveLearned(c.signature), `Saved "${c.name}".`)}>Save</Button>
                <Button small onClick={() => act(() => dismissCandidate(c.signature))}>Dismiss</Button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Your learned workflows">
        {learned.length === 0 ? <Empty>No learned workflows yet.</Empty> : (
          <ul className="space-y-2">
            {learned.map((l) => {
              const sched = schedules.filter((s) => s.learned_id === l.id);
              return (
                <li key={l.id} className="rounded-lg border border-line bg-panel2 p-3 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <input defaultValue={l.name} onBlur={(e) => e.target.value !== l.name && act(() => renameLearned(l.id, e.target.value))}
                      className={`${inputClass} max-w-xs py-1`} aria-label="Workflow name" />
                    <span className="text-slate-400">{(l.actions || []).join(" → ")}</span>
                    <span className="ml-auto flex gap-2">
                      <Button small kind="primary" onClick={() => run(l)}>Run</Button>
                      <Button small kind="danger" onClick={() => act(() => forgetLearned(l.id))}>Forget</Button>
                    </span>
                  </div>
                  <p className="mt-1 text-slate-400">Runs: {l.execution_count}{l.success_rate != null ? ` · ${Math.round(l.success_rate * 100)}% successful` : ""}{l.last_run_at ? ` · last ${fmtTime(l.last_run_at)}` : ""}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <select value={interval[l.id] ?? 1440} onChange={(e) => setIntervalChoice({ ...interval, [l.id]: Number(e.target.value) })}
                      className={`${inputClass} w-40 py-1`}>
                      {INTERVALS.map((i) => <option key={i.minutes} value={i.minutes}>{i.label}</option>)}
                    </select>
                    <Button small onClick={() => act(() => createSchedule(l.id, interval[l.id] ?? 1440), "Schedule created.")}>Schedule</Button>
                    {sched.length > 0 && <span className="text-slate-400">{sched.length} schedule(s)</span>}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      <Card title="Schedules">
        <p className="mb-2 text-[11px] text-slate-400">Scheduled workflows run unattended, so AION refuses to schedule HIGH-risk steps (such as deletion) and skips a run if a permission is missing - it never grants itself access.</p>
        {schedules.length === 0 ? <Empty>No schedules.</Empty> : (
          <table className="w-full text-left text-xs text-slate-300">
            <thead className="text-slate-400"><tr><th>Workflow</th><th>Every</th><th>Next run</th><th>Last result</th><th /></tr></thead>
            <tbody>
              {schedules.map((s) => (
                <tr key={s.id} className="border-t border-line/60">
                  <td className="py-1 text-slate-100">{s.name}</td>
                  <td>{s.interval_minutes >= 1440 ? `${s.interval_minutes / 1440} day(s)` : `${s.interval_minutes / 60} h`}</td>
                  <td>{s.enabled ? fmtTime(s.next_run_at) : "paused"}</td>
                  <td title={s.last_message || ""}>{s.last_status || "-"} {s.last_message ? `· ${s.last_message.slice(0, 50)}` : ""}</td>
                  <td className="flex gap-1 py-1">
                    <Button small onClick={() => act(() => runScheduleNow(s.id), "Ran the schedule now.")}>Run now</Button>
                    <Button small onClick={() => act(() => toggleSchedule(s.id, !s.enabled))}>{s.enabled ? "Pause" : "Resume"}</Button>
                    <Button small kind="danger" onClick={() => act(() => deleteSchedule(s.id))}>Delete</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
