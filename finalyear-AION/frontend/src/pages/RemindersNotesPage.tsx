import Icon from "../components/Icon";
import { useEffect, useState } from "react";
import { Button, Card, Empty, ErrorNote, PageHeader, inputClass } from "../components/ui";
import { planWorkflow } from "../services/api";
import { runTool } from "../services/features";
import { useSecureAction } from "../hooks/useSecureAction";
import { runPlanFlow } from "../services/runPlan";

type Reminder = { id: number; message: string; kind: string; due_at: string; status: string; repeat?: string };
type Note = { id: number; list: string; text: string };

export default function RemindersNotesPage() {
  const secure = useSecureAction();
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [newReminder, setNewReminder] = useState("");
  const [newNote, setNewNote] = useState("");
  const [list, setList] = useState("notes");
  const [medicine, setMedicine] = useState("");
  const [medTime, setMedTime] = useState("08:00");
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
  const daily = reminders.filter((r) => r.repeat === "daily");
  const upcoming = reminders.filter((r) => r.repeat !== "daily");

  function addDaily(e: React.FormEvent) {
    e.preventDefault();
    const [h, m] = medTime.split(":").map(Number);
    const due = new Date();
    due.setHours(h, m, 0, 0);
    if (due.getTime() <= Date.now()) due.setDate(due.getDate() + 1);
    const pad = (n: number) => String(n).padStart(2, "0");
    const local = `${due.getFullYear()}-${pad(due.getMonth() + 1)}-${pad(due.getDate())}T${pad(h)}:${pad(m)}:00`;
    const name = medicine.trim();
    void tool("set_reminder", { message: /^take/i.test(name) ? name : `Take ${name}`, due_at: local, repeat: "daily" });
    setMedicine("");
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Reminders & Notes"
        subtitle="Reminders pop up as a Windows notification with a sound, even when AION's window is in the background. Notes and lists stay on this PC." />
      <ErrorNote error={error} />
      {message && <p className="text-sm text-neon">{message}</p>}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title={`Daily medicine & routines (${daily.length})`}>
          <form className="mb-3 grid grid-cols-[1fr_auto_auto] gap-2" onSubmit={addDaily}>
            <input value={medicine} onChange={(e) => setMedicine(e.target.value)} className={inputClass}
              placeholder="Medicine, e.g. “BP tablet” or “insulin”" aria-label="Medicine name" />
            <input type="time" value={medTime} onChange={(e) => setMedTime(e.target.value)} className={inputClass} aria-label="Time" required />
            <Button kind="primary" disabled={!medicine.trim() || !medTime}>Add</Button>
          </form>
          <p className="mb-3 text-xs text-slate-400">Repeats every day and is spoken aloud. You can also say “remind me every day at 8 am to take my tablets” or “தினமும் காலை 8 மணிக்கு மாத்திரை சாப்பிட நினைவூட்டு”.</p>
          {daily.length === 0 ? <Empty>No daily reminders yet.</Empty> : (
            <ul className="space-y-1">
              {daily.map((r) => (
                <li key={r.id} className="flex items-center gap-2 rounded-lg border border-line/60 px-3 py-2 text-sm">
                  <Icon name="clock" size={15} className="text-neon" />
                  <span className="w-20 text-slate-300">{new Date(r.due_at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}</span>
                  <span className="flex-1 text-slate-100">{r.message}</span>
                  <span className="rounded-full bg-neon/15 px-2 py-0.5 text-[11px] text-neon">Every day</span>
                  <Button small kind="ghost" onClick={() => tool("cancel_reminder", { reminder_id: r.id })}>Stop</Button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title={`Upcoming (${upcoming.length})`}>
          <form className="mb-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); void viaAssistant(`remind me ${newReminder}`); setNewReminder(""); }}>
            <input value={newReminder} onChange={(e) => setNewReminder(e.target.value)} className={inputClass}
              placeholder="Remind me… “at 5 pm to call mom”, “in 20 minutes to take medicine”" />
            <Button kind="primary" disabled={!newReminder.trim()}>Add</Button>
          </form>
          <div className="mb-3 flex gap-2">
            {[1, 5, 10, 30].map((m) => <Button key={m} small onClick={() => viaAssistant(`set a ${m} minute timer`)}>{m} min</Button>)}
          </div>
          {upcoming.length === 0 ? <Empty>No upcoming reminders.</Empty> : (
            <ul className="space-y-1">
              {upcoming.map((r) => (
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
