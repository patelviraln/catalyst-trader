import { useEffect, useRef } from "react";

export default function ErrorBanner({ error, onDismiss, onRetry }) {
  const timerRef = useRef(null);

  useEffect(() => {
    if (!error) return;
    timerRef.current = setTimeout(onDismiss, 30_000);
    return () => clearTimeout(timerRef.current);
  }, [error, onDismiss]);

  if (!error) return null;

  return (
    <div className="bg-red-950 border-b border-red-800 px-6 py-3 flex items-center justify-between gap-4">
      <p className="text-sm text-red-300 flex-1">{error}</p>
      <div className="flex items-center gap-2 shrink-0">
        <button
          onClick={() => { onDismiss(); onRetry(); }}
          className="text-xs bg-red-700 hover:bg-red-600 active:bg-red-800 px-3 py-1 rounded text-white transition-colors"
        >
          Retry
        </button>
        <button
          onClick={onDismiss}
          className="text-red-400 hover:text-white text-xl leading-none transition-colors"
          aria-label="Dismiss"
        >
          &times;
        </button>
      </div>
    </div>
  );
}
