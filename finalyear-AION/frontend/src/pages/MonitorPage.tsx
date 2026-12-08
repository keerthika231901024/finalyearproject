import { useEffect, useRef, useState } from "react";
import { HBarList, Meter, RunsPerDayChart } from "../components/Charts";
import { Card, Empty, ErrorNote, PageHeader, Stat, StatusText } from "../components/ui";
import { listAgents, monitorOverview, monitorSocketUrl } from "../services/features";

export default function MonitorPage() {
  const [data, setData] = useState<any>(null);
  const [agents, setAgents] = useState<any[]>([]);
  const [events, setEvents] = useState<any[]>([]);
  const [live, setLive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const socket = useRef<WebSocket | null>(null);

  const load = async () => {
    try {
      const d = await monitorOverview();
      setData(d);
      setEvents((prev) => (prev.length ? prev : d.recent_events));
    } catch (e: any) {
      setError(e.message || String(e));
    }
  };

  useEffect(() => {
    void load();
    listAgents().then(setAgents).catch(() => undefined);
    const timer = window.setInterval(load, 5000);
    let closed = false;
    monitorSocketUrl().then((url) => {
      if (closed) return;
      const ws = new WebSocket(url);
      socket.current = ws;
      ws.onopen = () => setLive(true);
      ws.onclose = () => setLive(false);
      ws.onmessage = (m) => {
        const event = JSON.parse(m.data);
        setEvents((prev) => [event, ...prev].slice(0, 80));
      };
    }).catch(() => undefined);
    return () => {
      closed = true;
      window.clearInterval(timer);
      socket.current?.close();
    };
  }, []);

  const totals = (data?.agents || []).reduce((acc: any, a: any) => ({
    total: acc.total + a.total, ok: acc.ok + a.completed + a.recovered, failed: acc.failed + a.failed,
  }), { total: 0, ok: 0, failed: 0 });
  const sec = data?.security_24h || {};

  return (
    <div className="space-y-4">
      <PageHeader title="Live Monitor" subtitle="Real-time view of what AION's agents are doing, how reliable they are, and what the security gate decided." />
      <ErrorNote error={error} />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Tasks executed" value={totals.total} hint={`${totals.failed} failed`} />
        <Stat label="Task success rate" value={totals.total ? `${Math.round((totals.ok / Math.max(1, totals.ok + totals.failed)) * 100)}%` : "-"} />
        <Stat label="Security decisions (24 h)" value={Object.values(sec).reduce((a: number, b: any) => a + Number(b), 0)} hint={`${sec.BLOCKED || 0} blocked`} />
        <Stat label="Event stream" value={live ? "● live" : "○ polling"} hint={`${data?.active?.length || 0} workflow(s) running`} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
        <Card title="Workflow runs per day (14 days)"><RunsPerDayChart rows={data?.runs_per_day || []} /></Card>
        <Card title="This PC right now">
          {data ? (
            <div className="space-y-3">
              <Meter label="CPU" value={data.system.cpu} />
              <Meter label="Memory" value={data.system.memory} />
              <div>
                <p className="mb-1 text-[11px] uppercase tracking-wider text-slate-400">Running workflows</p>
                {data.active.length === 0 ? <p className="text-xs text-slate-400">Idle</p> : data.active.map((a: any) => (
                  <p key={a.workflow_id} className="text-xs text-slate-200">{a.goal} {a.total ? `(${a.done}/${a.total})` : `· ${a.status}`}</p>
                ))}
              </div>
            </div>
          ) : <Empty>Loading…</Empty>}
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Success rate by agent">
          {(data?.agents || []).length === 0 ? <Empty>No tasks executed yet.</Empty> : (
            <HBarList rows={data.agents.map((a: any) => ({
              label: `${a.agent} · ${a.total} task(s) · avg ${a.avg_seconds}s`, value: a.success_rate,
              detail: `${a.completed} completed, ${a.recovered} recovered, ${a.failed} failed, ${a.cancelled} cancelled`,
            }))} />
          )}
        </Card>
        <Card title="Live events">
          <ul className="max-h-72 space-y-1 overflow-auto text-[11px]">
            {events.length === 0 ? <li className="text-slate-400">No events yet - run something from the Assistant.</li> : events.map((e, i) => (
              <li key={i} className="flex gap-2 border-b border-line/40 pb-1">
                <span className="whitespace-nowrap text-slate-500">{e.at?.slice(11) || ""}</span>
                <StatusText status={e.status || e.stage_status} />
                <span className="text-slate-300">{e.action ? `${e.action}: ` : e.stage ? `${e.stage}: ` : ""}{e.message}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <Card title={`Agents (${agents.length})`}>
        <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
          {agents.map((a) => (
            <div key={a.name} className="rounded-lg border border-line bg-panel2 p-2 text-[11px]">
              <p className="font-semibold text-slate-100">{a.name}</p>
              {a.description && <p className="mt-0.5 line-clamp-3 text-slate-400">{a.description}</p>}
              <p className="mt-1 text-slate-500">{(a.registered_actions || []).map((x: any) => x.action).join(", ") || "internal coordination"}</p>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
