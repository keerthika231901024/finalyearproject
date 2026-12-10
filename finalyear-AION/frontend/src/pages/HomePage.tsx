import { useCallback, useEffect, useRef, useState } from "react";
import Icon from "../components/Icon";
import ResultView from "../components/ResultView";
import ScamCard from "../components/ScamCard";
import { useSecureAction } from "../hooks/useSecureAction";
import { reply } from "../hooks/useVoice";
import { planWorkflow } from "../services/api";
import { undoWorkflow, voiceStatus } from "../services/features";
import { runPlanFlow } from "../services/runPlan";
import { useVoiceCommander } from "../voice/VoiceCommander";

/** Labels in the language chosen in Settings > Voice (English by default). */
const T: Record<string, Record<string, string>> = {
  en: {
    hello: "What would you like to do?", sub: "Speak or type a request. AION does the rest.",
    speak: "Tap to talk", listening: "Listening…", handsFree: "Hands-free is on. Say “AION”, then your request.",
    try: "Try saying", undo: "Undo", working: "Working on it…",
    typeHint: "Type a request, e.g. “play Ilaiyaraaja songs”", go: "Go",
  },
  ta: {
    hello: "என்ன செய்ய வேண்டும்?", sub: "பேசுங்கள் அல்லது எழுதுங்கள். மீதியை AION செய்யும்.",
    speak: "தட்டிப் பேசுங்கள்", listening: "கேட்கிறேன்…", handsFree: "கை இல்லா முறை இயக்கத்தில். “ஐயன்” என்று சொல்லிவிட்டு கேளுங்கள்.",
    try: "இப்படிச் சொல்லுங்கள்", undo: "செயல்தவிர்", working: "செய்கிறேன்…",
    typeHint: "இங்கே எழுதுங்கள், உ.தா. “play music”", go: "செல்",
  },
  hi: {
    hello: "आप क्या करना चाहेंगे?", sub: "बोलिए या लिखिए। बाकी AION करेगा।",
    speak: "दबाकर बोलिए", listening: "सुन रहा हूँ…", handsFree: "हैंड्स-फ़्री चालू है। “AION” बोलकर अपनी बात कहिए।",
    try: "ऐसे बोलिए", undo: "पूर्ववत", working: "कर रहा हूँ…",
    typeHint: "यहाँ लिखिए, जैसे “play music”", go: "चलो",
  },
};

/** Example requests, grouped so people can see what AION can do. Tapping one runs it. */
const GROUPS: { icon: string; tint: string; title: Record<string, string>; en: string[]; ta: string[] }[] = [
  { icon: "speaker", tint: "bg-neon/15 text-neon",
    title: { en: "Music & videos", ta: "இசை & வீடியோ", hi: "संगीत और वीडियो" },
    en: ["Play Ilaiyaraaja songs", "Set volume to 40", "Next song"],
    ta: ["இளையராஜா பாட்டு போடு", "சத்தம் 40 வை", "அடுத்த பாட்டு"] },
  { icon: "chat", tint: "bg-neon/15 text-neon",
    title: { en: "Messages", ta: "செய்திகள்", hi: "संदेश" },
    en: ["Say hi to Amma on WhatsApp", "Is the copied message a scam?"],
    ta: ["அம்மாவுக்கு ஹாய் அனுப்பு", "இது மோசடியா?"] },
  { icon: "bell", tint: "bg-neon/15 text-neon",
    title: { en: "Reminders & lists", ta: "நினைவூட்டல் & பட்டியல்", hi: "रिमाइंडर और सूची" },
    en: ["Remind me in 10 minutes to drink water", "Add milk to my shopping list"],
    ta: ["10 நிமிடம் கழித்து தண்ணீர் குடிக்க நினைவூட்டு", "பால் முட்டை ஷாப்பிங் லிஸ்ட்ல சேர்"] },
  { icon: "pc", tint: "bg-neon/15 text-neon",
    title: { en: "PC & everyday", ta: "கணினி & தினசரி", hi: "पीसी और रोज़मर्रा" },
    en: ["Tell me about my PC", "Which file has GST number?", "Weather in Chennai"],
    ta: ["என் கணினி பற்றி சொல்லு", "GST இருக்கும் ஃபைல் கண்டுபிடி", "சென்னை வானிலை"] },
];

