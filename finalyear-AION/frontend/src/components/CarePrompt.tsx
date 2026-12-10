import { useCallback, useEffect, useRef, useState } from "react";
import Icon from "./Icon";
import { getJSON, sendJSON } from "../services/features";
import { setVoiceQuestion, speak, uiLanguage } from "../hooks/useVoice";
import { useVoiceCommander } from "../voice/VoiceCommander";

type Check = { id: number; kind: "medicine" | "checkin"; label: string; can_snooze: boolean };

const T = {
  en: {
    medTitle: "Did you do it?", okTitle: "Are you okay?", took: "Yes, done", later: "Not yet",
    fine: "I'm okay", help: "I need help", sayYes: "Say “yes” or press a button.",
    medSpoken: (l: string) => `Did you do it? ${l}.`, okSpoken: "Are you okay?",
  },
  ta: {
    medTitle: "செய்துவிட்டீர்களா?", okTitle: "நீங்கள் நலமா?", took: "ஆம், செய்துவிட்டேன்", later: "இன்னும் இல்லை",
    fine: "நான் நலம்", help: "உதவி வேண்டும்", sayYes: "“ஆம்” என்று சொல்லுங்கள் அல்லது பொத்தானை அழுத்துங்கள்.",
    medSpoken: (l: string) => `${l}. செய்துவிட்டீர்களா?`, okSpoken: "நீங்கள் நலமா?",
  },
};

/** The caregiver check-in question: big buttons, read aloud, answerable by "yes" / "no". */
export default function CarePrompt() {
  const voice = useVoiceCommander();
  const [check, setCheck] = useState<Check | null>(null);
  const spokenFor = useRef<number | null>(null);
  const L = T[uiLanguage() === "ta" ? "ta" : "en"];

  const load = useCallback(() => {
    getJSON<{ pending: Check[] }>("/api/care/pending")
      .then((r) => setCheck(r.pending[0] || null))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    load();
    const id = window.setInterval(load, 60_000);
    window.addEventListener("aion:care", load);
    return () => { window.clearInterval(id); window.removeEventListener("aion:care", load); };
  }, [load]);

  const answer = useCallback(async (a: "done" | "later" | "help") => {
    if (!check) return;
    setVoiceQuestion(null);
    try {
      await sendJSON(`/api/care/${check.id}/answer`, { answer: a });
    } catch { /* the question stays; it is asked again */ }
    setCheck(null);
    if (a === "help") voice.submit("help me"); // the normal emergency flow, with its own "send?" step
    load();
  }, [check, load, voice]);

  useEffect(() => {
    if (!check) return;
    const spoken = check.kind === "medicine" ? L.medSpoken(check.label) : L.okSpoken;
    setVoiceQuestion((yes) => {
      if (yes) void answer("done");
      else if (check.kind === "checkin") void answer("help");
      else if (check.can_snooze) void answer("later");
    }, spoken);
    if (spokenFor.current !== check.id) {
      spokenFor.current = check.id;
      speak(spoken, true);
    }
    return () => setVoiceQuestion(null);
  }, [check, answer, L]);

  if (!check) return null;
  const med = check.kind === "medicine";
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-6" role="dialog" aria-modal="true"
      aria-labelledby="care-title">
      <div className="w-full max-w-md rounded-3xl border border-neon bg-[#1a2233] p-7 text-center shadow-2xl">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-neon/15 text-neon">
          <Icon name={med ? "bell" : "heart"} size={28} />
        </div>
        <h2 id="care-title" className="mt-4 text-2xl font-semibold text-slate-50">{med ? L.medTitle : L.okTitle}</h2>
        {med && <p className="mt-2 text-lg text-slate-200">{check.label}</p>}
        <p className="mt-2 text-sm text-slate-400">{L.sayYes}</p>
        <div className="mt-6 grid gap-3">
          <button onClick={() => void answer("done")} autoFocus
            className="rounded-2xl bg-neon px-5 py-4 text-lg font-semibold text-[#0b0f19] hover:brightness-110">
            {med ? L.took : L.fine}
          </button>
          {med ? (
            check.can_snooze && (
              <button onClick={() => void answer("later")}
                className="rounded-2xl border border-line px-5 py-3 text-base text-slate-200 hover:border-neon">{L.later}</button>
            )
          ) : (
            <button onClick={() => void answer("help")}
              className="rounded-2xl border border-danger bg-danger/15 px-5 py-3 text-base font-semibold text-red-200 hover:bg-danger/25">
              {L.help}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
