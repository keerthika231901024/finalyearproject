import { useEffect, useState } from "react";
import { Button, Card, fmtTime, inputClass } from "./ui";
import { getJSON, sendJSON } from "../services/features";

type Care = {
  medicine: boolean; checkin: boolean; checkin_time: string; wait_minutes: number;
  tell_family: boolean; consent_at: string;
  history: { id: number; kind: string; label: string; asked_at: string; status: string; alert_result: string }[];
};

const STATUS: Record<string, string> = {
  WAITING: "Waiting for an answer", CONFIRMED: "Answered", HELP: "Asked for help",
  ALERTED: "Family told", MISSED: "Not answered",
};

/** Settings for the caregiver check-in: "Did you take it?", the daily "Are you okay?", and family alerts. */
export default function CaregiverCard() {
  const [care, setCare] = useState<Care | null>(null);
  const [consent, setConsent] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = () => getJSON<Care>("/api/care/settings").then((c) => { setCare(c); setConsent(c.tell_family); })
    .catch((e) => setNote(e.message || String(e)));
  useEffect(() => { void load(); }, []);

  async function save(change: Partial<Care>, withConsent = false) {
    setNote(null);
    try {
      await sendJSON("/api/care/settings", { ...change, consent: withConsent });
      await load();
      setNote("Saved.");
    } catch (e: any) {
      setNote(e.message || String(e));
    }
  }

  if (!care) return <Card title="Caregiver check-in"><p className="text-sm text-slate-400">{note || "Loading…"}</p></Card>;
  return (
    <Card title="Caregiver check-in">
      <p className="text-[12px] text-slate-400">
        AION checks on you gently. Answer with the big button or by saying “yes”. Works while this PC and AION are on.
      </p>

      <label className="mt-3 flex items-start gap-3 text-sm text-slate-200">
        <input type="checkbox" className="mt-1 accent-[#a3e635]" checked={care.medicine}
          onChange={(e) => void save({ medicine: e.target.checked })} />
        <span>After a daily reminder (like medicine), ask <b>“Did you do it?”</b></span>
      </label>

      <label className="mt-3 flex flex-wrap items-center gap-3 text-sm text-slate-200">
        <input type="checkbox" className="accent-[#a3e635]" checked={care.checkin}
          onChange={(e) => void save({ checkin: e.target.checked })} />
        <span>Ask <b>“Are you okay?”</b> every day at</span>
        <input type="time" value={care.checkin_time} aria-label="Check-in time" className={`${inputClass} !w-32`}
          onChange={(e) => e.target.value && void save({ checkin_time: e.target.value })} />
      </label>

      <div className="mt-4 rounded-xl border border-line bg-[#111827] p-3">
        <p className="text-sm font-medium text-slate-100">If I don’t answer</p>
        <label className="mt-2 flex flex-wrap items-center gap-2 text-sm text-slate-300">
          Wait
          <select value={care.wait_minutes} aria-label="Minutes to wait" className={`${inputClass} !w-36`}
            onChange={(e) => void save({ wait_minutes: Number(e.target.value) })}>
            {[10, 15, 30, 45, 60, 90, 120].map((m) => <option key={m} value={m}>{m} minutes</option>)}
          </select>
          then send one WhatsApp message to my emergency contacts.
        </label>
        {care.tell_family ? (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <p className="text-[12px] text-good">On. You agreed on {fmtTime(care.consent_at)}.</p>
            <Button small onClick={() => void save({ tell_family: false })}>Turn off</Button>
          </div>
        ) : (
          <>
            <label className="mt-3 flex items-start gap-3 text-[13px] text-slate-200">
              <input type="checkbox" className="mt-1 accent-[#a3e635]" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              <span>
                I agree that AION may message my emergency contacts on its own, without asking me first, when a check-in
                is not answered. The message says which check I missed (for example the medicine name).
              </span>
            </label>
            <div className="mt-2"><Button kind="primary" disabled={!consent} onClick={() => void save({ tell_family: true }, true)}>
              Turn on family alerts</Button></div>
          </>
        )}
        <p className="mt-2 text-[11px] text-slate-500">Choose the people under Emergency help. AION also needs the messaging permission.</p>
      </div>

      {note && <p className="mt-2 text-[12px] text-slate-300">{note}</p>}

      {care.history.length > 0 && (
        <div className="mt-4">
          <p className="text-[12px] font-medium text-slate-300">Recent check-ins</p>
          <ul className="mt-1 divide-y divide-line text-[12px]">
            {care.history.slice(0, 6).map((h) => (
              <li key={h.id} className="flex flex-wrap justify-between gap-2 py-1.5">
                <span className="text-slate-200">{h.kind === "checkin" ? "Are you okay?" : h.label}</span>
                <span className={h.status === "ALERTED" || h.status === "HELP" ? "text-warn" : "text-slate-400"}
                  title={h.alert_result || undefined}>
                  {STATUS[h.status] || h.status} · {fmtTime(h.asked_at)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
