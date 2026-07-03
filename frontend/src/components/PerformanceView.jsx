import { useState } from "react";
import { fmtDateTime, fmtDate, fmtPct, fmtUsd, fmtPrice } from "../lib/format";

// ── Status badge ─────────────────────────────────────────────────────────────

const STATUS_STYLES = {
  win:     "bg-green-900 text-green-300 border border-green-700",
  loss:    "bg-red-900 text-red-300 border border-red-700",
  open:    "bg-yellow-900 text-yellow-300 border border-yellow-700",
  no_fill: "bg-gray-800 text-gray-400 border border-gray-700",
  no_data: "bg-gray-900 text-gray-600 border border-gray-800",
};

const STATUS_LABELS = {
  win:     "Win",
  loss:    "Loss",
  open:    "Open",
  no_fill: "No Fill",
  no_data: "No Data",
};

function StatusBadge({ status }) {
  const style = STATUS_STYLES[status] ?? STATUS_STYLES.no_data;
  const label = STATUS_LABELS[status] ?? status;
  return (
    <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-semibold ${style}`}>
      {label}
    </span>
  );
}

// ── Aggregate stats card ──────────────────────────────────────────────────────

function AggregateCard({ aggregate }) {
  const {
    total_picks, filled_picks, fill_rate,
    wins, losses, open_positions,
    win_rate, total_pnl_usd, avg_return_pct,
    best_pick, worst_pick, spy_benchmark,
  } = aggregate;

  const pnlPositive = total_pnl_usd >= 0;
  const beatsSpy = spy_benchmark ? spy_benchmark.strategy_outperformance_usd >= 0 : null;

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-4">
      <h2 className="text-base font-semibold text-white">Aggregate Performance</h2>

      {/* Big stats */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <Tile
          label="Win Rate"
          value={`${(win_rate * 100).toFixed(0)}%`}
          sub={`${wins}W / ${losses}L / ${open_positions} open`}
          positive={win_rate >= 0.5}
        />
        <Tile
          label="Total P&L"
          value={fmtUsd(total_pnl_usd)}
          sub={`${filled_picks} filled trades`}
          positive={pnlPositive}
        />
        <Tile
          label="Fill Rate"
          value={`${(fill_rate * 100).toFixed(0)}%`}
          sub={`${filled_picks} of ${total_picks} picks entered`}
          neutral
        />
        <Tile
          label="Avg Return"
          value={fmtPct(avg_return_pct)}
          sub="across filled trades"
          positive={avg_return_pct >= 0}
        />
      </div>

      {/* SPY benchmark comparison */}
      {spy_benchmark && (
        <div className={`rounded-lg px-4 py-3 border ${
          beatsSpy
            ? "bg-green-950/60 border-green-800"
            : "bg-amber-950/60 border-amber-800"
        }`}>
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div>
              <p className={`text-xs font-medium mb-0.5 ${beatsSpy ? "text-green-500" : "text-amber-500"}`}>
                vs SPY Buy &amp; Hold
              </p>
              <p className="text-sm text-gray-300">
                Strategy <span className={`font-bold ${total_pnl_usd >= 0 ? "text-green-400" : "text-red-400"}`}>{fmtUsd(total_pnl_usd)}</span>
                {" "}· SPY <span className={`font-bold ${spy_benchmark.total_pnl_usd >= 0 ? "text-green-400" : "text-red-400"}`}>{fmtUsd(spy_benchmark.total_pnl_usd)}</span>
                {" "}<span className="text-gray-500">(same capital, {spy_benchmark.scans_compared} scans)</span>
              </p>
            </div>
            <p className={`text-lg font-bold ${beatsSpy ? "text-green-400" : "text-amber-400"}`}>
              {beatsSpy ? "Beating SPY by " : "Trailing SPY by "}
              {fmtUsd(Math.abs(spy_benchmark.strategy_outperformance_usd)).replace(/^[+-]/, "")}
            </p>
          </div>
        </div>
      )}

      {/* Best / worst callouts */}
      {(best_pick || worst_pick) && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
          {best_pick && (
            <div className="bg-green-950 border border-green-800 rounded-lg px-3 py-2">
              <p className="text-xs text-green-500 font-medium mb-0.5">Best Pick</p>
              <p className="text-sm text-white font-bold">
                {best_pick.ticker}{" "}
                <span className="text-green-400 font-semibold">{fmtPct(best_pick.return_pct)}</span>
              </p>
              <p className="text-xs text-green-700">{fmtDate(best_pick.scan_date)}</p>
            </div>
          )}
          {worst_pick && (
            <div className="bg-red-950 border border-red-800 rounded-lg px-3 py-2">
              <p className="text-xs text-red-500 font-medium mb-0.5">Worst Pick</p>
              <p className="text-sm text-white font-bold">
                {worst_pick.ticker}{" "}
                <span className="text-red-400 font-semibold">{fmtPct(worst_pick.return_pct)}</span>
              </p>
              <p className="text-xs text-red-700">{fmtDate(worst_pick.scan_date)}</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function Tile({ label, value, sub, positive, neutral }) {
  const colour = neutral
    ? "text-white"
    : positive
    ? "text-green-400"
    : "text-red-400";
  return (
    <div className="bg-gray-800 rounded-lg px-3 py-3">
      <p className="text-xs text-gray-500 mb-1">{label}</p>
      <p className={`text-xl font-bold ${colour}`}>{value}</p>
      {sub && <p className="text-xs text-gray-600 mt-0.5">{sub}</p>}
    </div>
  );
}

// ── Per-scan pick table ───────────────────────────────────────────────────────

function PickRow({ pick }) {
  const sim = pick.simulation ?? {};
  const ret = sim.realised_return_pct;
  const retColour = ret == null ? "text-gray-600"
    : ret >= 0 ? "text-green-400" : "text-red-400";

  return (
    <tr className="border-t border-gray-800 hover:bg-gray-800/40 transition-colors">
      <td className="py-2 px-3 text-sm font-bold text-white">{pick.ticker}</td>
      <td className="py-2 px-3 text-xs text-gray-400">{fmtDate(sim.entry_date)}</td>
      <td className="py-2 px-3 text-xs text-gray-300">{fmtPrice(sim.entry_price)}</td>
      <td className="py-2 px-3 text-xs text-gray-400">{fmtDate(sim.exit_date)}</td>
      <td className="py-2 px-3 text-xs text-gray-300">{fmtPrice(sim.exit_price)}</td>
      <td className={`py-2 px-3 text-xs font-semibold ${retColour}`}>{fmtPct(ret)}</td>
      <td className={`py-2 px-3 text-xs font-semibold ${retColour}`}>{fmtUsd(sim.realised_pnl_usd)}</td>
      <td className="py-2 px-3"><StatusBadge status={sim.status} /></td>
    </tr>
  );
}

function ScanAccordion({ scan }) {
  const [open, setOpen] = useState(false);
  const picks = scan.picks ?? [];

  const wins = picks.filter(p => p.simulation?.status === "win").length;
  const losses = picks.filter(p => p.simulation?.status === "loss").length;
  const openPos = picks.filter(p => p.simulation?.status === "open").length;
  const noFill = picks.filter(p => p.simulation?.status === "no_fill").length;

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl overflow-hidden">
      {/* Header */}
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between px-5 py-3 hover:bg-gray-800/50 transition-colors"
      >
        <div className="flex items-center gap-3 min-w-0">
          <span className="text-sm font-medium text-white truncate">
            Scan: {fmtDateTime(scan.scanned_at)}
          </span>
          <div className="flex items-center gap-1.5 shrink-0">
            {wins > 0 && <span className="text-xs font-semibold text-green-400">{wins}W</span>}
            {losses > 0 && <span className="text-xs font-semibold text-red-400">{losses}L</span>}
            {openPos > 0 && <span className="text-xs font-semibold text-yellow-400">{openPos} open</span>}
            {noFill > 0 && <span className="text-xs text-gray-600">{noFill} no fill</span>}
            {scan.spy_benchmark && (
              <span className="text-xs text-gray-500">
                · SPY <span className={scan.spy_benchmark.return_pct >= 0 ? "text-green-500" : "text-red-500"}>
                  {fmtPct(scan.spy_benchmark.return_pct)}
                </span>
              </span>
            )}
          </div>
        </div>
        <svg
          className={`w-4 h-4 text-gray-500 shrink-0 transition-transform ${open ? "rotate-180" : ""}`}
          fill="none" viewBox="0 0 24 24" stroke="currentColor"
        >
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
        </svg>
      </button>

      {/* Table */}
      {open && (
        <div className="overflow-x-auto border-t border-gray-800">
          <table className="w-full min-w-[640px]">
            <thead>
              <tr className="text-left text-xs text-gray-600 bg-gray-900/80">
                <th className="py-2 px-3 font-medium">Ticker</th>
                <th className="py-2 px-3 font-medium">Entry Date</th>
                <th className="py-2 px-3 font-medium">Entry Price</th>
                <th className="py-2 px-3 font-medium">Exit Date</th>
                <th className="py-2 px-3 font-medium">Exit Price</th>
                <th className="py-2 px-3 font-medium">Return %</th>
                <th className="py-2 px-3 font-medium">P&amp;L</th>
                <th className="py-2 px-3 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {picks.map(pick => (
                <PickRow key={pick.ticker} pick={pick} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export default function PerformanceView({ performance, loading, error }) {
  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-24 text-center">
        <div className="w-8 h-8 border-2 border-gray-700 border-t-blue-400 rounded-full animate-spin mb-4" />
        <p className="text-gray-400 text-sm">Loading performance data…</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl bg-red-950 border border-red-800 px-5 py-4 text-sm text-red-300">
        Could not load performance data: {error}
      </div>
    );
  }

  if (!performance) return null;

  const { scans_in_window, evaluated_at, per_scan, aggregate, weeks_requested } = performance;

  if (scans_in_window === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-24 text-center">
        <div className="w-16 h-16 mb-4 rounded-full bg-gray-900 border border-gray-800 flex items-center justify-center">
          <svg className="w-8 h-8 text-gray-600" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
              d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
          </svg>
        </div>
        <p className="text-gray-400 font-medium">No completed scans in the last {weeks_requested} weeks</p>
        <p className="text-gray-600 text-sm mt-1">Run a scan to start tracking performance</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Header line */}
      <div className="flex items-center justify-between">
        <p className="text-sm text-gray-500">
          Showing <span className="text-gray-300 font-medium">{scans_in_window} scan{scans_in_window !== 1 ? "s" : ""}</span> from the last {weeks_requested} week{weeks_requested !== 1 ? "s" : ""}
        </p>
        <p className="text-xs text-gray-700">Evaluated {fmtDateTime(evaluated_at)}</p>
      </div>

      {/* Aggregate card */}
      <AggregateCard aggregate={aggregate} />

      {/* Per-scan accordions — most recent first */}
      <div className="space-y-2">
        <h3 className="text-sm font-medium text-gray-400">Per-Scan Breakdown</h3>
        {per_scan.map(scan => (
          <ScanAccordion key={scan.filename} scan={scan} />
        ))}
      </div>
    </div>
  );
}
