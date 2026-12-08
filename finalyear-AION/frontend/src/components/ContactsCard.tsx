import { useEffect, useState } from "react";
import Icon from "./Icon";
import { Button, Card, inputClass } from "./ui";
import { runTool } from "../services/features";

type Contact = { name: string; phone: string };

/** People AION can message by name ("say hi to Amma"). Stored only on this PC. */
export default function ContactsCard() {
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [note, setNote] = useState<string | null>(null);

  const load = () => runTool("list_contacts", {})
    .then((r: any) => setContacts(r.output?.contacts || r.contacts || []))
    .catch(() => undefined);
  useEffect(() => { void load(); }, []);

  async function act(action: string, parameters: Record<string, unknown>) {
    setNote(null);
    try {
      const r: any = await runTool(action, parameters);
      setNote(r.output?.message || r.message || "Done.");
      if (action === "save_contact") { setName(""); setPhone(""); }
      await load();
    } catch (e: any) {
      setNote(e.message || String(e));
    }
  }

  return (
    <Card title="WhatsApp contacts">
      <p className="text-[12px] text-slate-400">Save the people you message, then say <b className="text-slate-200">“say hi
        to Amma”</b> or <b className="text-slate-200">“அம்மாவுக்கு ஹாய் அனுப்பு”</b>. AION shows the message and asks
        before sending. Numbers are kept only on this PC; 10-digit numbers are treated as Indian (+91).</p>
      <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); void act("save_contact", { name, phone }); }}>
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name (e.g. Amma)" className={inputClass} aria-label="Contact name" />
        <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Mobile number" className={inputClass} aria-label="Mobile number" />
        <Button type="submit" kind="primary" disabled={!name.trim() || !phone.trim()}>Save</Button>
      </form>
      {note && <p className="mt-2 text-[12px] text-slate-300">{note}</p>}
      <ul className="mt-3 divide-y divide-white/5">
        {contacts.length === 0 && <li className="py-2 text-[12px] text-slate-500">No contacts yet.</li>}
        {contacts.map((c) => (
          <li key={c.phone} className="flex items-center justify-between py-2 text-sm text-slate-200">
            <span>{c.name} <span className="text-slate-500">· +{c.phone}</span></span>
            <button onClick={() => void act("remove_contact", { name: c.name })} aria-label={`Remove ${c.name}`}
              className="rounded-md p-1 text-slate-500 hover:text-warn"><Icon name="x" size={15} /></button>
          </li>
        ))}
      </ul>
    </Card>
  );
}
