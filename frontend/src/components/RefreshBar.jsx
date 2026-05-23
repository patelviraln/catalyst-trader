function formatDate(iso) {
  if (!iso) return "Never";
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

export default function RefreshBar({
  scannedAt, scanDuration, loading, config, onRefresh,
  view, onRefreshPerformance, performanceLoading,
}) {
  const isLookback = view === "lookback";
  const busy = isLookback ? performanceLoading : loading;

  function handleClick() {
    if (busy) return;
    if (isLookback) onRefreshPerformance?.();
    else onRefresh?.();
  }

  return (
    <div className="bg-gray-900 border-b border-gray-800 px-6 py-3 flex items-center justify-between gap-4">
      <div className="min-w-0">
        {!isLookback && (
          <p className="text-sm text-gray-300 truncate">
            Last scan:{" "}
            <span className="text-white font-medium">{formatDate(scannedAt)}</span>
            {scanDuration != null && (
              <span className="text-gray-600 ml-2 text-xs">({scanDuration}s)</span>
            )}
          </p>
        )}
        {isLookback && (
          <p className="text-sm text-gray-300">
            Look Back — last <span className="text-white font-medium">4 weeks</span> of picks
          </p>
        )}
        {config?.model && (
          <p className="text-xs text-gray-600 mt-0.5 truncate">Model: {config.model}</p>
        )}
      </div>
      <button
        onClick={handleClick}
        disabled={busy}
        className="shrink-0 px-4 py-2 rounded-md text-sm font-semibold transition-colors
          bg-green-700 hover:bg-green-600 active:bg-green-800 text-white
          disabled:bg-gray-800 disabled:text-gray-500 disabled:cursor-not-allowed"
      >
        {busy ? (
          <span className="flex items-center gap-2">
            <span className="w-3 h-3 border-2 border-gray-500 border-t-green-400 rounded-full animate-spin" />
            {isLookback ? "Loading…" : "Scanning…"}
          </span>
        ) : isLookback ? "Refresh Performance" : "Refresh Scan"}
      </button>
    </div>
  );
}
