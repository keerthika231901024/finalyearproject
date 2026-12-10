import { useCallback, useEffect, useRef, useState } from "react";
import { FindHitCard, type FindHit } from "../components/FindResults";
import Icon from "../components/Icon";
import { PageHeader, inputClass } from "../components/ui";
import { useSecureAction } from "../hooks/useSecureAction";
import { speak, uiLanguage } from "../hooks/useVoice";
import { getJSON, sendJSON } from "../services/features";

type Job = {
  id: string; state: "running" | "finished"; ended?: string; keyword: string; directory: string; total: number;
  results: FindHit[]; message: string; error?: string | null;
  progress: { files_seen: number; files_read: number; current_folder: string; seconds: number; skipped_cloud: number };
};

const PLACES = [
  { label: "Whole user folder", value: "" }, { label: "Documents", value: "Documents" },
  { label: "Downloads", value: "Downloads" }, { label: "Desktop", value: "Desktop" },
];

/** Find in files: which files mention a word, and where they are. Live scan, nothing is stored. */
export default function FindPage() {
  const secure = useSecureAction();
  const ta = uiLanguage() === "ta";
  const [keyword, setKeyword] = useState("");
  const [place, setPlace] = useState("");
  const [custom, setCustom] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | undefined>();

  const poll = useCallback((id: string) => {
    window.clearTimeout(timer.current);
    getJSON<Job>(`/api/find/${id}`).then((j) => {
      setJob(j);
      if (j.state === "running") timer.current = window.setTimeout(() => poll(id), 700);
      else speak(j.error ? j.error : `${j.total} files found.`);
    }).catch((e) => setError(e.message || String(e)));
  }, []);

  const start = useCallback(async (word: string, directory: string) => {
    if (!word.trim()) return;
    setError(null); setJob(null);
    try {
      const j = await secure.run("search_file_contents", () =>
        sendJSON<Job>("/api/find/start", { keyword: word, directory: directory || null }));
      if (j) { setJob(j); poll(j.id); }
    } catch (e: any) {
      setError(e.message || String(e));
    }
  }, [poll, secure]);

  // A search asked for by voice ("find files that mention invoice") arrives here.
  useEffect(() => {
    const pick = () => {
      const raw = sessionStorage.getItem("aion:find");
      if (!raw) return;
      sessionStorage.removeItem("aion:find");
      const { keyword: k, directory: d } = JSON.parse(raw);
      setKeyword(k);
      const known = PLACES.find((p) => p.value && d && d.toLowerCase().endsWith("\\" + p.value.toLowerCase()));
      if (known) setPlace(known.value); else if (d) { setPlace("custom"); setCustom(d); } else setPlace("");
      void start(k, known ? known.value : d || "");
    };
    pick();
    window.addEventListener("aion:find", pick);
    return () => { window.removeEventListener("aion:find", pick); window.clearTimeout(timer.current); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const directory = place === "custom" ? custom.trim() : place;
  const running = job?.state === "running";
  const stop = () => job && void sendJSON(`/api/find/${job.id}/stop`).catch(() => undefined);

  return (
    <div className="space-y-5">
      <PageHeader title={ta ? "கோப்புகளுக்குள் தேடு" : "Find in files"}
        subtitle={ta ? "ஒரு சொல் எந்தக் கோப்புகளில் உள்ளது, அவை எங்கே உள்ளன என்று காட்டும்."
          : "Type a word. AION looks inside your files and shows which ones mention it, and where they are."} />

      <section className="rounded-2xl border border-line bg-[#1a2233] p-5 shadow-soft">
        <form onSubmit={(e) => { e.preventDefault(); void start(keyword, directory); }} className="flex flex-wrap gap-2">
          <input value={keyword} onChange={(e) => setKeyword(e.target.value)} autoFocus maxLength={200}
            aria-label={ta ? "தேட வேண்டிய சொல்" : "Word to look for"}
            placeholder={ta ? "எ.கா. GST number, internship, \"project report\"" : "e.g. GST number, internship, \"project report\""}
            className={`${inputClass} !w-auto min-w-[260px] flex-1 text-base`} />
          {running ? (
            <button type="button" onClick={stop} className="flex items-center gap-2 rounded-xl border border-warn px-5 py-2 text-sm font-semibold text-warn">
              <Icon name="stop" size={14} />{ta ? "நிறுத்து" : "Stop"}</button>
          ) : (
            <button type="submit" disabled={!keyword.trim()} className="flex items-center gap-2 rounded-xl bg-neon px-5 py-2 text-sm font-semibold text-[#0b0f19] disabled:opacity-40">
              <Icon name="search" size={15} />{ta ? "தேடு" : "Search"}</button>
          )}
        </form>
        <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px]">
          <span className="text-slate-400">{ta ? "எங்கே:" : "Look in:"}</span>
          {[...PLACES, { label: "Another folder…", value: "custom" }].map((p) => (
            <button key={p.label} onClick={() => setPlace(p.value)} disabled={running}
              className={`rounded-full border px-3 py-1 ${place === p.value ? "border-neon bg-neon/15 text-neon" : "border-line text-slate-300 hover:border-neon"}`}>
              {p.label}</button>
          ))}
          {place === "custom" && (
            <input value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="D:\College" aria-label="Folder to search"
              className={`${inputClass} !w-64`} />
          )}
        </div>
        <p className="mt-2 text-[11px] text-slate-500">
          Several words: files that have all of them. "Quoted words": that exact phrase. Reads text, PDF, Word, Excel,
          PowerPoint and code files; photos, videos and programs are found by name only. Nothing is saved or sent anywhere.
        </p>
      </section>

      {error && <p className="text-sm text-warn">{error}</p>}

      {job && (
        <section aria-live="polite" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-sm text-slate-200">
              {running ? (
                <><span className="mr-2 inline-block h-2 w-2 animate-pulse rounded-full bg-neon" />
                  Searching… {job.progress.files_seen.toLocaleString()} files checked, {job.total} found</>
              ) : (job.error || job.message)}
            </p>
            {running && <p className="max-w-[50%] truncate text-[11px] text-slate-500" title={job.progress.current_folder}>{job.progress.current_folder}</p>}
          </div>
          {job.results.length > 0 ? (
            <ul className="space-y-2">
              {job.results.map((h) => <FindHitCard key={h.path} hit={h} keyword={job.keyword} secureRun={secure.run} />)}
            </ul>
          ) : !running && !job.error && (
            <p className="rounded-xl border border-line bg-[#1a2233] p-4 text-sm text-slate-300">
              No file mentions “{job.keyword}”. Try fewer or different words, or another folder.
            </p>
          )}
          {job.total > job.results.length && <p className="text-[12px] text-slate-400">Showing the first {job.results.length} of {job.total}.</p>}
        </section>
      )}
      {secure.dialogs}
    </div>
  );
}
