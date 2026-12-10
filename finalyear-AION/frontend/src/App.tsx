import { useCallback, useEffect, useState, type ComponentType } from "react";
import CarePrompt from "./components/CarePrompt";
import Icon from "./components/Icon";
import Logo from "./components/Logo";
import { applyEasyView, easyViewOn, onEasyViewChange, readPage, setEasyView } from "./services/accessibility";
import Onboarding from "./components/Onboarding";
import { speak } from "./hooks/useVoice";
import AssistantPage from "./pages/AssistantPage";
import EvaluationPage from "./pages/EvaluationPage";
import FindPage from "./pages/FindPage";
import HistoryPage from "./pages/HistoryPage";
import HomePage from "./pages/HomePage";
import LearnedPage from "./pages/LearnedPage";
import MemoryPage from "./pages/MemoryPage";
import MonitorPage from "./pages/MonitorPage";
import RemindersNotesPage from "./pages/RemindersNotesPage";
import ResearchPage from "./pages/ResearchPage";
import SecurityPage from "./pages/SecurityPage";
import SettingsPage from "./pages/SettingsPage";
import ToolsPage from "./pages/ToolsPage";
import WorkflowStudio from "./pages/WorkflowStudio";
import { fetchMemory } from "./services/api";
import { monitorSocketUrl } from "./services/features";
import { VoiceProvider, useVoiceCommander, type VoicePage } from "./voice/VoiceCommander";

type PageDef = {
  id: string; label: string; icon: string; component: ComponentType; group: string;
  simple?: boolean; aliases: string[]; openable?: boolean;
};

// aliases: what people say to go there ("go to reminders"). openable: "open <name>" also means this page
// (not for Settings / Security, where "open ..." means the Windows app).
const PAGES: PageDef[] = [
  { id: "home", label: "Home", icon: "home", component: HomePage, group: "Everyday", simple: true, aliases: ["home", "home page", "start", "main page"], openable: true },
  { id: "assistant", label: "Assistant", icon: "chat", component: AssistantPage, group: "Everyday", simple: true, aliases: ["assistant", "chat"], openable: true },
  { id: "reminders", label: "Reminders & Notes", icon: "bell", component: RemindersNotesPage, group: "Everyday", simple: true, aliases: ["reminders", "reminder", "notes", "reminders and notes", "timers", "lists"], openable: true },
  { id: "find", label: "Find in files", icon: "search", component: FindPage, group: "Everyday", simple: true, aliases: ["find in files", "find files", "file search", "search files"], openable: true },
  { id: "tools", label: "Smart Tools", icon: "grid", component: ToolsPage, group: "Work", aliases: ["smart tools", "tools"], openable: true },
  { id: "studio", label: "Workflow Studio", icon: "flow", component: WorkflowStudio, group: "Work", aliases: ["workflow studio", "studio", "workflows"], openable: true },
  { id: "research", label: "Research", icon: "doc", component: ResearchPage, group: "Work", aliases: ["research", "research papers"], openable: true },
  { id: "learned", label: "Learned Workflows", icon: "sparkle", component: LearnedPage, group: "Intelligence", aliases: ["learned workflows", "learned", "learning"], openable: true },
  { id: "history", label: "History & Undo", icon: "history", component: HistoryPage, group: "Intelligence", aliases: ["history", "history and undo", "undo history"], openable: true },
  { id: "memory", label: "Memory", icon: "database", component: MemoryPage, group: "Intelligence", aliases: ["memory"], openable: true },
  { id: "monitor", label: "Live Monitor", icon: "activity", component: MonitorPage, group: "System", aliases: ["monitor", "live monitor"], openable: true },
  { id: "evaluation", label: "Evaluation", icon: "chart", component: EvaluationPage, group: "System", aliases: ["evaluation", "tests"], openable: true },
  { id: "security", label: "Security", icon: "shield", component: SecurityPage, group: "System", aliases: ["security", "permissions", "aion security"] },
  { id: "settings", label: "Settings", icon: "sliders", component: SettingsPage, group: "System", simple: true, aliases: ["settings", "aion settings", "voice settings", "preferences"] },
];

/** Menu labels in Tamil (shown when the voice language is Tamil). */
const TA_LABELS: Record<string, string> = {
  home: "முகப்பு", assistant: "உதவியாளர்", reminders: "நினைவூட்டல் & குறிப்புகள்", find: "கோப்புகளுக்குள் தேடு", tools: "ஸ்மார்ட் கருவிகள்",
  studio: "பணிப்பாய்வு ஸ்டுடியோ", research: "ஆராய்ச்சி", learned: "கற்ற பணிப்பாய்வுகள்", history: "வரலாறு & செயல்தவிர்",
  memory: "நினைவகம்", monitor: "நேரடி கண்காணிப்பு", evaluation: "மதிப்பீடு", security: "பாதுகாப்பு", settings: "அமைப்புகள்",
  Everyday: "அன்றாடம்", Work: "வேலை", Intelligence: "நுண்ணறிவு", System: "அமைப்பு",
  tagline: "அன்றாட AI உதவியாளர்கள்", signedIn: "பயனர்", simple: "எளிய முறை",
  voice: "குரல்", press: "அழுத்திப் பேசுங்கள்", listening: "கேட்கிறேன்…", wake: "“ஐயன்…” என்று சொல்லுங்கள்",
  starting: "தொடங்குகிறது…", handsFree: "கை இல்லா முறை", readPage: "படி", bigText: "பெரிய எழுத்து",
};
const EN_LABELS: Record<string, string> = {
  tagline: "Everyday AI agents", signedIn: "Signed in as", simple: "Simple mode", voice: "Voice", press: "Press to speak",
  listening: "Listening…", wake: "Listening for “AION…”", starting: "Starting…", handsFree: "Hands-free", readPage: "Read page", bigText: "Bigger text",
};

