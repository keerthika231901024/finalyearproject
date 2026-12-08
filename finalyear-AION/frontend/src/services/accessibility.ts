import { speak, uiLanguage } from "../hooks/useVoice";
import { savePreference } from "./api";
import { runTool } from "./features";

/* Read aloud and easy-to-see mode, for people who find the screen hard to read. */

const ta = () => uiLanguage() === "ta";

/** Speaks long text in sentence-sized pieces (the speech queue plays them in order). */
export function readAloud(text: string) {
  const clean = text.replace(/\s+/g, " ").trim().slice(0, 4000);
  if (!clean) return;
  const pieces: string[] = [];
  let current = "";
  for (const sentence of clean.split(/(?<=[.!?।])\s+/)) {
    if ((current + " " + sentence).length > 500 && current) { pieces.push(current); current = ""; }
    current = current ? `${current} ${sentence}` : sentence;
  }
  if (current) pieces.push(current);
  pieces.forEach((p) => speak(p.slice(0, 600), true));
}

/** The text of the page that is open (not the sidebar), skipping buttons and hidden parts. */
export function pageText(): string {
  const root = document.querySelector("main > section") as HTMLElement | null;
  if (!root) return "";
  const copy = root.cloneNode(true) as HTMLElement;
  copy.querySelectorAll("button, svg, input, select, textarea, [aria-hidden=true], script, style").forEach((n) => n.remove());
  return (copy.innerText || copy.textContent || "").replace(/[“”]/g, "").replace(/\s*\n+\s*/g, ". ").replace(/\.{2,}/g, ".");
}

export function readPage() {
  const text = pageText();
  readAloud(text || (ta() ? "இந்தப் பக்கத்தில் படிக்க எதுவும் இல்லை." : "There is nothing to read on this page."));
}

export async function readNotes(list?: string) {
  const r: any = await runTool("show_notes", list ? { list_name: list } : {});
  const notes: Array<{ list: string; text: string }> = r?.output?.notes || r?.notes || [];
  if (!notes.length) { readAloud(ta() ? "குறிப்புகள் எதுவும் இல்லை." : "You have no notes."); return; }
  const lists = [...new Set(notes.map((n) => n.list))];
  const parts = lists.map((l) => {
    const items = notes.filter((n) => n.list === l).map((n) => n.text).join(", ");
    return ta() ? `${l === "notes" ? "குறிப்புகள்" : l + " பட்டியல்"}: ${items}.` : `${l === "notes" ? "Notes" : "Your " + l + " list"}: ${items}.`;
  });
  readAloud(parts.join(" "));
}

export async function readReminders() {
  const r: any = await runTool("list_reminders", {});
  const items: Array<{ message: string; due_at: string; repeat?: string }> = r?.output?.reminders || r?.reminders || [];
  if (!items.length) { readAloud(ta() ? "நினைவூட்டல்கள் எதுவும் இல்லை." : "You have no reminders."); return; }
  const when = (i: { due_at: string; repeat?: string }) => {
    const d = new Date(i.due_at);
    const time = d.toLocaleTimeString(ta() ? "ta-IN" : "en-IN", { hour: "numeric", minute: "2-digit" });
    if (i.repeat === "daily") return ta() ? `தினமும் ${time}` : `every day at ${time}`;
    return d.toLocaleString(ta() ? "ta-IN" : "en-IN", { weekday: "long", hour: "numeric", minute: "2-digit" });
  };
  readAloud((ta() ? "உங்கள் நினைவூட்டல்கள்: " : "Your reminders: ") + items.map((i) => `${i.message}, ${when(i)}.`).join(" "));
}

// ------------------------------------------------------------ easy to see
const listeners = new Set<(on: boolean) => void>();

export function easyViewOn() {
  return document.documentElement.classList.contains("easy");
}

/** Applies the mode without saving (used at start-up from the saved preference). */
export function applyEasyView(on: boolean) {
  document.documentElement.classList.toggle("easy", on);
  listeners.forEach((fn) => fn(on));
}

export async function setEasyView(on: boolean, announce = false) {
  applyEasyView(on);
  if (announce) {
    speak(on ? (ta() ? "பெரிய எழுத்து முறை இயக்கப்பட்டது." : "Easy-to-see mode is on.")
      : (ta() ? "சாதாரண எழுத்து முறை." : "Easy-to-see mode is off."), true);
  }
  try { await savePreference("easy_view", on ? "1" : "0"); } catch { /* still applied for this session */ }
}

export function onEasyViewChange(fn: (on: boolean) => void) {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}
