export default function ViewToggle({ view, onChange }) {
  return (
    <div role="group" aria-label="Dashboard view" className="flex items-center gap-1 bg-gray-900 border border-gray-800 rounded-lg p-1 w-fit">
      <button
        onClick={() => onChange("current")}
        aria-pressed={view === "current"}
        className={`px-4 py-1.5 rounded-md text-sm font-medium transition-colors ${
          view === "current"
            ? "bg-gray-700 text-white"
            : "text-gray-400 hover:text-gray-200"
        }`}
      >
        Current Picks
      </button>
      <button
        onClick={() => onChange("lookback")}
        aria-pressed={view === "lookback"}
        className={`px-4 py-1.5 rounded-md text-sm font-medium transition-colors ${
          view === "lookback"
            ? "bg-gray-700 text-white"
            : "text-gray-400 hover:text-gray-200"
        }`}
      >
        Look Back
      </button>
    </div>
  );
}