function pageFromHash() {
  const id = window.location.hash.replace("#/", "").replace("#", "");
  return PAGES.some((p) => p.id === id) ? id : "home";
}

type Alert = { id: number; title: string; message: string };

export default function App() {
  const [ready, setReady] = useState(false);
  const [needsOnboarding, setNeedsOnboarding] = useState(true);
  const [page, setPage] = useState(pageFromHash);
  const [userName, setUserName] = useState("");
  const [simple, setSimple] = useState(false);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [lang, setLang] = useState("en");

  const loadPrefs = () => fetchMemory()
    .then((data) => {
      const name = data?.preferences?.user_name;
      setUserName(name || "");
      setSimple(data?.preferences?.simple_mode === "1");
      applyEasyView(data?.preferences?.easy_view === "1");
      setLang(String(data?.preferences?.voice_language || "en-IN").startsWith("ta") ? "ta" : "en");
      setNeedsOnboarding(!name);
    });

  useEffect(() => {
    loadPrefs().catch(() => setNeedsOnboarding(true)).finally(() => setReady(true));
    const onHash = () => setPage(pageFromHash());
    const onSettings = () => void loadPrefs().catch(() => undefined);
    window.addEventListener("hashchange", onHash);
    window.addEventListener("aion:settings", onSettings);
    return () => {
      window.removeEventListener("hashchange", onHash);
      window.removeEventListener("aion:settings", onSettings);
    };
  }, []);

  // Reminders and timers: a pop-up in AION (the Windows notification is shown by the backend).
  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: number | undefined;
    const connect = () => monitorSocketUrl().then((url) => {
      if (closed) return;
      ws = new WebSocket(url);
      ws.onmessage = (m) => {
        try {
          const e = JSON.parse(m.data);
          if (e.type === "reminder") {
            setAlerts((a) => [...a, { id: e.id, title: e.title || "Reminder", message: e.message }]);
            speak(`${e.title || "Reminder"}: ${e.message}`);
          } else if (e.type === "care_question") {
            window.dispatchEvent(new Event("aion:care"));
          } else if (e.type === "care_closed") {
            window.dispatchEvent(new Event("aion:care"));
            if (e.status === "ALERTED") setAlerts((a) => [...a, { id: -e.id, title: "Check-in", message: e.alert_result }]);
          }
        } catch {
          /* ignore */
        }
      };
      ws.onclose = () => { if (!closed) retry = window.setTimeout(connect, 5000); };
    }).catch(() => { if (!closed) retry = window.setTimeout(connect, 5000); });
    void connect();
    return () => { closed = true; window.clearTimeout(retry); ws?.close(); };
  }, []);

  const go = useCallback((id: string) => {
    window.location.hash = `#/${id}`;
    setPage(id);
    window.scrollTo({ top: 0 });
  }, []);

  const background = "min-h-screen bg-[#111827] text-slate-100";

  if (!ready) return <main className={background} />;
  if (needsOnboarding) {
    return (
      <main className={background}>
        <div className="mx-auto flex min-h-screen max-w-5xl items-center justify-center px-4">
          <Onboarding onDone={() => { setNeedsOnboarding(false); void loadPrefs().catch(() => undefined); }} />
        </div>
      </main>
    );
  }

  const visible = simple ? PAGES.filter((p) => p.simple) : PAGES;
  const Current = visible.find((p) => p.id === page)?.component || HomePage;
  const groups = [...new Set(visible.map((p) => p.group))];
  const L = (key: string, fallback?: string) => (lang === "ta" ? TA_LABELS[key] : EN_LABELS[key]) || fallback || key;
  const voicePages: VoicePage[] = visible.map(({ id, label, aliases, openable }) => ({ id, label: L(id, label), aliases, openable }));

  return (
    <VoiceProvider pages={voicePages} go={go}>
    <main className={`${background} flex`}>
      <nav className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r border-line bg-[#0b0f19] px-3 py-5" aria-label="Main">
        <div className="mb-5 flex items-center gap-2.5 px-2">
          <Logo size={38} />
          <div>
            <p className="text-lg font-bold tracking-wide text-slate-100">AION</p>
            <p className={`text-[10px] text-slate-500 ${lang === "ta" ? "" : "uppercase tracking-[0.18em]"}`}>{L("tagline")}</p>
          </div>
        </div>
        <div className="no-scrollbar flex-1 space-y-4 overflow-auto">
          {groups.map((group) => (
            <div key={group}>
              {!simple && <p className={`mb-1.5 px-3 text-[10px] font-medium text-slate-500 ${lang === "ta" ? "" : "uppercase tracking-[0.16em]"}`}>{L(group)}</p>}
              {visible.filter((p) => p.group === group).map((p) => (
                <button key={p.id} onClick={() => go(p.id)} aria-current={page === p.id ? "page" : undefined}
                  className={`flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-[13px] transition ${
                    page === p.id ? "bg-neon/15 font-semibold text-neon" : "text-slate-300 hover:bg-white/[0.05] hover:text-slate-100"}`}>
                  <Icon name={p.icon} size={17} className={page === p.id ? "text-neon" : ""} />{L(p.id, p.label)}
                </button>
              ))}
            </div>
          ))}
        </div>
        <VoiceBar L={L} />
        <p className="mt-3 px-3 text-[11px] text-slate-500">
          {userName ? `${L("signedIn")} ${userName}` : "Local session"}{simple ? ` · ${L("simple")}` : ""}
        </p>
      </nav>
      <section className="min-w-0 flex-1 px-8 py-6">
        <div className="mx-auto max-w-5xl"><Current /></div>
      </section>

      <CarePrompt />
      {alerts.length > 0 && (
        <div className="fixed bottom-5 right-5 z-50 w-80 space-y-2" role="alert">
          {alerts.map((a) => (
            <div key={`${a.id}-${a.title}`} className="rounded-2xl border border-neon bg-[#1a2233] p-4 shadow-2xl">
              <p className="flex items-center gap-2 text-sm font-semibold text-neon"><Icon name="bell" size={16} />{a.title}</p>
              <p className="mt-1 text-base text-slate-100">{a.message}</p>
              <button onClick={() => setAlerts((list) => list.filter((x) => x !== a))}
                className="mt-3 rounded-lg border border-line px-3 py-1 text-sm text-slate-200 hover:border-neon">OK</button>
            </div>
          ))}
        </div>
      )}
    </main>
    </VoiceProvider>
  );
}

