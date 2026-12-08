import { useState } from "react";

/* Palette validated with the dataviz validator against the white panel surface (#ffffff, light):
   completed = blue #338ced, failed = critical #dc3c3d (CVD ΔE 26.8, all checks pass).
   Inks: secondary #57534e, grid #efe3d3, baseline #a8a29e. */
export const SERIES = { completed: "#338ced", failed: "#dc3c3d" };
const INK2 = "#57534e";
const GRID = "#efe3d3";
const BASE = "#a8a29e";

type DayRow = { date: string; completed: number; failed: number };

/** Stacked daily bars (completed + failed) with legend, hover tooltip and a table view. */
export function RunsPerDayChart({ rows }: { rows: DayRow[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const width = 560;
  const height = 170;
  const pad = { l: 28, r: 8, t: 10, b: 22 };
  const max = Math.max(1, ...rows.map((r) => r.completed + r.failed));
  const step = (width - pad.l - pad.r) / Math.max(rows.length, 1);
  const barW = Math.max(4, Math.min(22, step - 6));
  const y = (v: number) => pad.t + (height - pad.t - pad.b) * (1 - v / max);
  const ticks = [0, Math.ceil(max / 2), max];
  const total = rows.reduce((a, r) => a + r.completed + r.failed, 0);

  return (
    <div>
      <div className="mb-2 flex items-center justify-between text-[11px]" style={{ color: INK2 }}>
        <div className="flex gap-3">
          <span className="flex items-center gap-1"><i className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: SERIES.completed }} />Completed</span>
          <span className="flex items-center gap-1"><i className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: SERIES.failed }} />Failed</span>
        </div>
        <button className="underline decoration-dotted" onClick={() => setTable((t) => !t)}>{table ? "Chart" : "Table"}</button>
      </div>
      {table ? (
        <table className="w-full text-left text-[11px] text-slate-300">
          <thead><tr className="text-slate-400"><th>Date</th><th>Completed</th><th>Failed</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.date}><td>{r.date}</td><td>{r.completed}</td><td>{r.failed}</td></tr>)}</tbody>
        </table>
      ) : total === 0 ? (
        <p className="py-10 text-center text-xs text-slate-400">No workflow runs in the last 14 days.</p>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label="Workflow runs per day">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.l} x2={width - pad.r} y1={y(t)} y2={y(t)} stroke={t === 0 ? BASE : GRID} strokeWidth={1} />
                <text x={pad.l - 6} y={y(t) + 3} textAnchor="end" fontSize="9" fill={INK2}>{t}</text>
              </g>
            ))}
            {rows.map((r, i) => {
              const x = pad.l + i * step + (step - barW) / 2;
              const cTop = y(r.completed);
              const fTop = y(r.completed + r.failed);
              const gap = r.completed && r.failed ? 2 : 0;
              return (
                <g key={r.date} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                  <rect x={pad.l + i * step} y={pad.t} width={step} height={height - pad.t - pad.b} fill="transparent" />
                  {r.completed > 0 && <path d={bar(x, cTop, barW, y(0) - cTop, !r.failed)} fill={SERIES.completed} />}
                  {r.failed > 0 && <path d={bar(x, fTop, barW, cTop - fTop - gap, true)} fill={SERIES.failed} />}
                  {(i % 2 === 0 || rows.length < 8) && (
                    <text x={x + barW / 2} y={height - 6} textAnchor="middle" fontSize="9" fill={INK2}>{r.date.slice(5)}</text>
                  )}
                </g>
              );
            })}
          </svg>
          {hover !== null && rows[hover] && (
            <div className="pointer-events-none absolute top-0 rounded-md border border-line bg-[#ffffff] px-2 py-1 text-[11px] text-slate-200 shadow"
              style={{ left: `${Math.min(80, (hover / rows.length) * 100)}%` }}>
              <p className="font-semibold">{rows[hover].date}</p>
              <p>Completed: {rows[hover].completed}</p>
              <p>Failed: {rows[hover].failed}</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** Bar with 4px rounded top end, square at the baseline. */
function bar(x: number, top: number, w: number, h: number, roundTop: boolean) {
  if (h <= 0) return "";
  const r = roundTop ? Math.min(4, w / 2, h) : 0;
  return `M${x},${top + h} L${x},${top + r} Q${x},${top} ${x + r},${top} L${x + w - r},${top} Q${x + w},${top} ${x + w},${top + r} L${x + w},${top + h} Z`;
}

/** Single-series horizontal bars (e.g. success rate per agent); value labels in text ink. */
export function HBarList({ rows, format = (v: number) => `${Math.round(v * 100)}%`, max = 1 }: {
  rows: Array<{ label: string; value: number | null; detail?: string }>; format?: (v: number) => string; max?: number;
}) {
  return (
    <ul className="space-y-2">
      {rows.map((r) => (
        <li key={r.label} className="text-[11px]" title={r.detail}>
          <div className="mb-1 flex justify-between text-slate-300">
            <span>{r.label}</span>
            <span className="text-slate-100">{r.value == null ? "-" : format(r.value)}</span>
          </div>
          <div className="h-2 rounded bg-[#efe3d3]">
            <div className="h-2 rounded" style={{ width: `${Math.max(0, Math.min(1, (r.value ?? 0) / max)) * 100}%`, background: SERIES.completed }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** A labelled meter (0-100 %); the state is spelled out in text, not colour alone. */
export function Meter({ label, value, warnAt = 85 }: { label: string; value: number; warnAt?: number }) {
  const high = value >= warnAt;
  return (
    <div className="text-[11px]">
      <div className="mb-1 flex justify-between text-slate-300">
        <span>{label}</span>
        <span className="text-slate-100">{value.toFixed(0)}%{high ? " ▲ high" : ""}</span>
      </div>
      <div className="h-2 rounded bg-[#efe3d3]">
        <div className="h-2 rounded" style={{ width: `${Math.min(100, value)}%`, background: high ? SERIES.failed : SERIES.completed }} />
      </div>
    </div>
  );
}
