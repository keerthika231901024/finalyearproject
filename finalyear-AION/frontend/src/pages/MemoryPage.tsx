import { useEffect, useState } from "react";
import { Button, Card, Empty, ErrorNote, Field, PageHeader, inputClass, shortPath } from "../components/ui";
import { fetchMemory, savePreference } from "../services/api";
import { clearContext, getContext } from "../services/features";

export default function MemoryPage() {
  const [context, setContext] = useState<any>(null);
  const [prefs, setPrefs] = useState<Record<string, string>>({});
  const [key, setKey] = useState("");
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const [c, m] = await Promise.all([getContext(), fetchMemory()]);
      setContext(c);
      setPrefs(m.preferences || {});
    } catch (e: any) {
      setError(e.message || String(e));
    }
  };
  useEffect(() => { void load(); }, []);

  const visiblePrefs = Object.entries(prefs).filter(([k]) => !k.startsWith("learning_"));

  return (
    <div className="space-y-4">
      <PageHeader title="Memory" subtitle="What AION remembers so you can say “move them”, “open it” or “do that again”. Context memory stores only goals and the paths of files involved - never file contents." />
      <ErrorNote error={error} />
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Current context" actions={<Button small kind="danger" onClick={async () => { await clearContext(); await load(); }}>Forget context</Button>}>
          {!context ? <Empty>Loading…</Empty> : (
            <div className="space-y-2 text-xs text-slate-300">
              <p><span className="text-slate-400">“them / those files” →</span> {context.last_files.length ? `${context.last_files.length} file(s): ${context.last_files.slice(0, 4).map((f: string) => shortPath(f)).join(", ")}` : "nothing yet"}</p>
              <p><span className="text-slate-400">“that folder / there” →</span> {context.last_folder ? shortPath(context.last_folder) : "nothing yet"}</p>
              <p><span className="text-slate-400">“summarize it” →</span> {context.last_document ? shortPath(context.last_document) : "no document yet"}</p>
              <p className="pt-2 text-slate-400">Environment: {context.environment?.os}</p>
            </div>
          )}
        </Card>
        <Card title="Preferences">
          {visiblePrefs.length === 0 ? <Empty>No preferences saved.</Empty> : (
            <ul className="mb-3 space-y-1 text-xs">{visiblePrefs.map(([k, v]) => <li key={k}><span className="text-slate-400">{k}:</span> <span className="text-slate-100">{v}</span></li>)}</ul>
          )}
          <div className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
            <Field label="Key"><input value={key} onChange={(e) => setKey(e.target.value)} className={inputClass} /></Field>
            <Field label="Value"><input value={value} onChange={(e) => setValue(e.target.value)} className={inputClass} /></Field>
            <Button onClick={async () => { if (key) { await savePreference(key, value); setKey(""); setValue(""); await load(); } }}>Save</Button>
          </div>
        </Card>
      </div>
      <Card title="Conversation memory">
        {!context?.turns?.length ? <Empty>No conversation yet.</Empty> : (
          <ul className="space-y-2 text-xs">
            {context.turns.map((t: any, i: number) => (
              <li key={i} className="rounded-lg border border-line bg-panel2 p-2">
                <p className="text-slate-100">{t.goal}</p>
                <p className="text-slate-400">{t.summary}{t.folders?.[0] ? ` · ${shortPath(t.folders[0])}` : ""}</p>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