/** Speak button and hands-free switch, on every page. */
function VoiceBar({ L }: { L: (key: string) => string }) {
  const voice = useVoiceCommander();
  const [easy, setEasy] = useState(easyViewOn());
  useEffect(() => onEasyViewChange(setEasy), []);
  return (
    <div className="mt-4 rounded-2xl border border-line bg-[#111827] p-3 shadow-soft">
      <div className="flex items-center gap-2">
        <button onClick={voice.listenOnce} aria-label={voice.listening && !voice.handsFree ? "Stop listening" : "Speak"}
          className={`flex h-9 w-9 items-center justify-center rounded-full border transition ${
            voice.listening ? "border-neon bg-neon text-[#0b0f19]" : "border-transparent bg-neon/15 text-neon hover:bg-neon hover:text-[#0b0f19]"}`}>
          <Icon name={voice.listening && !voice.handsFree ? "stop" : "mic"} size={16} />
        </button>
        <div className="min-w-0 flex-1">
          <p className="text-[12px] font-medium text-slate-200">{L("voice")}</p>
          <p className="truncate text-[11px] text-slate-500">
            {voice.handsFree ? (voice.listening ? L("wake") : L("starting"))
              : voice.listening ? L("listening") : L("press")}
          </p>
        </div>
      </div>
      <button role="switch" aria-checked={voice.handsFree} onClick={() => void voice.setHandsFree(!voice.handsFree)}
        className="mt-2.5 flex w-full items-center justify-between rounded-lg px-1 text-[12px] text-slate-300 hover:text-slate-100">
        {L("handsFree")}
        <span className={`relative h-5 w-9 rounded-full transition ${voice.handsFree ? "bg-neon" : "bg-slate-700"}`}>
          <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-[#ffffff] shadow transition-all ${voice.handsFree ? "left-[18px]" : "left-0.5"}`} />
        </span>
      </button>
      <div className="mt-2 grid grid-cols-2 gap-1.5">
        <button onClick={readPage} className="flex items-center justify-center gap-1.5 rounded-lg border border-line px-2 py-1.5 text-[11px] text-slate-300 hover:border-neon hover:text-neon">
          <Icon name="speaker" size={13} />{L("readPage")}
        </button>
        <button onClick={() => void setEasyView(!easy)} aria-pressed={easy}
          className={`flex items-center justify-center gap-1.5 rounded-lg border px-2 py-1.5 text-[11px] ${easy ? "border-neon bg-neon/15 text-neon" : "border-line text-slate-300 hover:border-neon hover:text-neon"}`}>
          <span className="text-[13px] font-bold leading-none">A+</span>{L("bigText")}
        </button>
      </div>
      {voice.heard && <p className="mt-2 truncate text-[11px] text-slate-400">“{voice.heard}”</p>}
      {voice.error && <p className="mt-1 text-[11px] text-warn">{voice.error}</p>}
    </div>
  );
}
