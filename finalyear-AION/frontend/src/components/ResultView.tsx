import { FindHitCard, openFindPage, type FindHit } from "./FindResults";
import Icon from "./Icon";
import { Meter } from "./Charts";
import { fmtBytes, shortPath } from "./ui";

/** Renders the structured output of an agent action in a readable form. */
export default function ResultView({ action, output }: { action?: string | null; output: any }) {
  if (!output || typeof output !== "object") return null;
  const a = action || output.action;

  // ---------------------------------------------------------- everyday agents
  if (a === "play_music" || a === "play_youtube") {
    return (
      <div className="text-[11px] text-slate-300">
        <p className="flex items-center gap-2 text-sm text-slate-100"><Icon name="playpause" size={15} className="text-neon" />{output.message}</p>
        {output.songs?.length > 1 && (
          <p className="mt-1 text-slate-400">Up next: {output.songs.slice(1, 6).join(" · ")}{output.count > 6 ? ` … (+${output.count - 6})` : ""}</p>
        )}
      </div>
    );
  }
  if (a === "set_volume" || a === "set_brightness") {
    const value = a === "set_volume" ? output.volume : output.brightness;
    return (
      <div className="space-y-1 text-[11px] text-slate-300">
        <p>{output.message}</p>
        {typeof value === "number" && <Meter label={a === "set_volume" ? (output.muted ? "Volume (muted)" : "Volume") : "Brightness"} value={value} />}
      </div>
    );
  }
  if (a === "get_weather" && output.current) {
    return (
      <div className="text-[11px] text-slate-300">
        <p className="text-sm text-slate-100">{output.message}</p>
        <div className="mt-1 flex flex-wrap gap-2">
          {(output.forecast || []).map((d: any) => (
            <span key={d.date} className="rounded border border-line px-2 py-1">
              {new Date(d.date).toLocaleDateString(undefined, { weekday: "short" })}: {Math.round(d.min)}–{Math.round(d.max)}°C, {d.sky}
              {d.rain_chance != null ? `, rain ${d.rain_chance}%` : ""}
            </span>
          ))}
        </div>
        <p className="mt-1 text-slate-500">Source: {output.source}</p>
      </div>
    );
  }
  if (a === "show_notes") {
    return (
      <div className="text-[11px] text-slate-300">
        <p>{output.message}</p>
        <ul className="mt-1 list-disc pl-5">{(output.notes || []).map((n: any) => <li key={n.id}>{n.text}{n.list !== "notes" ? <span className="text-slate-500"> · {n.list}</span> : null}</li>)}</ul>
      </div>
    );
  }
  if (a === "list_reminders") {
    return (
      <div className="text-[11px] text-slate-300">
        <p>{output.message}</p>
        <ul className="mt-1 list-disc pl-5">{(output.reminders || []).map((r: any) => (
          <li key={r.id}>{new Date(r.due_at).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}: {r.message}</li>
        ))}</ul>
      </div>
    );
  }
  if (a === "list_contacts") {
    return (
      <div className="text-sm text-slate-200">
        <p>{output.message}</p>
        <ul className="mt-1 text-[13px] text-slate-400">
          {(output.contacts || []).map((c: any) => <li key={c.phone}>{c.name} · +{c.phone}</li>)}
        </ul>
      </div>
    );
  }
  if (a === "search_file_contents") {
    const hits: FindHit[] = output.matches || [];
    return (
      <div className="text-sm text-slate-200">
        <p>{output.message}</p>
        {hits.length > 0 && (
          <ul className="mt-2 space-y-2">
            {hits.slice(0, 8).map((h) => <FindHitCard key={h.path} hit={h} keyword={output.keyword} />)}
          </ul>
        )}
        <button onClick={() => openFindPage(output.keyword, output.path)}
          className="mt-2 text-[13px] font-medium text-neon hover:underline">
          {hits.length > 8 || output.ended !== "done" ? "See all results in Find in files →" : "Open in Find in files →"}
        </button>
      </div>
    );
  }
  if (a === "check_scam") {
    const look = output.verdict === "scam" ? "text-red-300" : output.verdict === "suspicious" ? "text-warn" : "text-good";
    return (
      <div className="text-sm text-slate-200">
        <p className={`font-semibold ${look}`}>{output.title}</p>
        <ul className="mt-1 list-disc pl-5 text-[13px] text-slate-300">
          {(output.reasons || []).map((r: any) => <li key={r.code + r.en}>{r.en}</li>)}
        </ul>
        <p className="mt-1 text-[13px]">{output.advice}</p>
      </div>
    );
  }
  if (a === "list_applications") {
    return <p className="text-[11px] text-slate-300">{output.message} {(output.apps || []).slice(0, 40).join(", ")}</p>;
  }
  if (["media_control", "open_application", "set_dark_mode", "open_settings_page", "take_screenshot", "set_reminder",
       "set_timer", "cancel_reminder", "add_note", "remove_note", "open_website", "google_search", "current_time",
       "calculate", "send_whatsapp", "save_contact", "remove_contact", "emergency_alert",
       "set_emergency_contacts"].includes(a)) {
    return <p className="text-sm text-slate-100">{output.message}</p>;
  }

  if (a === "preview_organization") {
    return (
      <div className="space-y-1 text-[11px] text-slate-300">
        <p>{output.message}</p>
        <table className="w-full text-left">
          <thead className="text-slate-400"><tr><th>Folder</th><th>Files</th><th>Size</th><th>Examples</th></tr></thead>
          <tbody>
            {(output.categories || []).map((c: any) => (
              <tr key={c.category}><td className="pr-2 text-slate-100">{c.category}</td><td>{c.count}</td>
                <td>{fmtBytes(c.size)}</td><td className="truncate text-slate-400">{c.examples.join(", ")}</td></tr>
            ))}
          </tbody>
        </table>
        {output.skipped?.length > 0 && <p className="text-slate-400">Skipped {output.skipped.length} (partial downloads, shortcuts, hidden or very recent files).</p>}
      </div>
    );
  }

  if (a === "organize_directory") {
    return (
      <div className="text-[11px] text-slate-300">
        <p>{output.message}</p>
        <ul className="mt-1 max-h-32 overflow-auto text-slate-400">
          {(output.moves || []).slice(0, 40).map((m: any) => <li key={m.destination}>{shortPath(m.source)} → {shortPath(m.destination)}</li>)}
        </ul>
        {output.errors?.length > 0 && <p className="mt-1 text-warn">Not moved: {output.errors.map((e: any) => shortPath(e.path)).join(", ")}</p>}
      </div>
    );
  }

  if (a === "find_duplicates") {
    return (
      <div className="text-[11px] text-slate-300">
        <p>{output.message} Scanned {output.scanned} file(s).</p>
        <ul className="mt-1 max-h-48 space-y-1 overflow-auto">
          {(output.groups || []).slice(0, 30).map((g: any) => (
            <li key={g.keep} className="rounded border border-line p-1">
              <p className="text-slate-100">Keep: {shortPath(g.keep)} <span className="text-slate-400">({fmtBytes(g.size)})</span></p>
              {g.duplicates.map((d: any) => <p key={d.path} className="text-slate-400">copy: {shortPath(d.path)}</p>)}
            </li>
          ))}
        </ul>
      </div>
    );
  }

  if (a === "remove_duplicates") {
    return (
      <div className="text-[11px] text-slate-300">
        <p>{output.message}</p>
        {output.skipped?.length > 0 && <ul className="text-warn">{output.skipped.map((s: any) => <li key={s.path}>{shortPath(s.path)}: {s.reason}</li>)}</ul>}
      </div>
    );
  }

  if (a === "summarize_document") {
    return (
      <div className="space-y-2 text-[12px] text-slate-200">
        <p className="text-[11px] text-slate-400">
          {output.stats?.pages} page(s) · {output.stats?.words} words · ~{output.stats?.reading_minutes} min read · {output.method}
        </p>
        <ol className="list-decimal space-y-1 pl-5">
          {(output.summary || []).map((s: any, i: number) => <li key={i}>“{s.text}” <span className="text-[10px] text-slate-500">p.{s.page}</span></li>)}
        </ol>
        {output.keywords?.length > 0 && <p className="text-[11px] text-slate-400">Key terms: {output.keywords.join(", ")}</p>}
      </div>
    );
  }

  if (a === "ask_document") {
    return (
      <div className="space-y-2 text-[12px] text-slate-200">
        <p className="text-[11px] text-slate-400">{output.message} ({output.method})</p>
        {(output.passages || []).map((p: any, i: number) => (
          <blockquote key={i} className="border-l-2 border-neon/60 pl-2">“{p.text}” <span className="text-[10px] text-slate-500">p.{p.page}</span></blockquote>
        ))}
      </div>
    );
  }

  if (a === "compare_documents") {
    return (
      <div className="text-[11px] text-slate-300">
        <p className="text-slate-100">{output.message}</p>
        <p>Shared terms: {output.shared_terms?.join(", ") || "-"}</p>
        <p>Only in first: {output.distinctive_a?.join(", ") || "-"}</p>
        <p>Only in second: {output.distinctive_b?.join(", ") || "-"}</p>
      </div>
    );
  }

  if (a === "system_health") {
    return (
      <div className="space-y-2 text-[11px] text-slate-300">
        <p className="text-slate-100">Health score {output.health_score}/100 · up {output.uptime_hours} h</p>
        <div className="grid gap-2 sm:grid-cols-2">
          <Meter label={`CPU (${output.cpu?.threads} threads)`} value={output.cpu?.percent ?? 0} />
          <Meter label={`Memory (${output.memory?.used_gb}/${output.memory?.total_gb} GB)`} value={output.memory?.percent ?? 0} />
          {(output.disks || []).map((d: any) => <Meter key={d.mount} label={`Drive ${d.mount} (${d.free_gb} GB free)`} value={d.percent} warnAt={90} />)}
          {output.battery && <Meter label={`Battery${output.battery.plugged_in ? " (charging)" : ""}`} value={100 - output.battery.percent} warnAt={80} />}
        </div>
        {output.battery && <p>Battery: {output.battery.percent}%</p>}
        <p className="text-slate-400">Heaviest programs: {(output.heaviest_programs || []).slice(0, 5).map((p: any) => `${p.name} (${Math.round(p.memory_mb)} MB)`).join(", ")}</p>
        {(output.warnings || []).map((w: string) => <p key={w} className="text-warn">! {w}</p>)}
      </div>
    );
  }

  if (a === "folder_size_report") {
    return (
      <div className="text-[11px] text-slate-300">
        <p className="text-slate-100">{output.message}</p>
        <div className="mt-1 grid gap-2 sm:grid-cols-2">
          <ul>{(output.subfolders || []).map((s: any) => <li key={s.name}>{s.name}: <span className="text-slate-100">{s.size}</span></li>)}</ul>
          <ul className="text-slate-400">{(output.largest_files || []).slice(0, 8).map((f: any) => <li key={f.path}>{shortPath(f.path)} · {f.size}</li>)}</ul>
        </div>
      </div>
    );
  }

  if (a === "smart_search" || a === "find_files") {
    const matches = output.matches || (output.details?.files || []);
    return (
      <div className="text-[11px] text-slate-300">
        <p>{output.message}</p>
        <ul className="mt-1 max-h-40 overflow-auto text-slate-400">
          {matches.slice(0, 50).map((m: any) => (
            <li key={m.path}>{shortPath(m.path)}{m.size_mb != null ? ` · ${m.size_mb} MB` : ""}{m.modified ? ` · ${m.modified.slice(0, 10)}` : ""}</li>
          ))}
        </ul>
      </div>
    );
  }

  if (a === "list_directory") {
    const items = output.details?.items || output.details?.entries || [];
    return (
      <div className="text-[11px] text-slate-300">
        <p>{output.message}</p>
        <ul className="mt-1 max-h-32 overflow-auto text-slate-400">{items.slice(0, 40).map((i: any) => <li key={i.path || i.name}>{i.name}</li>)}</ul>
      </div>
    );
  }

  return output.message ? <p className="text-[11px] text-slate-300">{output.message}</p> : null;
}
