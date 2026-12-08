import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import {
  answerVoiceQuestion, hasVoiceQuestion, setHandsFreeActive, setUiLanguage, speak, stopVoice, uiLanguage,
} from "../hooks/useVoice";
import { ApiError, saveVoiceSettings, sendJSON, voiceStatus } from "../services/features";
import { readNotes, readPage, readReminders, setEasyView } from "../services/accessibility";

/**
 * Voice control of the whole app, so AION can be used without hands:
 *
 * - push-to-talk (the microphone button), or hands-free mode (opt-in, in the sidebar
 *   or Settings): AION keeps listening while its window is open and acts only on
 *   sentences that start with "AION" ("AION, play music"). After a reply it listens
 *   for a follow-up for a few seconds without needing the name again.
 * - app commands are handled here: "go to settings", "go back", "scroll down",
 *   "click save", "type hello", "press enter", "yes" / "no" for questions on screen,
 *   "stop", "stop listening", "what can I say".
 * - everything else ("play music", "open WhatsApp", "remind me…") is a task, run by
 *   the Home page through the normal planner and security checks.
 */

export type VoicePage = { id: string; label: string; aliases: string[]; openable?: boolean };

/** What the app itself says, in English and Tamil. */
const SAY: Record<string, { en: string; ta: string }> = {
  yes: { en: "Yes?", ta: "சொல்லுங்கள்?" },
  cancelled: { en: "Cancelled.", ta: "ரத்து செய்யப்பட்டது." },
  on: { en: "Hands-free mode is on. Say AION, then your request.", ta: "கை இல்லா முறை இயக்கப்பட்டது. ஐயன் என்று சொல்லிவிட்டு கேளுங்கள்." },
  off: { en: "Hands-free mode is off.", ta: "கை இல்லா முறை நிறுத்தப்பட்டது." },
  noButton: { en: "I couldn't find {x} on this screen.", ta: "இந்தத் திரையில் {x} இல்லை." },
  noPage: { en: "There is no page called {x}.", ta: "{x} என்ற பக்கம் இல்லை." },
  noSend: { en: "There is nothing to send.", ta: "அனுப்ப எதுவும் இல்லை." },
  noBox: { en: "There is no text box on this screen.", ta: "இந்தத் திரையில் எழுதும் பெட்டி இல்லை." },
};
export function say(key: string, x = "") {
  const entry = SAY[key];
  const text = (uiLanguage() === "ta" ? entry.ta : entry.en).replace("{x}", x);
  return text;
}
type Runner = (goal: string) => void;

type VoiceApi = {
  listening: boolean;
  handsFree: boolean;
  heard: string | null;
  error: string | null;
  listenOnce: () => void;
  setHandsFree: (on: boolean) => Promise<void>;
  /** Typed text goes through the same commands as speech. */
  submit: (text: string) => void;
  registerRunner: (runner: Runner | null) => void;
};

const VoiceContext = createContext<VoiceApi | null>(null);

export function useVoiceCommander(): VoiceApi {
  const ctx = useContext(VoiceContext);
  if (!ctx) throw new Error("useVoiceCommander must be used inside <VoiceProvider>");
  return ctx;
}

// "AION" is often transcribed as Ayan, Aeon, Ion, "AI on", "eye on"...
const WAKE = /^\s*(?:(?:hey|hi|hello|ok|okay)[\s,]+)?(?:aion|a\.?i\.?o\.?n|a ion|ai on|aeon|eon|ion|ayan|aayan|ayon|aiyan|eye on|i on)\b[\s,.:;!-]*/i;

/** The command after the wake word, "" for the wake word alone, or null when it was not said. */
export function stripWake(text: string): string | null {
  const m = WAKE.exec(text);
  return m ? text.slice(m[0].length).trim() : null;
}

const clean = (t: string) => t.toLowerCase().replace(/[.,!?]+$/g, "").replace(/\s+/g, " ").trim();

