import { useState } from "react";
import Icon from "./Icon";
import { runTool } from "../services/features";

export type FindHit = {
  name: string; path: string; folder: string; name_match: boolean; content_match: boolean; hits: number;
  snippets: { where: string; text: string }[]; note: string; size_kb?: number; modified?: string;
};

function terms(keyword: string): string[] {
  const phrases = [...keyword.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  const words = keyword.replace(/"[^"]*"/g, " ").split(/\s+/).map((w) => w.replace(/^[.,;:!?()[\]{}']+|[.,;:!?()[\]{}']+$/g, ""));
  return [...phrases, ...words].filter(Boolean);
}

/** The text with every search word marked. */
export function Highlight({ text, keyword }: { text: string; keyword: string }) {
  const list = terms(keyword).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!list.length) return <>{text}</>;
  const parts = text.split(new RegExp(`(${list.join("|")})`, "gi"));
  return <>{parts.map((p, i) => (i % 2 ? <mark key={i} className="rounded bg-neon/25 px-0.5 text-neon">{p}</mark> : <span key={i}>{p}</span>))}</>;
}

const when = (iso?: string) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
const size = (kb?: number) => (kb == null ? "" : kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(kb))} KB`);

/** One found file: name, where it is, the lines that mention the keyword, and buttons to find it. */
export function FindHitCard({ hit, keyword, secureRun }: {
  hit: FindHit; keyword: string;
  secureRun?: <T>(action: string, call: (confirmed: boolean) => Promise<T>) => Promise<T | null>;
}) {
  const [copied, setCopied] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function show() {
    setErr(null);
    try {
      const call = () => runTool("open_in_explorer", { path: hit.path });
      if (secureRun) await secureRun("open_in_explorer", call); else await call();
    } catch (e: any) { setErr(e.message || String(e)); }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(hit.path); setCopied(true); window.setTimeout(() => setCopied(false), 1500); }
    catch { setErr("Could not copy. Select the location text instead."); }
  }
  return (
    <li className="rounded-xl border border-line bg-[#111827] p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-[15px] font-semibold text-slate-100" title={hit.name}><Highlight text={hit.name} keyword={keyword} /></p>
          <p className="break-all text-[12px] text-slate-400" title={hit.path}>{hit.folder}</p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {hit.content_match ? `Mentioned inside${hit.hits > 1 ? ` · ${hit.hits} times` : ""}` : "Matched by name"}
            {hit.modified ? ` · ${when(hit.modified)}` : ""}{hit.size_kb != null ? ` · ${size(hit.size_kb)}` : ""}
            {hit.note ? ` · ${hit.note}` : ""}
          </p>
        </div>
        <div className="flex shrink-0 gap-2">
          <button onClick={() => void show()} className="flex items-center gap-1.5 rounded-lg bg-neon/15 px-3 py-1.5 text-[12px] font-medium text-neon hover:bg-neon hover:text-[#0b0f19]">
            <Icon name="folder" size={14} />Show in folder</button>
          <button onClick={() => void copy()} className="rounded-lg border border-line px-3 py-1.5 text-[12px] text-slate-200 hover:border-neon">
            {copied ? "Copied" : "Copy location"}</button>
        </div>
      </div>
      {hit.snippets.length > 0 && (
        <ul className="mt-2 space-y-1 border-l-2 border-neon/40 pl-3">
          {hit.snippets.map((s, i) => (
            <li key={i} className="text-[13px] text-slate-300">
              {s.where && <span className="mr-2 rounded bg-[#222c40] px-1.5 py-0.5 text-[11px] text-slate-400">{s.where}</span>}
              <Highlight text={s.text} keyword={keyword} />
            </li>
          ))}
        </ul>
      )}
      {err && <p className="mt-2 text-[12px] text-warn">{err}</p>}
    </li>
  );
}

/** Opens the Find in files page with this search ready to run. */
export function openFindPage(keyword: string, directory?: string) {
  sessionStorage.setItem("aion:find", JSON.stringify({ keyword, directory: directory || "" }));
  window.location.hash = "#/find";
  window.dispatchEvent(new Event("aion:find"));
}
