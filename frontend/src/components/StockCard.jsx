import SignalBadge from "./SignalBadge";
import { PORTFOLIO_TOTAL } from "../constants";

const RANK_STYLES = {
  1: "bg-yellow-400 text-yellow-900 ring-2 ring-yellow-400/30",
  2: "bg-gray-300 text-gray-800 ring-2 ring-gray-300/30",
  3: "bg-amber-600 text-amber-100 ring-2 ring-amber-600/30",
};

function rankStyle(rank) {
  return RANK_STYLES[rank] ?? "bg-gray-700 text-gray-300";
}

const FACTORS = [
  { key: "technical", label: "Tech", max: 25 },
  { key: "earnings", label: "Earn", max: 25 },
  { key: "momentum_1m", label: "M1", max: 20 },
  { key: "momentum_3m", label: "M3", max: 15 },
  { key: "volume", label: "Vol", max: 10 },
  { key: "sector", label: "Sec", max: 5 },
];

function ScoreBreakdown({ breakdown }) {
  if (!breakdown) return null;
  return (
    <div className="flex items-end gap-1.5" title="Score factors: Technical / Earnings / Momentum 1M / Momentum 3M / Volume / Sector">
      {FACTORS.map(f => {
        const val = breakdown[f.key] ?? 0;
        const frac = f.max > 0 ? val / f.max : 0;
        return (
          <div key={f.key} className="flex flex-col items-center gap-0.5">
            <div className="w-4 h-8 bg-gray-800 rounded-sm flex flex-col justify-end overflow-hidden">
              <div
                className={frac >= 0.99 ? "bg-green-500" : frac > 0 ? "bg-green-700" : "bg-gray-800"}
                style={{ height: `${Math.max(frac * 100, frac > 0 ? 8 : 0)}%` }}
              />
            </div>
            <span className="text-[9px] text-gray-600 leading-none">{f.label}</span>
          </div>
        );
      })}
    </div>
  );
}

function earningsStyle(earningsDate) {
  if (!earningsDate) return null;
  const days = Math.round((new Date(earningsDate) - Date.now()) / 86_400_000);
  if (days <= 7) return { cls: "text-orange-400", label: `${days}d ⚡` };
  if (days <= 30) return { cls: "text-yellow-400", label: `${days}d` };
  return { cls: "text-gray-500", label: `${days}d` };
}

export default function StockCard({ pick }) {
  const {
    rank, ticker, company_name, sector,
    price, target_price, stop_loss, entry_low, entry_high,
    expected_return_pct, risk_reward_ratio,
    earnings_date, score, score_breakdown,
    key_signals, ai_enriched,
    rationale, primary_catalyst, risk_factor,
    allocation_pct = 20,
  } = pick;

  const allocDollars = Math.round((allocation_pct / 100) * PORTFOLIO_TOTAL);
  const earningsInfo = earningsStyle(earnings_date);

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl flex flex-col overflow-hidden hover:border-gray-700 transition-colors">

      {/* ── Header ── */}
      <div className="flex items-start justify-between p-4 pb-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className={`shrink-0 w-9 h-9 rounded-full flex items-center justify-center text-sm font-bold ${rankStyle(rank)}`}>
            {rank}
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-lg font-bold tracking-tight">{ticker}</span>
              {ai_enriched && (
                <span className="text-xs px-1.5 py-0.5 rounded-full bg-purple-950 text-purple-300 border border-purple-800 font-medium">
                  AI
                </span>
              )}
            </div>
            <p className="text-sm text-gray-400 truncate">{company_name}</p>
            <p className="text-xs text-gray-600">{sector}</p>
          </div>
        </div>
        <div className="shrink-0 flex flex-col items-end gap-1.5 ml-2">
          <p className="text-2xl font-bold leading-none">
            {score}
            <span className="text-xs text-gray-600 font-normal">/100</span>
          </p>
          <ScoreBreakdown breakdown={score_breakdown} />
        </div>
      </div>

      {/* ── Price targets ── */}
      <div className="px-4 pb-3 border-t border-gray-800 pt-3">
        <div className="grid grid-cols-4 gap-x-2 gap-y-1 mb-3">
          <div>
            <p className="text-xs text-gray-500 mb-0.5">Price</p>
            <p className="text-sm font-semibold tabular-nums">${price?.toFixed(2)}</p>
          </div>
          <div>
            <p className="text-xs text-gray-500 mb-0.5">Target</p>
            <p className="text-sm font-semibold tabular-nums text-green-400">${target_price?.toFixed(2)}</p>
          </div>
          <div>
            <p className="text-xs text-gray-500 mb-0.5">Stop</p>
            <p className="text-sm font-semibold tabular-nums text-red-400">${stop_loss?.toFixed(2)}</p>
          </div>
          <div>
            <p className="text-xs text-gray-500 mb-0.5">Return</p>
            <p className="text-sm font-semibold tabular-nums text-green-400">+{expected_return_pct?.toFixed(1)}%</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs">
          <span className="text-gray-500">
            Entry{" "}
            <span className="text-gray-300 tabular-nums">
              ${entry_low?.toFixed(2)} – ${entry_high?.toFixed(2)}
            </span>
          </span>
          <span className="text-gray-500">
            R/R <span className="text-gray-300">{risk_reward_ratio}</span>
          </span>
        </div>

        {earningsInfo && (
          <p className={`text-xs mt-1.5 ${earningsInfo.cls}`}>
            Earnings {earnings_date}{" "}
            <span className="opacity-75">({earningsInfo.label})</span>
          </p>
        )}
      </div>

      {/* ── Signal badges ── */}
      <div className="px-4 py-2.5 border-t border-gray-800 flex flex-wrap gap-1">
        {key_signals?.map(sig => <SignalBadge key={sig} label={sig} />)}
      </div>

      {/* ── AI content or fallback note ── */}
      {ai_enriched ? (
        <div className="border-t border-gray-800 flex flex-col divide-y divide-gray-800">
          {primary_catalyst && (
            <div className="px-4 py-3">
              <p className="text-xs font-medium text-gray-400 uppercase tracking-wider mb-1">Catalyst</p>
              <p className="text-sm text-gray-200 leading-relaxed">{primary_catalyst}</p>
            </div>
          )}
          {rationale && (
            <div className="px-4 py-3">
              <p className="text-xs font-medium text-gray-400 uppercase tracking-wider mb-1">Rationale</p>
              <p className="text-xs text-gray-400 leading-relaxed">{rationale}</p>
            </div>
          )}
          {risk_factor && (
            <div className="px-4 py-2.5 bg-red-950/40">
              <p className="text-xs text-red-400 leading-relaxed">
                <span className="font-medium">⚠ Risk:</span> {risk_factor}
              </p>
            </div>
          )}
        </div>
      ) : (
        <div className="px-4 py-2.5 border-t border-gray-800">
          <p className="text-xs text-gray-600 italic">AI unavailable — showing scored results only</p>
        </div>
      )}

      {/* ── Allocation bar ── */}
      <div className="px-4 py-3 border-t border-gray-800 mt-auto">
        <div className="flex items-center gap-2">
          <div className="flex-1 h-1.5 bg-gray-800 rounded-full overflow-hidden">
            <div
              className="h-full bg-green-700 rounded-full"
              style={{ width: `${allocation_pct}%` }}
            />
          </div>
          <span className="text-xs text-gray-400 tabular-nums whitespace-nowrap">
            ${allocDollars.toLocaleString()} ({allocation_pct}%)
          </span>
        </div>
      </div>
    </div>
  );
}
