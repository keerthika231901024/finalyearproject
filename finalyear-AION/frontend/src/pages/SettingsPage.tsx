import { useCallback, useEffect, useState } from "react";
import ContactsCard from "../components/ContactsCard";
import CaregiverCard from "../components/CaregiverCard";
import EmergencyCard from "../components/EmergencyCard";
import LocalAICard from "../components/LocalAICard";
import { easyViewOn, onEasyViewChange, setEasyView } from "../services/accessibility";
import Icon from "../components/Icon";
import { Button, Card, ErrorNote, Field, PageHeader, inputClass } from "../components/ui";
import { speak, useVoice } from "../hooks/useVoice";
import { fetchMemory, savePreference } from "../services/api";
import { saveVoiceSettings, sendJSON, voiceStatus, type VoiceStatus } from "../services/features";
import { useVoiceCommander } from "../voice/VoiceCommander";

/** Tells the rest of the app (sidebar, Home) that settings changed. */
export function announceSettingsChanged() {
  window.dispatchEvent(new Event("aion:settings"));
}

export default function SettingsPage() {
  const [name, setName] = useState("");
  const [savedName, setSavedName] = useState(false);
  const [simple, setSimple] = useState(false);
  const [status, setStatus] = useState<VoiceStatus | null>(null);
  const [city, setCity] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const test = useVoice(useCallback(() => undefined, []));  // only shows what was heard
  const commander = useVoiceCommander();

  useEffect(() => {
    fetchMemory().then((m) => {
      setName(m.preferences?.user_name || "");
      setSimple(m.preferences?.simple_mode === "1");
    }).catch(() => undefined);
    voiceStatus().then((s) => { setStatus(s); setCity(s.home_city || ""); }).catch((e) => setError(String(e.message || e)));
  }, []);

  async function update(change: { language?: string; replies?: boolean; home_city?: string; engine?: string }, done: string) {
    setError(null);
    try {
      const s = await saveVoiceSettings(change);
      setStatus(s);
      setNote(done);
      announceSettingsChanged();
    } catch (e: any) {
      setError(e.message || String(e));
    }
  }

  const [easy, setEasy] = useState(easyViewOn());
  useEffect(() => onEasyViewChange(setEasy), []);

  async function toggleSimple(on: boolean) {
    setSimple(on);
    await savePreference("simple_mode", on ? "1" : "0");
    announceSettingsChanged();
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Settings" />
      <ErrorNote error={error} />
      {note && <p className="flex items-center gap-1.5 text-sm text-neon"><Icon name="check" size={15} />{note}</p>}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Voice">
          {!status ? <p className="text-xs text-slate-400">Loading…</p> : (
            <div className="space-y-3">
              <Field label="Language you speak">
                <select value={status.language} className={inputClass}
                  onChange={(e) => update({ language: e.target.value }, `Language set to ${status.languages[e.target.value]}`)}>
                  {Object.entries(status.languages).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
                </select>
              </Field>
              {status.language === "ta-IN" && (
                <div className="rounded-lg border border-neon/30 bg-neon/5 p-3 text-[12px] text-slate-300">
                  <p className="font-medium text-slate-100">தமிழ் உதவி இயக்கத்தில் உள்ளது (Tamil assistance is on)</p>
                  <p className="mt-1">பேசலாம் அல்லது தமிழில் எழுதலாம்: “வாட்ஸ்அப் திற”, “பாட்டு போடு”, “சத்தம் கூட்டு”,
                    “மாலை 5 மணிக்கு அம்மாவுக்கு போன் பண்ண நினைவூட்டு”, “சென்னை வானிலை”, “செட்டிங்ஸ்க்கு போ”.
                    AION பதில்களைத் தமிழில் காட்டும்.</p>
                  {!status.spoken_language_available && (
                    <div className="mt-2 border-t border-white/10 pt-2">
                      <p>To hear replies <b>spoken in Tamil</b>, add the free Tamil voice to Windows (one time):
                        Speech settings → <i>Manage voices</i> → <i>Add voices</i> → <b>Tamil (India)</b>. Windows asks you to
                        confirm. Until then, replies are shown in Tamil and spoken in English.</p>
                      <Button small onClick={() => void sendJSON("/api/voice/install-help").catch(() => undefined)}>
                        Open Windows speech settings
                      </Button>
                    </div>
                  )}
                </div>
              )}
              <p className="text-[11px] text-slate-400">
                In Tamil and Hindi AION understands everyday commands (play songs, volume, open apps, time, weather,
                timers, screenshot). For anything else, speak in English. The Home screen buttons also switch to this language.
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <Button onClick={test.toggle} kind={test.listening ? "danger" : "primary"}>
                  <span className="inline-flex items-center gap-1.5"><Icon name={test.listening ? "stop" : "mic"} size={15} />
                    {test.listening ? "Stop" : "Test the microphone"}</span>
                </Button>
                <span className="text-sm text-slate-200">
                  {test.listening ? "Listening… say something" : test.heard ? `Heard: “${test.heard}”` : ""}
                </span>
              </div>
              {test.error && <p className="text-xs text-warn">{test.error}</p>}
              <p className="text-[11px] text-slate-400">
                Microphone: {status.microphone.available ? status.microphone.name : "not found - check Windows Settings > Privacy > Microphone"}
              </p>

              <label className="flex items-center gap-2 text-sm text-slate-200">
                <input type="checkbox" checked={status.replies}
                  onChange={(e) => update({ replies: e.target.checked }, e.target.checked ? "AION will speak its replies" : "Spoken replies are off")} />
                Speak AION's replies aloud
              </label>
              <div className="flex items-center gap-2">
                <Button small onClick={() => speak("Hello, I am AION. I can play music, open apps and set reminders for you.", true)}>
                  <span className="inline-flex items-center gap-1.5"><Icon name="speaker" size={15} />Test voice</span>
                </Button>
                {!status.spoken_language_available && !status.language.startsWith("en") && (
                  <span className="text-[11px] text-warn">
                    No {status.languages[status.language]} voice is installed in Windows, so replies are spoken in English.
                    Add one in Windows Settings &gt; Time &amp; language &gt; Speech.
                  </span>
                )}
              </div>
              <p className="flex gap-2 rounded-lg border border-line/60 p-2 text-[11px] text-slate-400">
                <Icon name="lock" size={14} className="mt-0.5" />
                <span>{status.privacy} Typing always works offline.</span></p>
              <OfflineVoice status={status} onChange={setStatus} update={update} />
            </div>
          )}
        </Card>

        <Card title="Hands-free mode">
          <label className="flex items-center gap-2 text-sm text-slate-200">
            <input type="checkbox" checked={commander.handsFree} onChange={(e) => void commander.setHandsFree(e.target.checked)} />
            Control AION completely by voice
          </label>
          <p className="mt-2 text-[12px] text-slate-400">For people who cannot use a mouse or keyboard. While AION is open it
            listens for sentences that start with <b className="text-slate-200">“AION”</b> and speaks every reply.</p>
          <ul className="mt-2 list-disc space-y-0.5 pl-5 text-[12px] text-slate-300">
            <li>“AION, play music” · “AION, open WhatsApp” · “AION, tell me about my PC”</li>
            <li>“AION, go to settings” · “go back” · “scroll down” · “click save”</li>
            <li>“AION, type hello” · “press enter” · answer questions with “yes” / “no”</li>
            <li>“AION, stop” (quiet) · “AION, stop listening” (turns this off) · “what can I say”</li>
          </ul>
          <p className="mt-2 text-[11px] text-slate-500">After AION replies you can say a follow-up within 10 seconds
            without saying “AION” again. Turn on spoken replies above to hear answers in push-to-talk mode too.</p>
        </Card>

        <Card title="Simple mode">
          <label className="flex items-center gap-2 text-sm text-slate-200">
            <input type="checkbox" checked={simple} onChange={(e) => void toggleSimple(e.target.checked)} />
            Show only the everyday pages (Home, Assistant, Reminders &amp; Notes, Settings)
          </label>
          <p className="mt-2 text-[11px] text-slate-400">Good for family members who are not technical. Advanced pages
            (Workflow Studio, Monitor, Evaluation, Security…) come back when this is turned off.</p>
          <label className="mt-4 flex items-center gap-2 text-sm text-slate-200">
            <input type="checkbox" checked={easy} onChange={(e) => void setEasyView(e.target.checked)} />
            Easy-to-see mode: bigger text and buttons, stronger contrast
          </label>
          <p className="mt-1 text-[11px] text-slate-400">Or say “bigger text” / “பெரிய எழுத்து”. Say “read this page” to hear
            what is on the screen, or “read my reminders”.</p>
          <div className="mt-4">
            <Field label="Your city (for the weather)">
              <div className="flex gap-2">
                <input value={city} onChange={(e) => setCity(e.target.value)} className={inputClass} placeholder="e.g. Chennai" />
                <Button onClick={() => update({ home_city: city }, "City saved")}>Save</Button>
              </div>
            </Field>
          </div>
        </Card>

        <ContactsCard />
        <EmergencyCard />
        <CaregiverCard />
        <LocalAICard />

        <Card title="Profile">
          <Field label="Your name"><input value={name} onChange={(e) => setName(e.target.value)} className={inputClass} /></Field>
          <div className="mt-3 flex items-center gap-2">
            <Button kind="primary" onClick={async () => { await savePreference("user_name", name); setSavedName(true); announceSettingsChanged(); }}>Save</Button>
            {savedName && <span className="text-xs text-good">Saved</span>}
          </div>
        </Card>

        <Card title="Desktop app">
          <ul className="list-disc space-y-1 pl-5 text-xs text-slate-300">
            <li>Double-click <code className="text-neon">run_desktop.bat</code> to start AION in its own window.</li>
            <li>An AION icon appears in the system tray (Open / Quit).</li>
            <li>Press <b>Ctrl + Shift + Space</b> anywhere to bring AION to the front.</li>
            <li>AION listens only on this PC (127.0.0.1) and needs a per-launch session key.</li>
          </ul>
        </Card>
      </div>
    </div>
  );
}

/** Choose online (Google) or offline (Whisper on this PC) speech recognition. */
function OfflineVoice({ status, onChange, update }: {
  status: VoiceStatus; onChange: (s: VoiceStatus) => void;
  update: (change: { engine?: string }, done: string) => Promise<void>;
}) {
  const off = status.offline;
  const [busy, setBusy] = useState(false);
  // While downloading, check every few seconds.
  useEffect(() => {
    if (off?.state !== "downloading") return;
    const timer = window.setInterval(() => { void voiceStatus().then(onChange).catch(() => undefined); }, 4000);
    return () => window.clearInterval(timer);
  }, [off?.state, onChange]);
  if (!off) return null;
  const ready = off.state === "ready";

  async function download() {
    setBusy(true);
    try { await sendJSON("/api/voice/offline/download"); onChange(await voiceStatus()); } finally { setBusy(false); }
  }

  return (
    <div className="rounded-lg border border-line/60 p-3">
      <p className="text-sm font-medium text-slate-100">Speech recognition</p>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        {(["online", "offline"] as const).map((engine) => (
          <label key={engine} className={`flex cursor-pointer items-start gap-2 rounded-lg border p-2 text-[12px] ${
            (status.engine || "online") === engine ? "border-neon bg-neon/10" : "border-line"} ${engine === "offline" && !ready ? "opacity-50" : ""}`}>
            <input type="radio" name="engine" className="mt-0.5 accent-[#a3e635]" checked={(status.engine || "online") === engine}
              disabled={engine === "offline" && !ready}
              onChange={() => void update({ engine }, engine === "offline" ? "Voice is now recognised on this PC" : "Voice uses Google's online recogniser")} />
            <span>
              <b className="text-slate-100">{engine === "online" ? "Online (Google)" : "Offline (on this PC)"}</b><br />
              <span className="text-slate-400">{engine === "online"
                ? "Most accurate, best for Tamil. Needs the internet."
                : "No internet needed; your voice never leaves this PC. English works well, Tamil is less accurate."}</span>
            </span>
          </label>
        ))}
      </div>
      {!ready && (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-[12px] text-slate-300">
          {off.state === "downloading" ? <span>Downloading the offline voice (about {off.size_mb} MB)… you can keep using AION.</span> : (
            <>
              <Button small onClick={() => void download()} disabled={busy || !off.installed}>
                Download offline voice (about {off.size_mb} MB)
              </Button>
              {!off.installed && <span className="text-warn">The faster-whisper package is not installed.</span>}
            </>
          )}
          {off.error && <span className="text-warn">{off.error}</span>}
        </div>
      )}
      {ready && <p className="mt-2 text-[11px] text-slate-400">Offline voice is downloaded. When the internet is down AION switches to it automatically.</p>}
    </div>
  );
}
