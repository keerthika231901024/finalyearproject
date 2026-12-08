import { useEffect, useState } from "react";
import { Button, Card, inputClass } from "./ui";
import { runTool } from "../services/features";

type Contact = { name: string; phone: string };

/** Who gets a WhatsApp alert when the user says "help me" / "அவசரம்". */
export default function EmergencyCard() {
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [extra, setExtra] = useState("");
  const [note, setNote] = useState<string | null>(null);

  const out = (r: any) => r?.output || r || {};
  async function load() {
    try {
      const [c, e] = await Promise.all([runTool("list_contacts", {}), runTool("get_emergency_contacts", {})]);
      setContacts(out(c).contacts || []);
      setChosen(out(e).names || []);
      setExtra(out(e).note || "");
    } catch { /* shown when saving */ }
  }
  useEffect(() => { void load(); }, []);

  async function save() {
    setNote(null);
    try {
      const r = await runTool("set_emergency_contacts", { names: chosen, note: extra });
      setNote(out(r).message || "Saved.");
    } catch (e: any) {
      setNote(e.message || String(e));
    }
  }

  const toggle = (name: string) =>
    setChosen((list) => (list.includes(name) ? list.filter((n) => n !== name) : [...list, name]));

  return (
    <Card title="Emergency help">
      <p className="text-[12px] text-slate-400">
        Say <b className="text-slate-200">“help me”</b>, <b className="text-slate-200">“emergency”</b> or{" "}
        <b className="text-slate-200">“அவசரம்”</b> / <b className="text-slate-200">“உதவி வேண்டும்”</b>. After you say
        “yes”, AION sends a WhatsApp alert to the people chosen here, asking them to call or check on you.
      </p>
      {contacts.length === 0 ? (
        <p className="mt-3 text-[12px] text-warn">Save family numbers in WhatsApp contacts first, then choose them here.</p>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          {contacts.map((c) => (
            <label key={c.phone} className={`flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1.5 text-sm ${
              chosen.includes(c.name) ? "border-danger bg-danger/15 text-slate-100" : "border-line text-slate-300"}`}>
              <input type="checkbox" className="accent-[#ef4444]" checked={chosen.includes(c.name)} onChange={() => toggle(c.name)} />
              {c.name}
            </label>
          ))}
        </div>
      )}
      <input value={extra} onChange={(e) => setExtra(e.target.value)} className={`${inputClass} mt-3`} maxLength={300}
        placeholder="Optional: your address or a note to include, e.g. “12 Gandhi Street, Chennai”" aria-label="Note for the alert" />
      <div className="mt-3 flex items-center gap-3">
        <Button kind="primary" onClick={() => void save()}>Save</Button>
        {note && <p className="text-[12px] text-slate-300">{note}</p>}
      </div>
      <p className="mt-2 text-[11px] text-slate-500">AION never sends this without your “yes”. Messages go through WhatsApp Desktop, which must be signed in.</p>
    </Card>
  );
}
