const STAGE_WEIGHTS = {
  tickers:    { start: 0,  weight: 5  },
  prices:     { start: 5,  weight: 40 },
  scoring:    { start: 45, weight: 20 },
  earnings:   { start: 65, weight: 15 },
  ai_ranking: { start: 80, weight: 20 },
};

function overallPct(progress) {
  if (!progress) return 2; // small non-zero start so bar is visible immediately
  const { stage, current, total } = progress;
  const s = STAGE_WEIGHTS[stage];
  if (!s) return 2;
  const within = total > 0 ? current / total : 0;
  return Math.min(98, s.start + within * s.weight);
}

export default function ProgressBar({ progress }) {
  const pct = overallPct(progress);
  const msg = progress?.message ?? "Initialising…";
  const current = progress?.current ?? 0;
  const total = progress?.total ?? 0;

  return (
    <div className="bg-gray-900 border-b border-gray-800 px-6 py-3">
      <div className="h-1 bg-gray-800 rounded-full overflow-hidden mb-2">
        <div
          className="h-full bg-green-500 rounded-full transition-[width] duration-300 ease-out"
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="flex items-center justify-between">
        <p className="text-xs text-gray-400">
          {msg}
          {total > 0 && (
            <span className="text-gray-600 ml-1">{current}/{total}</span>
          )}
        </p>
        <p className="text-xs text-gray-600">{Math.round(pct)}%</p>
      </div>
    </div>
  );
}
