import type { ReactNode } from "react";

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-slate-100">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-slate-400">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

export function Card({ title, children, className = "", actions }: {
  title?: string; children: ReactNode; className?: string; actions?: ReactNode;
}) {
  return (
    <section className={`rounded-card border border-line bg-panel/90 p-4 ${className}`}>
      {(title || actions) && (
        <div className="mb-3 flex items-center justify-between gap-2">
          {title && <h2 className="text-sm font-semibold text-slate-100">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

type ButtonProps = {
  children: ReactNode; onClick?: () => void; disabled?: boolean;
  kind?: "primary" | "ghost" | "danger" | "good"; small?: boolean; title?: string; type?: "button" | "submit";
};

export function Button({ children, onClick, disabled, kind = "ghost", small, title, type = "button" }: ButtonProps) {
  const styles = {
    primary: "bg-neon text-slate-900 font-semibold hover:brightness-110",
    ghost: "border border-line text-slate-200 hover:border-neon/60",
    danger: "border border-danger/60 text-danger hover:bg-danger/10",
    good: "border border-good/70 text-good hover:bg-good/10",
  }[kind];
  return (
    <button type={type} title={title} onClick={onClick} disabled={disabled}
      className={`rounded-lg ${small ? "px-2 py-1 text-[11px]" : "px-3 py-2 text-xs"} transition disabled:cursor-not-allowed disabled:opacity-50 ${styles}`}>
      {children}
    </button>
  );
}

const RISK: Record<string, string> = {
  LOW: "border-slate-500/50 text-slate-300",
  MEDIUM: "border-warn/60 text-warn",
  HIGH: "border-danger/70 text-danger",
  BLOCKED: "border-danger bg-danger/15 text-danger",
};

export function RiskBadge({ level }: { level?: string | null }) {
  if (!level) return null;
  return <span className={`rounded-full border px-2 py-[1px] text-[10px] font-semibold tracking-wide ${RISK[level] || RISK.LOW}`}>{level}</span>;
}

const STATUS: Record<string, string> = {
  COMPLETED: "text-good", RECOVERED: "text-good", UNDONE: "text-neon", FAILED: "text-bad",
  CANCELLED: "text-slate-400", SKIPPED: "text-warn", PARTIAL: "text-warn", RUNNING: "text-neon",
};
const STATUS_ICON: Record<string, string> = {
  COMPLETED: "✓", RECOVERED: "↻", FAILED: "✕", CANCELLED: "–", SKIPPED: "!", PARTIAL: "!", UNDONE: "↶", RUNNING: "…",
};

export function StatusText({ status }: { status?: string | null }) {
  if (!status) return null;
  return <span className={`text-[11px] font-semibold ${STATUS[status] || "text-slate-300"}`}>{STATUS_ICON[status] || "•"} {status}</span>;
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="rounded-xl border border-line bg-panel2 p-3">
      <p className="text-[11px] uppercase tracking-wider text-slate-400">{label}</p>
      <p className="mt-1 text-2xl font-semibold text-slate-100">{value}</p>
      {hint && <p className="mt-1 text-[11px] text-slate-400">{hint}</p>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-xl border border-dashed border-line p-4 text-center text-xs text-slate-400">{children}</p>;
}

export function ErrorNote({ error }: { error?: string | null }) {
  if (!error) return null;
  return <p className="rounded-lg border border-bad/40 bg-bad/10 p-2 text-xs text-bad">{error}</p>;
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-xs text-slate-300">
      <span className="mb-1 block text-[11px] uppercase tracking-wider text-slate-400">{label}</span>
      {children}
    </label>
  );
}

export const inputClass =
  "w-full rounded-lg border border-line bg-panel2 px-3 py-2 text-sm text-slate-100 outline-none focus:border-neon";

export function fmtBytes(n?: number | null) {
  if (n == null) return "-";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let v = n;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v.toFixed(i ? 1 : 0)} ${units[i]}`;
}

export function fmtTime(iso?: string | null) {
  if (!iso) return "-";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  return d.toLocaleString();
}

export function shortPath(p?: string | null) {
  if (!p) return "";
  const parts = p.split(/[\\/]/);
  return parts.length > 3 ? `…\\${parts.slice(-3).join("\\")}` : p;
}
