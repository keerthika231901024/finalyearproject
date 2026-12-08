import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, sendJSON } from "../services/features";

/**
 * Voice for AION, done by the AION backend (works in the desktop window, where the
 * browser's speech API is not available):
 * - push-to-talk: the microphone opens when the button is pressed and closes when
 *   the user stops speaking; audio is kept in memory only and never saved;
 * - spoken replies use the Windows voices, when "Speak replies" is on in Settings;
 * - the language is stored by AION (Settings > Voice), not in the page.
 */

/** Kept for older code: settings are stored by AION now. */
export const VOICE_REPLIES_KEY = "aion.voiceReplies";
export const VOICE_LANG_KEY = "aion.voiceLang";
export function readSetting(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}
export function writeSetting(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* not persisted */
  }
}

export function voiceSupported() {
  return true;
}

// ---------------------------------------------------------------- language
let uiLang = "en";
/** "ta" when the voice language is Tamil, "hi" for Hindi, otherwise "en". */
export function setUiLanguage(voiceLanguage: string) {
  uiLang = voiceLanguage.startsWith("ta") ? "ta" : voiceLanguage.startsWith("hi") ? "hi" : "en";
}
export function uiLanguage() { return uiLang; }

/**
 * Shows and speaks an answer in the user's language: AION writes it in Tamil when Tamil is
 * chosen (from the action's result, or a fixed phrase key), otherwise the English message is used.
 */
export async function reply(opts: { action?: string; output?: any; ok?: boolean; message?: string; key?: string; force?: boolean }) {
  try {
    const res = await sendJSON<{ text: string; spoken: boolean }>("/api/voice/reply", {
      action: opts.action, output: opts.output ? JSON.parse(JSON.stringify(opts.output)) : undefined,
      ok: opts.ok ?? true, message: (opts.message || "").slice(0, 2000), key: opts.key,
      force: (opts.force ?? false) || handsFreeOn,
    });
    return res.text || opts.message || "";
  } catch {
    return opts.message || "";
  }
}

// ---------------------------------------------------------------- hands-free state
let handsFreeOn = false;
/** In hands-free mode every reply is spoken (the user may not be looking at the screen). */
export function setHandsFreeActive(on: boolean) { handsFreeOn = on; }
export function handsFreeActive() { return handsFreeOn; }

/** A question on screen (allow / confirm) that can be answered by saying "yes" or "no". */
let answerHandler: ((yes: boolean) => void) | null = null;
export function setVoiceQuestion(handler: ((yes: boolean) => void) | null, spokenQuestion?: string) {
  answerHandler = handler;
  if (handler && spokenQuestion && handsFreeOn) {
    speak(uiLang === "ta" ? `${spokenQuestion} ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.` : `${spokenQuestion} Say yes or no.`, true);
  }
}
export function hasVoiceQuestion() { return answerHandler !== null; }
export function answerVoiceQuestion(yes: boolean) {
  const handler = answerHandler;
  answerHandler = null;
  handler?.(yes);
  return handler !== null;
}

/** Speaks a reply if spoken replies are on (decided by AION's settings) or hands-free mode is on. */
export function speak(text: string, force = false) {
  if (!text.trim()) return;
  void sendJSON("/api/voice/speak", { text: text.slice(0, 600), force: force || handsFreeOn }).catch(() => undefined);
}

export function stopVoice() {
  void sendJSON("/api/voice/stop").catch(() => undefined);
}

export function useVoice(onFinal: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [heard, setHeard] = useState<string | null>(null);
  const active = useRef(false);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (active.current) stopVoice();
    };
  }, []);

  const toggle = useCallback(() => {
    if (active.current) {
      stopVoice();
      return;
    }
    active.current = true;
    setError(null);
    setHeard(null);
    setListening(true);
    sendJSON<{ text: string; command: string; language: string }>("/api/voice/listen", {})
      .then((res) => {
        if (!mounted.current) return;
        setHeard(res.text);
        const command = (res.command || res.text || "").trim();
        if (command) onFinal(command);
      })
      .catch((e) => {
        if (!mounted.current) return;
        setError(e instanceof ApiError ? String(e.message) : "Voice input failed. Is AION running?");
      })
      .finally(() => {
        active.current = false;
        if (mounted.current) setListening(false);
      });
  }, [onFinal]);

  return {
    listening,
    interim: listening ? "Listening… speak now" : heard ? `Heard: “${heard}”` : "",
    heard,
    error,
    toggle,
    supported: true,
  };
}
