import { PORTFOLIO_TOTAL } from "../constants";

export default function PortfolioSummary({ picks, portfolioReasoning, disclaimer }) {
  const rows = picks.map(p => {
    const alloc = Math.round(((p.allocation_pct ?? 20) / 100) * PORTFOLIO_TOTAL);
    const pnl = Math.round(alloc * ((p.expected_return_pct ?? 0) / 100));
    return { ...p, alloc, pnl };
  });

  const totalAlloc = rows.reduce((s, r) => s + r.alloc, 0);
  const totalPnl = rows.reduce((s, r) => s + r.pnl, 0);
  const totalPct = totalAlloc > 0
    ? ((totalPnl / totalAlloc) * 100).toFixed(1)
    : "0.0";

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl overflow-hidden">

      {/* Header */}
      <div className="flex items-center justify-between px-5 py-3.5 border-b border-gray-800">
        <h2 className="font-semibold text-white">Portfolio Summary</h2>
        <span className="text-gray-400 font-medium tabular-nums">
          ${PORTFOLIO_TOTAL.toLocaleString()}
        </span>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-gray-500 text-xs border-b border-gray-800">
              <th className="px-5 py-2 text-left font-medium">Ticker</th>
              <th className="px-5 py-2 text-right font-medium">Allocation</th>
              <th className="px-5 py-2 text-left font-medium">Entry Range</th>
              <th className="px-5 py-2 text-right font-medium">Target</th>
              <th className="px-5 py-2 text-right font-medium">Est. P&amp;L</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-800">
            {rows.map(r => (
              <tr key={r.ticker} className="hover:bg-gray-800/50 transition-colors">
                <td className="px-5 py-2.5 font-semibold">{r.ticker}</td>
                <td className="px-5 py-2.5 text-right text-gray-300 tabular-nums">
                  ${r.alloc.toLocaleString()}
                </td>
                <td className="px-5 py-2.5 text-gray-400 tabular-nums whitespace-nowrap">
                  ${r.entry_low?.toFixed(0)} – ${r.entry_high?.toFixed(0)}
                </td>
                <td className="px-5 py-2.5 text-right text-green-400 tabular-nums">
                  ${r.target_price?.toFixed(2)}
                </td>
                <td className={`px-5 py-2.5 text-right font-medium tabular-nums ${r.pnl >= 0 ? "text-green-400" : "text-red-400"}`}>
                  {r.pnl >= 0 ? "+" : ""}${r.pnl}
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t-2 border-gray-700 font-semibold">
              <td className="px-5 py-3">Total</td>
              <td className="px-5 py-3 text-right tabular-nums">${totalAlloc.toLocaleString()}</td>
              <td />
              <td />
              <td className={`px-5 py-3 text-right tabular-nums ${totalPnl >= 0 ? "text-green-400" : "text-red-400"}`}>
                {totalPnl >= 0 ? "+" : ""}${totalPnl}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>

      {/* Footer */}
      <div className="px-5 py-4 border-t border-gray-800 space-y-1">
        <p className={`text-sm font-semibold ${totalPnl >= 0 ? "text-green-400" : "text-red-400"}`}>
          Expected P&amp;L: {totalPnl >= 0 ? "+" : ""}${totalPnl.toLocaleString()}{" "}
          <span className="text-xs font-normal opacity-80">
            ({totalPnl >= 0 ? "+" : ""}{totalPct}%)
          </span>
        </p>
        <p className="text-xs text-gray-600 italic leading-relaxed">
          ⚠ Past performance is not indicative of future results. This tool is for educational
          purposes only. Do your own due diligence before making investment decisions.
        </p>
      </div>

      {/* AI Portfolio Summary */}
      {portfolioReasoning && (
        <div className="px-5 py-4 border-t border-gray-800 space-y-2">
          <p className="text-xs font-medium text-purple-400 uppercase tracking-wider">AI Portfolio Reasoning</p>
          <p className="text-sm text-gray-300 leading-relaxed">{portfolioReasoning}</p>
          {disclaimer && (
            <p className="text-xs text-gray-600 italic leading-relaxed">{disclaimer}</p>
          )}
        </div>
      )}
    </div>
  );
}
