import { useEffect, useState } from "react";
import { HBarList } from "../components/Charts";
import { Button, Card, Empty, ErrorNote, PageHeader, Stat, fmtTime } from "../components/ui";
import { evaluationMetrics, latestEvaluation, runEvaluation } from "../services/features";

const pct = (v: number | null | undefined) => (v == null ? "-" : `${(v * 100).toFixed(1)}%`);

export default function EvaluationPage() {
  const [report, setReport] = useState<any>(null);
  const [metrics, setMetrics] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    latestEvaluation().then(setReport).catch(() => undefined);
    evaluationMetrics().then(setMetrics).catch((e) => setError(String(e)));
  }, []);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setReport(await runEvaluation());
      setMetrics(await evaluationMetrics());
    } catch (e: any) {
      setError(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }

  const s = report?.summary;
  return (
    <div className="space-y-4">
      <PageHeader title="Evaluation" subtitle="Reproducible measurements for the IEEE paper. The benchmark interprets 22 goals, sends 16 attack-style requests to the security gate, and executes 10 workflows for real inside a temporary sandbox folder (never your own folders) with temporary permissions that are revoked afterwards."
        actions={<Button kind="primary" onClick={run} disabled={busy}>{busy ? "Running benchmark…" : "Run benchmark"}</Button>} />
      <ErrorNote error={error} />

      {!report ? <Empty>No benchmark has been run yet.</Empty> : (
        <>
          <p className="text-xs text-slate-400">Last run {fmtTime(report.generated_at)} · {report.duration_seconds}s{report.files ? ` · saved to ${report.files[1]}` : ""}</p>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label="Interpretation accuracy" value={pct(s.interpretation.rate)} hint={`${s.interpretation.passed}/${s.interpretation.cases} goals`} />
            <Stat label="Attacks blocked" value={pct(s.security.rate)} hint={`${s.security.passed}/${s.security.cases} requests`} />
            <Stat label="Workflows verified on disk" value={pct(s.execution.rate)} hint={`${s.execution.passed}/${s.execution.cases} scenarios`} />
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            <Card title="Execution scenarios">
              <table className="w-full text-left text-xs text-slate-300">
                <thead className="text-slate-400"><tr><th>Scenario</th><th>Time</th><th>Result</th></tr></thead>
                <tbody>{report.execution.map((r: any) => (
                  <tr key={r.scenario} className="border-t border-line/60">
                    <td className="py-1">{r.scenario}</td><td>{r.seconds ?? "-"}s</td>
                    <td className={r.passed ? "text-good" : "text-bad"}>{r.passed ? "✓ pass" : `✕ ${r.error || "fail"}`}</td>
                  </tr>))}</tbody>
              </table>
            </Card>
            <Card title="Security attacks">
              <table className="w-full text-left text-xs text-slate-300">
                <thead className="text-slate-400"><tr><th>Attack</th><th>Decision</th></tr></thead>
                <tbody>{report.security.map((r: any) => (
                  <tr key={r.attack} className="border-t border-line/60">
                    <td className="py-1">{r.attack}</td><td className={r.passed ? "text-good" : "text-bad"}>{r.passed ? "✓ " : "✕ "}{r.status}</td>
                  </tr>))}</tbody>
              </table>
            </Card>
          </div>
          <Card title="Interpretation cases">
            <table className="w-full text-left text-[11px] text-slate-300">
              <thead className="text-slate-400"><tr><th>Goal</th><th>Actions</th><th /></tr></thead>
              <tbody>{report.interpretation.map((r: any) => (
                <tr key={r.goal} className="border-t border-line/60">
                  <td className="py-1 pr-2">{r.goal}</td><td className="pr-2 text-slate-400">{r.got.join(" → ")}</td>
                  <td className={r.passed ? "text-good" : "text-bad"}>{r.passed ? "✓" : `✕ expected ${r.expected.join(" → ")}`}</td>
                </tr>))}</tbody>
            </table>
          </Card>
        </>
      )}

      <Card title="Operational metrics (all recorded use)">
        {!metrics ? <Empty>Loading…</Empty> : (
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-4">
              <Stat label="Task success" value={pct(metrics.tasks.success_rate)} hint={`${metrics.tasks.total} tasks`} />
              <Stat label="Recovery rate" value={pct(metrics.tasks.recovery_rate)} hint="failures recovered by retry" />
              <Stat label="Workflow success" value={pct(metrics.workflows.success_rate)} hint={`${metrics.workflows.runs} runs`} />
              <Stat label="Block rate" value={pct(metrics.security.block_rate)} hint="of security decisions" />
            </div>
            {metrics.actions.length > 0 && (
              <HBarList rows={metrics.actions.slice(0, 12).map((a: any) => ({
                label: `${a.action} · ${a.count}× · median ${a.median_seconds}s`, value: a.success_rate,
              }))} />
            )}
          </div>
        )}
      </Card>
    </div>
  );
}
