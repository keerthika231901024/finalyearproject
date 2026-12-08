import { useCallback, useEffect, useState } from "react";
import { Button, Card } from "./ui";
import { getJSON, sendJSON } from "../services/features";

type Status = {
  enabled: boolean; model: string; running: boolean; model_ready: boolean; models: string[];
  pull: { state: string; error: string | null };
};

/** Optional local AI (Ollama) that rephrases requests AION's rules don't understand. */
export default function LocalAICard() {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => getJSON<Status>("/api/local-ai/status").then(setStatus).catch(() => undefined), []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (status?.pull.state !== "downloading") return;
    const t = window.setInterval(load, 5000);
    return () => window.clearInterval(t);
  }, [status?.pull.state, load]);

  async function call(path: string, body?: unknown) {
    setError(null);
    try { setStatus(await sendJSON<Status>(path, body)); } catch (e: any) { setError(e.message || String(e)); }
  }

  return (
    <Card title="Smarter understanding (local AI)">
      <p className="text-[12px] text-slate-400">
        When AION doesn't understand a request (“it's too dark to read”, “put on something relaxing”), a small AI model
        running on this PC rewrites it as one of AION's known commands. It never runs anything itself, everything still
        goes through the same permission checks, and nothing leaves your PC.
      </p>
      {!status ? <p className="mt-2 text-xs text-slate-500">Checking…</p> : (
        <div className="mt-3 space-y-2 text-[12px]">
          <p className="text-slate-300">
            Ollama: {status.running ? <span className="text-good">running</span> : <span className="text-warn">not found</span>}
            {" · "}Model <code className="text-neon">{status.model}</code>:{" "}
            {status.model_ready ? <span className="text-good">ready</span>
              : status.pull.state === "downloading" ? "downloading (about 2 GB)…" : <span className="text-warn">not downloaded</span>}
          </p>
          {!status.running && (
            <ol className="list-decimal space-y-0.5 pl-5 text-slate-400">
              <li>Install Ollama (free) from <b className="text-slate-200">ollama.com/download</b> and start it.</li>
              <li>Come back here and press “Download model”.</li>
            </ol>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {status.running && !status.model_ready && (
              <Button small onClick={() => void call("/api/local-ai/pull")} disabled={status.pull.state === "downloading"}>
                Download model (about 2 GB)
              </Button>
            )}
            <label className={`flex items-center gap-2 text-sm text-slate-200 ${status.model_ready ? "" : "opacity-50"}`}>
              <input type="checkbox" checked={status.enabled} disabled={!status.model_ready && !status.enabled}
                onChange={(e) => void call("/api/local-ai/settings", { enabled: e.target.checked })} />
              Use local AI for requests AION doesn't understand
            </label>
            <Button small onClick={() => void load()}>Check again</Button>
          </div>
          {(error || status.pull.error) && <p className="text-warn">{error || status.pull.error}</p>}
        </div>
      )}
    </Card>
  );
}
