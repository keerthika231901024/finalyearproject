import { useCallback, useEffect, useRef, useState } from "react";
import Icon from "../components/Icon";
import ResultView from "../components/ResultView";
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
    speak: "Press to speak", listening: "Listening…", handsFree: "Hands-free is on. Say “AION”, then your request.",
    controls: "Quick controls", try: "Try saying", undo: "Undo", working: "Working on it…",
    typeHint: "Type a request, e.g. “play Ilaiyaraaja songs”", go: "Go",
    playpause: "Play / Pause", prev: "Previous", next: "Next", voldown: "Volume −", volup: "Volume +", mute: "Mute",
    dimmer: "Dimmer", brighter: "Brighter", dark: "Dark mode", shot: "Screenshot",
  },
  ta: {
    hello: "என்ன செய்ய வேண்டும்?", sub: "பேசுங்கள் அல்லது எழுதுங்கள். மீதியை AION செய்யும்.",
    speak: "அழுத்திப் பேசுங்கள்", listening: "கேட்கிறேன்…", handsFree: "கை இல்லா முறை இயக்கத்தில். “ஐயன்” என்று சொல்லிவிட்டு கேளுங்கள்.",
    controls: "விரைவு கட்டுப்பாடுகள்", try: "இப்படிச் சொல்லுங்கள்", undo: "செயல்தவிர்", working: "செய்கிறேன்…",
    typeHint: "இங்கே எழுதுங்கள், உ.தா. “play music”", go: "செல்",
    playpause: "இயக்கு / நிறுத்து", prev: "முந்தையது", next: "அடுத்தது", voldown: "சத்தம் −", volup: "சத்தம் +", mute: "ஒலி அணை",
    dimmer: "வெளிச்சம் −", brighter: "வெளிச்சம் +", dark: "இருண்ட முறை", shot: "ஸ்கிரீன்ஷாட்",
  },
  hi: {
    hello: "आप क्या करना चाहेंगे?", sub: "बोलिए या लिखिए। बाकी AION करेगा।",
    speak: "दबाकर बोलिए", listening: "सुन रहा हूँ…", handsFree: "हैंड्स-फ़्री चालू है। “AION” बोलकर अपनी बात कहिए।",
    controls: "झटपट नियंत्रण", try: "ऐसे बोलिए", undo: "पूर्ववत", working: "कर रहा हूँ…",
    typeHint: "यहाँ लिखिए, जैसे “play music”", go: "चलो",
    playpause: "चलाओ / रोको", prev: "पिछला", next: "अगला", voldown: "आवाज़ −", volup: "आवाज़ +", mute: "म्यूट",
    dimmer: "रोशनी −", brighter: "रोशनी +", dark: "डार्क मोड", shot: "स्क्रीनशॉट",
  },
};

const CONTROLS: { icon: string; key: string; goal: string }[] = [
  { icon: "playpause", key: "playpause", goal: "pause" },
  { icon: "prev", key: "prev", goal: "previous song" },
  { icon: "next", key: "next", goal: "next song" },
  { icon: "voldown", key: "voldown", goal: "volume down" },
  { icon: "volup", key: "volup", goal: "volume up" },
  { icon: "mute", key: "mute", goal: "mute" },
  { icon: "sundim", key: "dimmer", goal: "brightness down" },
  { icon: "sun", key: "brighter", goal: "brightness up" },
  { icon: "moon", key: "dark", goal: "turn on dark mode" },
  { icon: "camera", key: "shot", goal: "take a screenshot" },
];

const EXAMPLES = [
  "Play Ilaiyaraaja songs", "Say hi to Amma on WhatsApp", "Open WhatsApp", "Set volume to 40", "Remind me in 10 minutes to drink water",
  "Weather in Chennai", "Tell me about my PC", "Add milk to my shopping list", "Search Google for train timings",
  "Go to settings",
];

