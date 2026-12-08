import Icon from "../components/Icon";
import { useEffect, useState } from "react";
import { Button, Card, Empty, ErrorNote, PageHeader, inputClass } from "../components/ui";
import { planWorkflow } from "../services/api";
import { runTool } from "../services/features";
import { useSecureAction } from "../hooks/useSecureAction";
import { runPlanFlow } from "../services/runPlan";

type Reminder = { id: number; message: string; kind: string; due_at: string; status: string };
type Note = { id: number; list: string; text: string };

export default function RemindersNotesPage() {
  const secure = useSecureAction();
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [newReminder, setNewReminder] = useState("");
  const [newNote, setNewNote] = useState("");
  const [list, setList] = useState("notes");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      const [r, n]: any[] = await Promise.all([runTool("list_reminders", {}), runTool("show_notes", {})]);
      setReminders(r.reminders || []);
      setNotes(n.notes || []);
    } catch (e: any) {
      setError(e.message || String(e));
    }
  }
  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 15000);
    return () => window.clearInterval(timer);
  }, []);

  async function viaAssistant(goal: string) {
    setError(null);
    setMessage(null);
    try {
      const plan: any = await planWorkflow(goal);
      if (plan.intent !== "workflow") {
        setError(plan.message || "Please include a time, for example “at 5 pm to call mom” or “in 20 minutes to …”.");
        return;
      }
      const res = await runPlanFlow(plan, secure);
      const r = res.data?.results?.[0];
      if (r?.status === "FAILED") setError(r.error || r.message);
      else setMessage(r?.output?.message || res.message);
      await load();
    } catch (e: any) {
      setError(e.message || String(e));
    }
  }

  async function tool(action: string, parameters: Record<string, unknown>) {
    try {
      const out: any = await runTool(action, parameters);
      setMessage(out.message);
      await load();
    } catch (e: any) {
      setError(e.message || String(e));
    }
  }

  const lists = [...new Set(["notes", ...notes.map((n) => n.list)])];

  return (
    <div className="space-y-4">
      <PageHeader title="Reminders & Notes"
        subtitle="Reminders pop up as a Windows notification with a sound, even when AION's window is in the background. Notes and lists stay on this PC." />
      <ErrorNote error={error} />
      {message && <p className="text-sm text-neon">{message}</p>}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title={`Upcoming (${reminders.length})`}>
          <form className="mb-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); void viaAssistant(`remind me ${newReminder}`); setNewReminder(""); }}>
            <input value={newReminder} onChange={(e) => setNewReminder(e.target.value)} className={inputClass}
              placeholder="Remind me… “at 5 pm to call mom”, “in 20 minutes to take medicine”" />
            <Button kind="primary" disabled={!newReminder.trim()}>Add</Button>
          </form>
          <div className="mb-3 flex gap-2">
            {[1, 5, 10, 30].map((m) => <Button key={m} small onClick={() => viaAssistant(`set a ${m} minute timer`)}>{m} min</Button>)}
          </div>
          {reminders.length === 0 ? <Empty>No upcoming reminders.</Empty> : (
            <ul className="space-y-1">
              {reminders.map((r) => (
                <li key={r.id} className="flex items-center gap-2 rounded-lg border border-line/60 px-3 py-2 text-sm">
                  <Icon name={r.kind === "timer" ? "clock" : "bell"} size={15} className="text-slate-400" />
                  <span className="text-slate-400">{new Date(r.due_at).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}</span>
                  <span className="flex-1 text-slate-100">{r.message}</span>
                  <Button small kind="ghost" onClick={() => tool("cancel_reminder", { reminder_id: r.id })}>Cancel</Button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Notes & lists">
          <form className="mb-3 grid grid-cols-[1fr_auto_auto] gap-2"
            onSubmit={(e) => { e.preventDefault(); void tool("add_note", { text: newNote, list_name: list }); setNewNote(""); }}>
            <input value={newNote} onChange={(e) => setNewNote(e.target.value)} className={inputClass}
              placeholder={list === "notes" ? "Write a note…" : `Add to ${list} (separate items with commas)`} />
            <select value={list} onChange={(e) => setList(e.target.value)} className={inputClass}>
              {[...new Set([...lists, "shopping", "to-do"])].map((l) => <option key={l}>{l}</option>)}
            </select>
            <Button kind="primary" disabled={!newNote.trim()}>Add</Button>
          </form>
          {notes.length === 0 ? <Empty>No notes yet. Say “note buy milk” or “add eggs to my shopping list”.</Empty> : (
            <div className="space-y-3">
              {lists.filter((l) => notes.some((n) => n.list === l)).map((l) => (
                <div key={l}>
                  <div className="mb-1 flex items-center justify-between">
                    <p className="text-xs uppercase tracking-wider text-slate-400">{l}</p>
                    {l !== "notes" && <Button small kind="ghost" onClick={() => tool("remove_note", { list_name: l, clear: true })}>Clear list</Button>}
                  </div>
                  <ul className="space-y-1">
                    {notes.filter((n) => n.list === l).map((n) => (
                      <li key={n.id} className="flex items-center gap-2 rounded-lg border border-line/60 px-3 py-1.5 text-sm">
                        <span className="flex-1 text-slate-100">{n.text}</span>
                        <Button small kind="ghost" onClick={() => tool("remove_note", { note_id: n.id })}>✓ Done</Button>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
      {secure.dialogs}
    </div>
  );
}