const YES = /^(yes|yeah|yep|yup|ok|okay|sure|allow( it)?|confirm|go ahead|do it|haan|ha|aam|ஆம்|हाँ|हां)$/i;
const NO = /^(no|nope|cancel|deny|don'?t|do not|stop|nahi|illa|இல்லை|नहीं)$/i;

export const HELP_TA = "நீங்கள் சொல்லலாம்: பாட்டு போடு. சத்தம் கூட்டு. வாட்ஸ்அப் திற. 10 நிமிடம் கழித்து தண்ணீர் குடிக்க நினைவூட்டு. "
  + "சென்னை வானிலை. என் கணினி பற்றி சொல்லு. செட்டிங்ஸ்க்கு போ. பின்னால் போ. கீழே போ. நிறுத்து. "
  + "இந்தப் பக்கத்தை படி. பெரிய எழுத்து. அவசர நேரத்தில் உதவி வேண்டும் என்று சொல்லுங்கள். "
  + "கை இல்லா முறையில் ஒவ்வொரு முறையும் முதலில் ஐயன் என்று சொல்லுங்கள்.";
export const HELP = "You can say: play music. Set volume to 50. Open WhatsApp. Remind me in 10 minutes to drink water. "
  + "Weather in Chennai. Tell me about my PC. Go to settings. Go back. Scroll down. Click a button by its name. "
  + "Read this page. Read my reminders. Bigger text. In an emergency, say help me. "
  + "Type, followed by words. Stop. In hands-free mode, start each request with AION.";

function visibleClickables(): HTMLElement[] {
  const nodes = document.querySelectorAll<HTMLElement>("button, a, [role=button], label, summary, select");
  return [...nodes].filter((el) => {
    if ((el as HTMLButtonElement).disabled) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  });
}

function labelOf(el: HTMLElement) {
  return clean((el.getAttribute("aria-label") || el.textContent || el.getAttribute("title") || "")
    .replace(/[^\p{L}\p{N}\s&'-]/gu, " "));
}

function clickByName(name: string): string | null {
  const wanted = clean(name);
  const items = visibleClickables();
  const exact = items.find((el) => labelOf(el) === wanted);
  const starts = items.find((el) => labelOf(el).startsWith(wanted));
  const contains = items.find((el) => labelOf(el).includes(wanted));
  const target = exact || starts || contains;
  if (!target) return null;
  target.scrollIntoView({ block: "center" });
  target.click();
  if (target instanceof HTMLLabelElement || target instanceof HTMLSelectElement) target.focus();
  return labelOf(target);
}

function textField(): HTMLInputElement | HTMLTextAreaElement | null {
  const active = document.activeElement;
  if (active instanceof HTMLTextAreaElement) return active;
  if (active instanceof HTMLInputElement && !["checkbox", "radio", "button", "submit"].includes(active.type)) return active;
  const first = document.querySelector<HTMLInputElement | HTMLTextAreaElement>(
    "section input:not([type]), section input[type=text], section input[type=search], section textarea");
  return first;
}

function typeText(text: string): boolean {
  const field = textField();
  if (!field) return false;
  const proto = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  const value = field.value ? `${field.value} ${text}` : text;
  setter?.call(field, value);
  field.dispatchEvent(new Event("input", { bubbles: true }));
  field.focus();
  return true;
}

function clearText(): boolean {
  const field = textField();
  if (!field) return false;
  const proto = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value")?.set?.call(field, "");
  field.dispatchEvent(new Event("input", { bubbles: true }));
  return true;
}

function submitText(): boolean {
  const field = textField();
  const form = field?.form;
  if (!form) return false;
  form.requestSubmit();
  return true;
}

const sleep = (ms: number) => new Promise((r) => window.setTimeout(r, ms));

export function VoiceProvider({ pages, go, children }: { pages: VoicePage[]; go: (id: string) => void; children: ReactNode }) {
  const [listening, setListening] = useState(false);
  const [handsFree, setHandsFreeState] = useState(false);
  const [heard, setHeard] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const runner = useRef<Runner | null>(null);
  const pending = useRef<string | null>(null);
  const awakeUntil = useRef(0);
  const pagesRef = useRef(pages);
  pagesRef.current = pages;

  useEffect(() => {
    const load = () => voiceStatus().then((s) => {
      setHandsFreeState(!!s.hands_free);
      setHandsFreeActive(!!s.hands_free);
      setUiLanguage(s.language);
    }).catch(() => undefined);
    void load();
    window.addEventListener("aion:settings", load);
    return () => window.removeEventListener("aion:settings", load);
  }, []);

  const registerRunner = useCallback((r: Runner | null) => {
    runner.current = r;
    if (r && pending.current) {
      const goal = pending.current;
      pending.current = null;
      r(goal);
    }
  }, []);

  const findPage = (name: string, verb: string) => {
    const n = clean(name).replace(/^(the|my|aion)\s+/, "").replace(/\s+(page|screen|tab|section)$/, "");
    const page = pagesRef.current.find((p) => p.aliases.includes(n) || clean(p.label) === n);
    if (!page) return null;
    // "open settings" / "open security" mean the Windows apps; "go to settings" means AION's page.
    if (verb === "open" && !page.openable && !/\b(page|screen|tab)$/.test(clean(name))) return null;
    return page;
  };

  /** Runs one request. Returns quickly: tasks run in the background so "yes"/"no" can still be heard. */
  const handle = useCallback((raw: string) => {
    const text = raw.trim();
    const t = clean(text);
    if (!t) return;
    setHeard(text);

    if (hasVoiceQuestion()) {
      if (YES.test(t)) { answerVoiceQuestion(true); return; }
      if (NO.test(t)) { answerVoiceQuestion(false); speak(say("cancelled")); return; }
    }
    if (/^(stop|stop it|stop talking|be quiet|quiet|silence|shut up|enough)$/.test(t)) { stopVoice(); return; }
    if (/^(stop listening|go to sleep|sleep|goodbye|bye|(turn |switch )?(off|stop) hands[- ]?free|hands[- ]?free off)$/.test(t)) {
      void setHandsFreeRef.current(false);
      speak(say("off"), true);
      return;
    }
    if (/^((turn |switch )?on hands[- ]?free|hands[- ]?free on|start listening)$/.test(t)) {
      void setHandsFreeRef.current(true);
      return;
    }
    if (/^(help|what can i say|what can you do|commands)$/.test(t)) { speak(uiLanguage() === "ta" ? HELP_TA : HELP, true); return; }

    // Read aloud and easy-to-see mode.
    if (/^(read (this |the )?(page|screen)|read (it|aloud|it out|out loud)|read to me)$/.test(t)) { readPage(); return; }
    const notesList = /^read (?:out )?(?:my |the )?(?:(shopping|to-?do|todo) list|notes?(?: and lists?)?|lists?)$/.exec(t);
    if (notesList) { void readNotes(notesList[1]?.replace("todo", "to-do")); return; }
    if (/^read (?:out )?(?:my |the )?(reminders?|alarms?)$/.test(t)) { void readReminders(); return; }
    if (/^((turn |switch )?on )?(easy[- ]?(to[- ]?see|view|reading)|big(ger)? (text|letters|font)|large (text|letters|font))( mode)?( on)?$|^make (the |it )?(text |letters |everything )?bigger$/.test(t)) {
      void setEasyView(true, true); return;
    }
    if (/^(turn |switch )?off (easy[- ]?(to[- ]?see|view|reading)|big(ger)? (text|letters|font))( mode)?$|^(easy[- ]?(to[- ]?see|view)|big text)( mode)? off$|^(normal|small(er)?) (text|letters|font)$|^make (the |it )?(text |letters |everything )?smaller$/.test(t)) {
      void setEasyView(false, true); return;
    }

    if (/^(go )?back$/.test(t)) { window.history.back(); return; }
    if (/^(go )?(home|to home)$/.test(t)) { go("home"); return; }
    const scroll = /^(scroll|page|move|go) (down|up)$|^(scroll )?(to the )?(top|bottom)$/.exec(t);
    if (scroll) {
      const dir = scroll[2] || scroll[4];
      if (dir === "top") window.scrollTo({ top: 0, behavior: "smooth" });
      else if (dir === "bottom") window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
      else window.scrollBy({ top: (dir === "down" ? 1 : -1) * window.innerHeight * 0.7, behavior: "smooth" });
      return;
    }
    const nav = /^(go to|goto|go|take me to|switch to|show me|show|open)\s+(.+)$/.exec(t);
    if (nav) {
      const page = findPage(nav[2], nav[1]);
      if (page) { go(page.id); speak(`${page.label}.`); return; }
      const hidden = /^(go to|take me to|switch to)$/.test(nav[1]);
      if (hidden) { speak(say("noPage", nav[2])); return; }
    }
    const click = /^(click|press|tap|select|choose|tick|check)\s+(on\s+)?(the\s+)?(.+?)(\s+button)?$/.exec(t);
    if (click && !/^(enter|return)$/.test(click[4])) {
      const done = clickByName(click[4]);
      if (!done) speak(say("noButton", click[4]));
      return;
    }
    if (/^(press |hit )?(enter|submit|send|search)$/.test(t)) { if (!submitText()) speak(say("noSend")); return; }
    if (/^(clear|clear (the )?(text|box|field))$/.test(t)) { clearText(); return; }
    const type = /^(type|write in the box|enter text)\s+(.+)$/i.exec(text);
    if (type) { if (!typeText(type[2])) speak(say("noBox")); return; }

    // Anything else is a task for the agents, run on the Home page.
    if (runner.current) runner.current(text);
    else { pending.current = text; go("home"); }
  }, [go]);

  const setHandsFree = useCallback(async (on: boolean) => {
    setHandsFreeState(on);
    setHandsFreeActive(on);
    if (!on) stopVoice();
    try {
      await saveVoiceSettings({ hands_free: on });
    } catch {
      /* the mode still works for this session */
    }
    if (on) speak(say("on"), true);
  }, []);
  const setHandsFreeRef = useRef(setHandsFree);
  setHandsFreeRef.current = setHandsFree;

  // Push-to-talk: one sentence, no wake word needed.
  const listenOnce = useCallback(() => {
    if (handsFree) {
      // Already listening: the next sentence is taken without "AION".
      awakeUntil.current = Date.now() + 12000;
      speak(say("yes"), true);
      return;
    }
    if (listening) { stopVoice(); return; }
    setError(null);
    setListening(true);
    sendJSON<{ text: string; command: string }>("/api/voice/listen", {})
      .then((res) => handle((res.command || res.text || "").trim()))
      .catch((e) => setError(e instanceof ApiError ? String(e.message) : "Voice input failed. Is AION running?"))
      .finally(() => setListening(false));
  }, [handsFree, listening, handle]);

  // Hands-free loop: listen, act on "AION ..." sentences, listen again.
  useEffect(() => {
    if (!handsFree) return;
    let alive = true;
    void (async () => {
      await sleep(1200);
      while (alive) {
        let text = "";
        setListening(true);
        try {
          const res = await sendJSON<{ text: string; command: string }>(
            "/api/voice/listen", { quiet: true, wait_seconds: 10 });
          text = (res.command || res.text || "").trim();
          setError(null);
        } catch (e) {
          if (!alive) break;
          setError(e instanceof ApiError ? String(e.message) : "Voice input failed. Is AION running?");
          setListening(false);
          await sleep(4000);
          continue;
        }
        if (!alive) break;
        if (!text) continue;
        const command = stripWake(text);
        const awake = Date.now() < awakeUntil.current || hasVoiceQuestion();
        if (command === null && !awake) continue; // not addressed to AION
        if (command === "") {
          awakeUntil.current = Date.now() + 12000;
          speak(say("yes"), true);
          continue;
        }
        handle(command ?? text);
        awakeUntil.current = Date.now() + 10000; // follow-up without the name
      }
      setListening(false);
    })();
    return () => {
      alive = false;
      void sendJSON("/api/voice/stop").catch(() => undefined);
      setListening(false);
    };
  }, [handsFree, handle]);

  // Typed Tamil / Hindi is translated like speech, so "செட்டிங்ஸ்க்கு போ" also opens Settings.
  const submit = useCallback((text: string) => {
    if (!/[஀-௿ऀ-ॿ]/.test(text)) { handle(text); return; }
    sendJSON<{ command: string }>("/api/voice/translate", { text })
      .then((res) => {
        const command = (res.command || text).replace(/^AION\s+/i, "");
        setHeard(text);
        handle(command);
        setHeard(text);
      })
      .catch(() => handle(text));
  }, [handle]);

  const api: VoiceApi = { listening, handsFree, heard, error, listenOnce, setHandsFree, submit, registerRunner };
  return <VoiceContext.Provider value={api}>{children}</VoiceContext.Provider>;
}