const EXAMPLES_TA = [
  "இளையராஜா பாட்டு போடு", "அம்மாவுக்கு ஹாய் அனுப்பு", "வாட்ஸ்அப் திற", "சத்தம் 40 வை", "10 நிமிடம் கழித்து தண்ணீர் குடிக்க நினைவூட்டு",
  "சென்னை வானிலை", "என் கணினி பற்றி சொல்லு", "பால் முட்டை ஷாப்பிங் லிஸ்ட்ல சேர்", "நேரம் என்ன", "செட்டிங்ஸ்க்கு போ",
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
    voiceStatus().then((s) => setLang(s.language.startsWith("ta") ? "ta" : s.language.startsWith("hi") ? "hi" : "en"))
      .catch(() => undefined);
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

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-white/5 bg-white/[0.03] px-6 py-10 text-center">
        <h1 className="text-[26px] font-semibold tracking-tight text-white">{t.hello}</h1>
        <p className="mt-1 text-sm text-slate-400">{t.sub}</p>

        <button onClick={voice.listenOnce} aria-label={voice.listening && !voice.handsFree ? "Stop listening" : t.speak}
          className={`relative mx-auto mt-7 flex h-20 w-20 items-center justify-center rounded-full transition ${
            voice.listening ? "bg-neon text-[#06202a] shadow-[0_0_0_10px_rgba(34,211,238,0.12)]"
              : "bg-neon/10 text-neon ring-1 ring-neon/40 hover:bg-neon/20"}`}>
          {voice.listening && <span className="absolute inset-0 animate-ping rounded-full bg-neon/20" />}
          <Icon name={voice.listening && !voice.handsFree ? "stop" : "mic"} size={30} />
        </button>
        <p className="mt-3 min-h-[20px] text-sm text-slate-300">{status}</p>
        {voice.error && <p className="mt-1 text-sm text-warn">{voice.error}</p>}

        <form className="mx-auto mt-6 flex max-w-xl items-center gap-2 rounded-xl border border-white/10 bg-[#0b131c] p-1.5 focus-within:border-neon/60"
          onSubmit={(e) => { e.preventDefault(); if (typed.trim()) { voice.submit(typed); setTyped(""); } }}>
          <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={t.typeHint} aria-label="Request"
            className="min-w-0 flex-1 bg-transparent px-3 py-2 text-[15px] text-slate-100 outline-none placeholder:text-slate-500" />
          <button type="submit" disabled={!typed.trim()} aria-label={t.go}
            className="flex h-9 w-9 items-center justify-center rounded-lg bg-neon text-[#06202a] transition hover:brightness-110 disabled:opacity-30">
            <Icon name="arrow" size={18} />
          </button>
        </form>
      </section>

      {(busy || outcome) && (
        <section aria-live="polite" className={`rounded-2xl border p-5 ${outcome && !outcome.ok ? "border-warn/40 bg-warn/[0.04]" : "border-white/5 bg-white/[0.03]"}`}>
          {busy && <p className="text-sm text-slate-300">{t.working}</p>}
          {outcome && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <Icon name={outcome.ok ? "check" : "x"} size={14} className={outcome.ok ? "text-good" : "text-warn"} />
                “{outcome.goal}”
              </div>
              {outcome.said && outcome.said !== outcome.message && (
                <p className="text-[15px] text-white">{outcome.said}</p>
              )}
              {outcome.output && outcome.ok ? <ResultView action={outcome.action} output={outcome.output} />
                : <p className="text-[15px] text-slate-100">{outcome.message}</p>}
              {outcome.undoId && (
                <button onClick={undo} className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 px-3 py-1.5 text-sm text-slate-300 hover:border-neon hover:text-neon">
                  <Icon name="undo" size={15} />{t.undo}
                </button>
              )}
            </div>
          )}
        </section>
      )}

      <section className="rounded-2xl border border-white/5 bg-white/[0.03] p-5">
        <h2 className="mb-4 text-xs font-medium uppercase tracking-[0.14em] text-slate-500">{t.controls}</h2>
        <div className="grid grid-cols-5 gap-2 lg:grid-cols-10">
          {CONTROLS.map((c) => (
            <button key={c.key} onClick={() => void run(c.goal)} disabled={busy} title={t[c.key]} aria-label={t[c.key]}
              className="group flex flex-col items-center gap-2 rounded-xl px-1 py-3 text-slate-400 transition hover:bg-white/[0.05] hover:text-white disabled:opacity-40">
              <span className="flex h-10 w-10 items-center justify-center rounded-full border border-white/10 group-hover:border-neon/60 group-hover:text-neon">
                <Icon name={c.icon} size={18} />
              </span>
              <span className="text-[11px] leading-tight">{t[c.key]}</span>
            </button>
          ))}
        </div>
      </section>

      <section className="rounded-2xl border border-white/5 bg-white/[0.03] p-5">
        <h2 className="mb-3 text-xs font-medium uppercase tracking-[0.14em] text-slate-500">{t.try}</h2>
        <div className="flex flex-wrap gap-2">
          {(lang === "ta" ? EXAMPLES_TA : EXAMPLES).map((e) => (
            <button key={e} onClick={() => voice.submit(e)} disabled={busy}
              className="rounded-full border border-white/10 px-3.5 py-1.5 text-[13px] text-slate-300 transition hover:border-neon/60 hover:text-white disabled:opacity-40">
              “{e}”
            </button>
          ))}
        </div>
      </section>
      {secure.dialogs}
    </div>
  );
}
