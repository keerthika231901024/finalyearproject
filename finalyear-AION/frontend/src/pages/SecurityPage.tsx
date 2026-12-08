import { useEffect, useState } from "react";
import { Button, Card, Empty, ErrorNote, PageHeader, RiskBadge, fmtTime } from "../components/ui";
import { fetchSecurityAudit, getPermissions, revokePermissionById } from "../services/api";
import { securityActions } from "../services/features";

export default function SecurityPage() {
  const [permissions, setPermissions] = useState<any[]>([]);
  const [audit, setAudit] = useState<any[]>([]);
  const [actions, setActions] = useState<any[]>([]);
  const [filter, setFilter] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const [p, a, c] = await Promise.all([getPermissions(), fetchSecurityAudit(300), securityActions()]);
      setPermissions(Array.isArray(p) ? p : p.value || []);
      setAudit(Array.isArray(a) ? a : a.events || []);
      setActions(c);
    } catch (e: any) {
      setError(e.message || String(e));
    }
  };
  useEffect(() => { void load(); }, []);

  const shown = filter ? audit.filter((e) => e.decision === filter) : audit;
  const active = permissions.filter((p) => p.granted && p.active !== false);

  return (
    <div className="space-y-4">
      <PageHeader title="Security & Permissions"
        subtitle="AION only acts inside folders you granted. System and application folders are always blocked, deletions need confirmation and go to the Recycle Bin, and every decision is recorded in the audit log." />
      <ErrorNote error={error} />
      <Card title={`Granted permissions (${active.length})`}>
        {active.length === 0 ? <Empty>No permissions granted. AION will ask when it needs access.</Empty> : (
          <table className="w-full text-left text-xs text-slate-300">
            <thead className="text-slate-400"><tr><th>Capability</th><th>Folder</th><th>Expires</th><th /></tr></thead>
            <tbody>
              {active.map((p) => (
                <tr key={p.id} className="border-t border-line/60">
                  <td className="py-1 text-slate-100">{p.capability}</td>
                  <td className="break-all pr-2">{p.resource_path || p.scope}</td>
                  <td>{p.expires_at ? fmtTime(p.expires_at) : "never"}</td>
                  <td><Button small kind="danger" onClick={async () => { await revokePermissionById(p.id); await load(); }}>Revoke</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Card title="Audit log" actions={
        <select value={filter} onChange={(e) => setFilter(e.target.value)} className="rounded border border-line bg-panel2 px-2 py-1 text-xs text-slate-200">
          <option value="">All decisions</option>
          {["ALLOWED", "BLOCKED", "PERMISSION_REQUIRED", "CONFIRMATION_REQUIRED", "GRANTED", "REVOKED"].map((d) => <option key={d}>{d}</option>)}
        </select>
      }>
        {shown.length === 0 ? <Empty>No audit events.</Empty> : (
          <div className="max-h-96 overflow-auto">
            <table className="w-full text-left text-[11px] text-slate-300">
              <thead className="sticky top-0 bg-panel text-slate-400"><tr><th>When</th><th>Action</th><th>Decision</th><th>Risk</th><th>Reason</th></tr></thead>
              <tbody>
                {shown.map((e) => (
                  <tr key={e.id} className="border-t border-line/60 align-top">
                    <td className="whitespace-nowrap py-1 pr-2 text-slate-400">{fmtTime(e.created_at)}</td>
                    <td className="pr-2 text-slate-100">{e.action || e.event_type}</td>
                    <td className={`pr-2 ${e.decision === "BLOCKED" ? "text-bad" : e.decision === "ALLOWED" ? "text-good" : "text-warn"}`}>{e.decision}</td>
                    <td className="pr-2"><RiskBadge level={e.risk_level} /></td>
                    <td className="break-all">{e.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title={`Allowlisted actions (${actions.length})`}>
        <p className="mb-2 text-[11px] text-slate-400">Only these actions exist. AION never runs shell commands or code it generates.</p>
        <div className="grid gap-1 text-[11px] sm:grid-cols-2 xl:grid-cols-3">
          {actions.map((a) => (
            <div key={a.action} className="flex items-center gap-2 rounded border border-line/60 px-2 py-1">
              <span className="text-slate-100">{a.action}</span><span className="text-slate-500">{a.agent}</span>
              <span className="ml-auto"><RiskBadge level={a.risk_level} /></span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
