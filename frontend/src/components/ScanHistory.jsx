import { useEffect, useState } from "react";

function fmtDate(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("en-GB", {
      day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

export default function ScanHistory({ history, onLoad, currentScannedAt }) {
  const [selected, setSelected] = useState("current");

  // Reset dropdown to "current" when a new scan completes
  useEffect(() => {
    setSelected("current");
  }, [currentScannedAt]);

  function handleChange(e) {
    const val = e.target.value;
    setSelected(val);
    onLoad(val);
  }

  return (
    <div className="flex items-center gap-3 flex-wrap">
      <label htmlFor="history-select" className="text-sm text-gray-500 shrink-0">
        Viewing:
      </label>
      <select
        id="history-select"
        value={selected}
        onChange={handleChange}
        className="bg-gray-800 border border-gray-700 text-sm text-white rounded-md px-3 py-1.5
          focus:outline-none focus:ring-1 focus:ring-gray-600 transition-colors"
      >
        <option value="current">Current scan</option>
        {history.map(h => (
          <option key={h.filename} value={h.filename}>
            {fmtDate(h.scanned_at)} — {h.top_pick_ticker}
          </option>
        ))}
      </select>
      {history.length > 0 && (
        <span className="text-xs text-gray-600 tabular-nums">
          {history.length} scan{history.length !== 1 ? "s" : ""} saved
        </span>
      )}
    </div>
  );
}
