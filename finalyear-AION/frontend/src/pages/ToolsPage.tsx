import { type ReactNode, useState } from "react";
import ResultView from "../components/ResultView";
import { Button, Card, ErrorNote, Field, PageHeader, inputClass } from "../components/ui";
import { useSecureAction } from "../hooks/useSecureAction";
import { runTool, undoWorkflow } from "../services/features";

const LOCATIONS = ["Downloads", "Documents", "Desktop", "Pictures", "Videos", "Music"];

function useHome() {
  // The backend resolves friendly names such as "Downloads" to the user's folder.
  return (name: string) => name;
}

function ToolCard({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <Card title={title}>
      <p className="mb-3 text-xs text-slate-400">{description}</p>
      {children}
    </Card>
  );
}

export default function ToolsPage() {
  const secure = useSecureAction();
  const folder = useHome();
  const [results, setResults] = useState<Record<string, any>>({});
  const [errors, setErrors] = useState<Record<string, string | null>>({});
  const [busy, setBusy] = useState<string | null>(null);

  const [orgDir, setOrgDir] = useState("Downloads");
  const [orgMode, setOrgMode] = useState("type");
  const [dupDir, setDupDir] = useState("Downloads");
  const [docPath, setDocPath] = useState("");
  const [question, setQuestion] = useState("");
  const [docB, setDocB] = useState("");
  const [sizeDir, setSizeDir] = useState("Downloads");
  const [search, setSearch] = useState({ directory: "Downloads", ext: "pdf", days: "", min: "", name: "" });

  async function call(key: string, action: string, parameters: Record<string, unknown>, describe?: string) {
    setBusy(key);
    setErrors((e) => ({ ...e, [key]: null }));
    try {
      const out = await secure.run(action, (confirm) => runTool(action, parameters, confirm), describe);
      if (out) setResults((r) => ({ ...r, [key]: out }));
    } catch (e: any) {
      setErrors((x) => ({ ...x, [key]: e.message || String(e) }));
    } finally {
      setBusy(null);
    }
  }

  async function undo(key: string) {
    const wf = results[key]?.undo_workflow_id;
    if (!wf) return;
    try {
      const out = await secure.run("undo", () => undoWorkflow(wf));
      if (out) setResults((r) => ({ ...r, [key]: { ...r[key], undone: out.message, undo_workflow_id: null } }));
    } catch (e: any) {
      setErrors((x) => ({ ...x, [key]: e.message || String(e) }));
    }
  }

  const output = (key: string) => (
    <div className="mt-3 space-y-2">
      <ErrorNote error={errors[key]} />
      {results[key] && <ResultView output={results[key]} />}
      {results[key]?.undo_workflow_id && <Button small onClick={() => undo(key)}>↶ Undo</Button>}
      {results[key]?.undone && <p className="text-[11px] text-neon">↶ {results[key].undone}</p>}
    </div>
  );

  const locationSelect = (value: string, set: (v: string) => void) => (
    <select value={value} onChange={(e) => set(e.target.value)} className={inputClass}>
      {LOCATIONS.map((l) => <option key={l}>{l}</option>)}
    </select>
  );

  return (
    <div>
      {secure.dialogs}
      <PageHeader title="Smart Tools" subtitle="Use AION's specialised agents directly. Every tool passes the same security checks as the assistant, asks for permission when needed, and changes can be undone." />
      <div className="grid gap-4 xl:grid-cols-2">
        <ToolCard title="Folder Organizer" description="Sorts the files of a folder into Documents, Images, Videos, Audio, Archives, Installers, Code and Other - or into month folders. Preview first; partial downloads and very recent files are skipped; nothing is overwritten.">
          <div className="grid grid-cols-2 gap-2">
            <Field label="Folder">{locationSelect(orgDir, setOrgDir)}</Field>
            <Field label="Sort by">
              <select value={orgMode} onChange={(e) => setOrgMode(e.target.value)} className={inputClass}>
                <option value="type">File type</option><option value="date">Month</option>
              </select>
            </Field>
          </div>
          <div className="mt-3 flex gap-2">
            <Button disabled={!!busy} onClick={() => call("org", "preview_organization", { directory: folder(orgDir), mode: orgMode })}>Preview</Button>
            <Button kind="primary" disabled={!!busy} onClick={() => call("org", "organize_directory", { directory: folder(orgDir), mode: orgMode })}>Organize</Button>
          </div>
          {output("org")}
        </ToolCard>

        <ToolCard title="Duplicate Finder" description="Finds byte-identical files (compares content, not names). Removing keeps the oldest copy, re-checks every file first, never removes the last copy, and sends extras to the Recycle Bin.">
          <Field label="Folder">{locationSelect(dupDir, setDupDir)}</Field>
          <div className="mt-3 flex gap-2">
            <Button disabled={!!busy} onClick={() => call("dup", "find_duplicates", { directory: folder(dupDir) })}>Find duplicates</Button>
            <Button kind="danger" disabled={!!busy || !results.dup?.files?.length || results.dup?.action !== "find_duplicates"}
              onClick={() => call("dup", "remove_duplicates", { files: results.dup.files, keep: results.dup.keep, directory: folder(dupDir) },
                `${results.dup.files.length} duplicate file(s) in ${dupDir}`)}>
              Remove extra copies
            </Button>
          </div>
          {output("dup")}
        </ToolCard>

        <ToolCard title="Document Intelligence" description="Summarise a PDF, Word or text file, ask it a question, or compare two documents. Answers are quoted from the document with page numbers - nothing is invented, and it works offline.">
          <Field label="Document path (e.g. Downloads\report.pdf or a full path)">
            <input value={docPath} onChange={(e) => setDocPath(e.target.value)} className={inputClass} placeholder="Downloads\report.pdf" />
          </Field>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <Field label="Question (optional)"><input value={question} onChange={(e) => setQuestion(e.target.value)} className={inputClass} placeholder="What does it say about the budget?" /></Field>
            <Field label="Second document (to compare)"><input value={docB} onChange={(e) => setDocB(e.target.value)} className={inputClass} placeholder="Documents\notes.docx" /></Field>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button disabled={!!busy || !docPath} onClick={() => call("doc", "summarize_document", { path: docPath })}>Summarise</Button>
            <Button disabled={!!busy || !docPath || !question} onClick={() => call("doc", "ask_document", { path: docPath, question })}>Ask</Button>
            <Button disabled={!!busy || !docPath || !docB} onClick={() => call("doc", "compare_documents", { path_a: docPath, path_b: docB })}>Compare</Button>
          </div>
          {output("doc")}
        </ToolCard>

        <ToolCard title="Smart Search" description="Find files by type, name, age and size together. Results can be moved from the Assistant (&quot;move them to Desktop&quot;).">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            <Field label="Folder">{locationSelect(search.directory, (v) => setSearch({ ...search, directory: v }))}</Field>
            <Field label="Extensions"><input value={search.ext} onChange={(e) => setSearch({ ...search, ext: e.target.value })} className={inputClass} placeholder="pdf, docx" /></Field>
            <Field label="Name contains"><input value={search.name} onChange={(e) => setSearch({ ...search, name: e.target.value })} className={inputClass} /></Field>
            <Field label="Changed in last N days"><input value={search.days} onChange={(e) => setSearch({ ...search, days: e.target.value })} className={inputClass} inputMode="numeric" /></Field>
            <Field label="Larger than (MB)"><input value={search.min} onChange={(e) => setSearch({ ...search, min: e.target.value })} className={inputClass} inputMode="decimal" /></Field>
          </div>
          <div className="mt-3">
            <Button disabled={!!busy} onClick={() => call("search", "smart_search", {
              directory: folder(search.directory),
              extensions: search.ext ? search.ext.split(/[,\s]+/).filter(Boolean) : null,
              name_contains: search.name || null,
              modified_within_days: search.days ? Number(search.days) : null,
              min_size_mb: search.min ? Number(search.min) : null,
            })}>Search</Button>
          </div>
          {output("search")}
        </ToolCard>

        <ToolCard title="PC Health" description="Read-only check of CPU, memory, disks, battery and the heaviest programs, with plain-language advice. Nothing is closed or changed.">
          <Button kind="primary" disabled={!!busy} onClick={() => call("health", "system_health", {})}>Check my PC</Button>
          {output("health")}
        </ToolCard>

        <ToolCard title="Storage Analyzer" description="Shows which sub-folders and files take the most space in a folder.">
          <Field label="Folder">{locationSelect(sizeDir, setSizeDir)}</Field>
          <div className="mt-3"><Button disabled={!!busy} onClick={() => call("size", "folder_size_report", { directory: folder(sizeDir) })}>Analyse</Button></div>
          {output("size")}
        </ToolCard>
      </div>
    </div>
  );
}
