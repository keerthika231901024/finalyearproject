import { useEffect, useState } from "react";
import { Button, Card, Empty, ErrorNote, PageHeader, StatusText, fmtTime } from "../components/ui";
import { useSecureAction } from "../hooks/useSecureAction";
import { undoHistory, undoPreview, undoWorkflow, workflowRuns } from "../services/features";

export default function HistoryPage() {
  const secure = useSecureAction();
  const [runs, setRuns] = useState<any[]>([]);
  const [changes, setChanges] = useState<any[]>([]);
  const [preview, setPreview] = useState<Record<string, any>>({});
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = async () => {
    try {
      const [r, c] = await Promise.all([workflowRuns(), undoHistory()]);
      setRuns(r);
      setChanges(c);
    } catch (e: any) {
      setError(e.message || String(e));
    }
  };
  useEffect(() => { void load(); }, []);

  async function showPreview(id: string) {
    if (preview[id]) return setPreview(({ [id]: _, ...rest }) => rest);
    try {
      const p = await undoPreview(id);
      setPreview((x) => ({ ...x, [id]: p }));
    } catch (e: any) {
      setError(e.message || String(e));
    }
  }

  async function undo(id: string) {
    setError(null);
    try {
      const out = await secure.run("undo", () => undoWorkflow(id));
      if (out) setNote(out.message);
      await load();
    } catch (e: any) {
      setError(e.message || String(e));
    }
  }

  return (
    <div className="space-y-4">
      {secure.dialogs}
      <PageHeader title="History" subtitle="Every workflow AION ran, and every change it made. Reversible changes can be undone: created items are removed (only if unchanged), moved and renamed items go back, recycled items are restored from the Recycle Bin." />
      <ErrorNote error={error} />
      {note && <p className="rounded-lg border border-neon/40 bg-neon/5 p-2 text-xs text-slate-200">↶ {note}</p>}

      <Card title="Changes you can undo">
        {changes.length === 0 ? <Empty>No recorded changes yet.</Empty> : (
          <ul className="space-y-2">
            {changes.map((c) => (
              <li key={c.workflow_id} className="rounded-lg border border-line bg-panel2 p-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-slate-100">{c.workflow_name || c.workflow_id}</span>
                  <span className="text-slate-400">{fmtTime(c.created_at)} · {c.changes} change(s)</span>
                  <StatusText status={c.status === "UNDOABLE" ? null : c.status} />
                  <span className="ml-auto flex gap-2">
                    <Button small onClick={() => showPreview(c.workflow_id)}>{preview[c.workflow_id] ? "Hide" : "Details"}</Button>
                    {c.undoable > 0 && <Button small kind="primary" onClick={() => undo(c.workflow_id)}>↶ Undo</Button>}
                  </span>
                </div>
                <p className="mt-1 text-slate-400">{c.descriptions.join(" · ")}</p>
                {preview[c.workflow_id] && (
                  <ul className="mt-1 text-slate-300">
                    {preview[c.workflow_id].steps.length === 0 ? <li>Nothing left to undo.</li> :
                      preview[c.workflow_id].steps.map((s: any, i: number) => <li key={i}>↶ {s.description}</li>)}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Workflow runs">
        {runs.length === 0 ? <Empty>No workflow runs yet.</Empty> : (
          <table className="w-full text-left text-xs text-slate-300">
            <thead className="text-slate-400"><tr><th>When</th><th>Goal</th><th>Source</th><th>Steps</th><th>Time</th><th>Result</th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} className="border-t border-line/60">
                  <td className="py-1 pr-2 text-slate-400">{fmtTime(r.created_at)}</td>
                  <td className="pr-2 text-slate-100">{r.goal}</td>
                  <td className="pr-2">{r.source}</td>
                  <td>{r.succeeded}/{r.task_count}</td>
                  <td>{r.duration}s</td>
                  <td><StatusText status={r.status} />{r.undo_status === "UNDONE" ? <span className="ml-1 text-neon">↶ undone</span> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
