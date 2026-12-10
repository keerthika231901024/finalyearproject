import { useState } from "react";
import Icon from "./Icon";
import { runTool } from "../services/features";
import { speak, uiLanguage } from "../hooks/useVoice";

type Reason = { code: string; en: string; ta: string };
type Result = { verdict: "scam" | "suspicious" | "no_signs"; title: string; title_ta: string; advice: string; advice_ta: string; reasons: Reason[] };

const LOOK: Record<string, string> = {
  scam: "border-danger bg-danger/10 text-red-200",
  suspicious: "border-warn bg-warn/10 text-amber-100",
  no_signs: "border-good/60 bg-good/10 text-green-100",
};

/** "Is this message safe?" - checked offline on this PC; the message is not saved or sent anywhere. */
export default function ScamCard() {
  const ta = uiLanguage() === "ta";
  const [text, setText] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function check(fromClipboard: boolean) {
    setBusy(true); setError(null); setResult(null);
    try {
      const r: any = await runTool("check_scam", fromClipboard ? { from_clipboard: true } : { text });
      const out: Result = r?.output || r;
      setResult(out);
      const reasons = out.reasons.slice(0, 2).map((x) => (ta ? x.ta : x.en)).join(" ");
      speak(ta ? `${out.title_ta}. ${reasons} ${out.advice_ta}` : `${out.title}. ${reasons} ${out.advice}`);
    } catch (e: any) {
      setError(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-2xl border border-line bg-[#1a2233] p-5 shadow-soft">
      <div className="flex items-center gap-2.5">
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-neon/15 text-neon"><Icon name="shield" size={18} /></span>
        <div>
          <p className="text-[15px] font-semibold text-slate-100">{ta ? "இந்த மெசேஜ் பாதுகாப்பானதா?" : "Is this message safe?"}</p>
          <p className="text-[12px] text-slate-400">
            {ta ? "சந்தேகமான SMS / WhatsApp மெசேஜை இங்கே ஒட்டுங்கள். இந்தக் கணினியிலேயே சரிபார்க்கப்படும்."
                : "Paste a doubtful SMS or WhatsApp message. It is checked on this PC and not saved or sent anywhere."}
          </p>
        </div>
      </div>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} maxLength={5000}
        aria-label={ta ? "சரிபார்க்க வேண்டிய மெசேஜ்" : "Message to check"}
        placeholder={ta ? "மெசேஜை இங்கே ஒட்டுங்கள்…" : "Paste the message here…"}
        className="mt-3 w-full rounded-xl border border-line bg-[#111827] px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-neon focus:outline-none" />
      <div className="mt-2 flex flex-wrap gap-2">
        <button onClick={() => void check(false)} disabled={busy || !text.trim()}
          className="rounded-xl bg-neon px-4 py-2 text-sm font-semibold text-[#0b0f19] hover:brightness-110 disabled:opacity-40">
          {ta ? "சரிபார்" : "Check"}
        </button>
        <button onClick={() => void check(true)} disabled={busy}
          className="rounded-xl border border-line px-4 py-2 text-sm text-slate-200 hover:border-neon disabled:opacity-40">
          {ta ? "காப்பி செய்த மெசேஜைச் சரிபார்" : "Check the copied message"}
        </button>
      </div>
      {error && <p className="mt-3 text-sm text-warn">{error}</p>}
      {result && (
        <div className={`mt-3 rounded-xl border p-4 ${LOOK[result.verdict]}`} role="status">
          <p className="text-base font-semibold">{ta ? result.title_ta : result.title}</p>
          {result.reasons.length > 0 && (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
              {result.reasons.map((r) => <li key={r.code + r.en}>{ta ? r.ta : r.en}</li>)}
            </ul>
          )}
          <p className="mt-2 text-sm">{ta ? result.advice_ta : result.advice}</p>
        </div>
      )}
    </section>
  );
}