type Outcome = { goal: string; ok: boolean; message: string; said?: string; output?: any; action?: string; undoId?: string | null };

export default function HomePage() {
  const secure = useSecureAction();
  const voice = useVoiceCommander();
  const [lang, setLang] = useState("en");
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [typed, setTyped] = useState("");
  const busyRef = useRef(false);

  useEffect(() => {
    const load = () => voiceStatus()
      .then((s) => setLang(s.language.startsWith("ta") ? "ta" : s.language.startsWith("hi") ? "hi" : "en"))
      .catch(() => undefined);
    void load();
    window.addEventListener("aion:settings", load);  // language changed in Settings
    return () => window.removeEventListener("aion:settings", load);
  }, []);
  const t = T[lang] || T.en;

  const run = useCallback(async (goal: string) => {
    const text = goal.trim();
    if (!text) return;
    if (busyRef.current) { void reply({ key: "busy", message: "Please wait, I'm still working on the last request." }); return; }
    busyRef.current = true;
    setBusy(true);
    setOutcome(null);
    try {
      const plan: any = await planWorkflow(text);
      if (plan.intent === "undo") {
        const res = await undoWorkflow(plan.undo.workflow_id);
        const said = await reply({ action: "undo", message: res.message || "Undone." });
        setOutcome({ goal: text, ok: true, message: said });
        return;
      }
      if (plan.intent && plan.intent !== "workflow") {
        const message = plan.message || (plan.intent === "research"
          ? "Research papers are written on the Assistant or Research page." : "Please say that another way.");
        const said = await reply({ key: plan.intent === "research" ? undefined : "unclear", ok: false, message });
        setOutcome({ goal: text, ok: false, message: said });
        return;
      }
      const res = await runPlanFlow(plan, secure);
      const results = res.data?.results || [];
      const last = results[results.length - 1];
      const failed = results.find((r: any) => r.status === "FAILED");
      const message = failed ? (failed.error || failed.message) : (last?.output?.message || last?.message || res.message);
      const said = await reply({ action: (failed || last)?.action, output: (failed || last)?.output,
                                 ok: res.ok && !failed, message });
      setOutcome({ goal: text, ok: res.ok, message, said, output: last?.output, action: last?.action,
                   undoId: res.data?.undoable ? plan.workflow_id : null });
    } catch (e: any) {
      const message = e.message || String(e);
      const said = await reply({ ok: false, message });
      setOutcome({ goal: text, ok: false, message: said === message ? message : `${said} (${message})` });
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }, [secure]);

  // Spoken and typed requests that are tasks (not app commands) come here.
  const runRef = useRef(run);
  runRef.current = run;
  const { registerRunner } = voice;
  useEffect(() => {
    registerRunner((goal) => void runRef.current(goal));
    return () => registerRunner(null);
  }, [registerRunner]);

  async function undo() {
    if (!outcome?.undoId) return;
    const res = await undoWorkflow(outcome.undoId);
    const said = await reply({ action: "undo", message: res.message || "Undone." });
    setOutcome({ ...outcome, message: said, said: undefined, undoId: null, output: undefined });
  }

  const status = voice.handsFree ? t.handsFree : voice.listening ? t.listening : voice.heard ? `“${voice.heard}”` : t.speak;

  const talking = voice.listening && !voice.handsFree;

  return (
    <div className="space-y-5">
      <section className="rounded-3xl border border-line bg-[#1a2233] px-6 py-10 text-center shadow-soft">
        <h1 className="text-[28px] font-bold tracking-tight text-slate-100">{t.hello}</h1>
        <p className="mt-1.5 text-[15px] text-slate-400">{t.sub}</p>

        <button onClick={voice.listenOnce} aria-label={talking ? "Stop listening" : t.speak}
          className={`mx-auto mt-7 inline-flex items-center gap-3 rounded-full px-7 py-4 text-[17px] font-semibold text-[#0b0f19] shadow-[0_10px_30px_rgba(163,230,53,0.35)] transition active:scale-[0.98] ${
            talking ? "bg-[#84cc16]" : "bg-neon hover:brightness-110"}`}>
          {voice.listening ? (
            <span className="flex h-6 items-end gap-[3px]" aria-hidden>
              {[0, 1, 2, 3].map((i) => (
                <span key={i} className="w-[4px] animate-bounce rounded-full bg-[#0b0f19]"
                  style={{ height: `${[12, 20, 16, 10][i]}px`, animationDelay: `${i * 120}ms` }} />
              ))}
            </span>
          ) : (
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-[#0b0f19]/15">
              <Icon name="mic" size={18} className="text-[#0b0f19]" />
            </span>
          )}
          {talking ? t.listening : t.speak}
        </button>
        <p className="mt-3 min-h-[20px] text-sm text-slate-300">{status === t.speak ? "" : status}</p>
        {voice.error && <p className="mt-1 text-sm text-warn">{voice.error}</p>}

        <form className="mx-auto mt-5 flex max-w-xl items-center gap-2 rounded-2xl border border-line bg-[#222c40] p-1.5 transition focus-within:border-neon/60"
          onSubmit={(e) => { e.preventDefault(); if (typed.trim()) { voice.submit(typed); setTyped(""); } }}>
          <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={t.typeHint} aria-label="Request"
            className="min-w-0 flex-1 bg-transparent px-3 py-2 text-[15px] text-slate-100 outline-none placeholder:text-slate-500" />
          <button type="submit" disabled={!typed.trim()} aria-label={t.go}
            className="flex h-10 w-10 items-center justify-center rounded-xl bg-neon text-[#0b0f19] transition hover:brightness-110 disabled:opacity-30">
            <Icon name="arrow" size={18} />
          </button>
        </form>
      </section>

      {(busy || outcome) && (
        <section aria-live="polite" className={`rounded-2xl border p-5 shadow-soft ${outcome && !outcome.ok ? "border-warn/40 bg-warn/[0.06]" : "border-line bg-[#1a2233]"}`}>
          {busy && <p className="text-sm text-slate-300">{t.working}</p>}
          {outcome && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <Icon name={outcome.ok ? "check" : "x"} size={14} className={outcome.ok ? "text-good" : "text-warn"} />
                “{outcome.goal}”
              </div>
              {outcome.said && outcome.said !== outcome.message && (
                <p className="text-[15px] text-slate-100">{outcome.said}</p>
              )}
              {outcome.output && outcome.ok ? <ResultView action={outcome.action} output={outcome.output} />
                : <p className="text-[15px] text-slate-100">{outcome.message}</p>}
              {outcome.undoId && (
                <button onClick={undo} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-1.5 text-sm text-slate-300 hover:border-neon hover:text-neon">
                  <Icon name="undo" size={15} />{t.undo}
                </button>
              )}
            </div>
          )}
        </section>
      )}

      <section>
        <h2 className="mb-3 px-1 text-sm font-semibold text-slate-300">{t.try}</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          {GROUPS.map((g) => (
            <div key={g.icon} className="rounded-2xl border border-line bg-[#1a2233] p-4 shadow-soft">
              <div className="mb-3 flex items-center gap-2.5">
                <span className={`flex h-9 w-9 items-center justify-center rounded-xl ${g.tint}`}><Icon name={g.icon} size={18} /></span>
                <p className="text-[15px] font-semibold text-slate-100">{g.title[lang] || g.title.en}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                {(lang === "ta" ? g.ta : g.en).map((e) => (
                  <button key={e} onClick={() => voice.submit(e)} disabled={busy}
                    className="rounded-full bg-[#222c40] px-3 py-1.5 text-[13px] text-slate-200 transition hover:bg-neon/15 hover:text-neon disabled:opacity-40">
                    “{e}”
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>
      <ScamCard />
      {secure.dialogs}
    </div>
  );
}
