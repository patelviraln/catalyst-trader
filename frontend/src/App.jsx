import { useReducer, useEffect, useRef, useCallback } from "react";
import RefreshBar from "./components/RefreshBar";
import ProgressBar from "./components/ProgressBar";
import StockCard from "./components/StockCard";
import PortfolioSummary from "./components/PortfolioSummary";
import ScanHistory from "./components/ScanHistory";
import ErrorBanner from "./components/ErrorBanner";
import ViewToggle from "./components/ViewToggle";
import PerformanceView from "./components/PerformanceView";

// ── State ──────────────────────────────────────────────────────────────────

const init = {
  picks: [],
  portfolioReasoning: "",
  disclaimer: "",
  loading: false,
  error: null,
  progress: null,
  scannedAt: null,
  scanDuration: null,
  history: [],
  config: null,
  view: "current",
  performance: null,
  performanceLoading: false,
  performanceError: null,
  backendUp: true,
};

function reducer(state, action) {
  switch (action.type) {
    case "SET_SCAN":
      return {
        ...state,
        picks: action.picks ?? [],
        portfolioReasoning: action.portfolioReasoning ?? "",
        disclaimer: action.disclaimer ?? "",
        scannedAt: action.scannedAt ?? null,
        scanDuration: action.scanDuration ?? null,
      };
    case "SET_CONFIG":
      return { ...state, config: action.config };
    case "SET_HISTORY":
      return { ...state, history: action.history };
    case "SCAN_START":
      return { ...state, loading: true, error: null, progress: null };
    case "PROGRESS":
      return { ...state, progress: action.data };
    case "SCAN_COMPLETE":
      return {
        ...state,
        loading: false,
        progress: null,
        picks: action.picks ?? [],
        portfolioReasoning: action.portfolioReasoning ?? "",
        disclaimer: action.disclaimer ?? "",
        scannedAt: action.scannedAt,
        scanDuration: action.scanDuration,
      };
    case "SCAN_ERROR":
      return { ...state, loading: false, progress: null, error: action.message };
    case "DISMISS_ERROR":
      return { ...state, error: null };
    case "SET_VIEW":
      return { ...state, view: action.view };
    case "PERFORMANCE_LOADING":
      return { ...state, performanceLoading: true, performanceError: null };
    case "PERFORMANCE_LOADED":
      return { ...state, performanceLoading: false, performance: action.data };
    case "PERFORMANCE_ERROR":
      return { ...state, performanceLoading: false, performanceError: action.message };
    case "SET_BACKEND_UP":
      return { ...state, backendUp: action.up };
    default:
      return state;
  }
}

// Parse a non-2xx fetch response into a user-friendly message.
async function extractErrorMessage(response) {
  const status = response.status;
  try {
    const text = await response.text();
    try {
      const body = JSON.parse(text);
      return body.detail || body.error || `HTTP ${status}`;
    } catch {
      return text?.slice(0, 200) || `HTTP ${status}`;
    }
  } catch {
    return `HTTP ${status}`;
  }
}

// ── App ────────────────────────────────────────────────────────────────────

export default function App() {
  const [state, dispatch] = useReducer(reducer, init);
  const esRef = useRef(null);
  // Mirror loading flag — onerror callbacks see stale state without this
  const loadingRef = useRef(false);

  // ── Initial data load ──────────────────────────────────────────────────

  useEffect(() => {
    let cancelled = false;

    async function init() {
      // Probe /health first — if it fails, the backend is down and other
      // calls will all silently fail. Surface this clearly.
      try {
        const r = await fetch("/health");
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
      } catch {
        if (!cancelled) dispatch({ type: "SET_BACKEND_UP", up: false });
        return;
      }
      if (cancelled) return;
      dispatch({ type: "SET_BACKEND_UP", up: true });

      try {
        const r = await fetch("/scan/cached");
        if (r.ok) {
          const data = await r.json();
          if (!cancelled && data?.picks?.length) {
            dispatch({
              type: "SET_SCAN",
              picks: data.picks,
              portfolioReasoning: data.portfolio_reasoning ?? "",
              disclaimer: data.disclaimer ?? "",
              scannedAt: data.scanned_at,
              scanDuration: data.scan_duration_seconds,
            });
          }
        }
      } catch (err) {
        console.warn("Failed to load cached scan:", err);
      }

      try {
        const r = await fetch("/scan/history");
        if (r.ok && !cancelled) {
          dispatch({ type: "SET_HISTORY", history: await r.json() });
        }
      } catch (err) {
        console.warn("Failed to load scan history:", err);
      }

      try {
        const r = await fetch("/config");
        if (r.ok && !cancelled) {
          dispatch({ type: "SET_CONFIG", config: await r.json() });
        }
      } catch (err) {
        console.warn("Failed to load config:", err);
      }
    }

    init();
    return () => { cancelled = true; };
  }, []);

  // ── SSE scan ───────────────────────────────────────────────────────────

  const startScan = useCallback(() => {
    if (loadingRef.current) return;

    // Close any previous connection
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }

    dispatch({ type: "SCAN_START" });
    loadingRef.current = true;
    const es = new EventSource("/scan/stream");
    esRef.current = es;

    es.addEventListener("progress", e => {
      try { dispatch({ type: "PROGRESS", data: JSON.parse(e.data) }); } catch {}
    });

    es.addEventListener("complete", e => {
      try {
        const data = JSON.parse(e.data);
        dispatch({
          type: "SCAN_COMPLETE",
          picks: data.picks,
          portfolioReasoning: data.portfolio_reasoning ?? "",
          disclaimer: data.disclaimer ?? "",
          scannedAt: data.scanned_at,
          scanDuration: data.scan_duration_seconds,
        });
        // Refresh history list
        fetch("/scan/history")
          .then(r => r.json())
          .then(h => dispatch({ type: "SET_HISTORY", history: h }))
          .catch(() => {});
      } catch {}
      loadingRef.current = false;
      es.close();
      esRef.current = null;
    });

    es.addEventListener("error", e => {
      let msg = "Scan failed. Please try again.";
      try {
        const data = JSON.parse(e.data);
        msg = data.detail ?? data.error ?? msg;
      } catch {}
      dispatch({ type: "SCAN_ERROR", message: msg });
      loadingRef.current = false;
      es.close();
      esRef.current = null;
    });

    // Native EventSource error (network drop, 409, etc.) — only fires if no
    // named complete/error event already cleared loadingRef.
    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED && loadingRef.current) {
        dispatch({
          type: "SCAN_ERROR",
          message: "Connection lost. Check that the backend is running and retry.",
        });
        loadingRef.current = false;
        esRef.current = null;
      }
    };

    return () => { es.close(); esRef.current = null; loadingRef.current = false; };
  }, []);

  // ── Load historical scan ───────────────────────────────────────────────

  const loadHistorical = useCallback(async filename => {
    if (filename === "current") {
      const r = await fetch("/scan/cached").catch(() => null);
      if (r?.ok) {
        const data = await r.json();
        dispatch({
          type: "SET_SCAN",
          picks: data.picks ?? [],
          portfolioReasoning: data.portfolio_reasoning ?? "",
          disclaimer: data.disclaimer ?? "",
          scannedAt: data.scanned_at,
          scanDuration: data.scan_duration_seconds,
        });
      }
      return;
    }
    const r = await fetch(`/scan/history/${filename}`).catch(() => null);
    if (r?.ok) {
      const data = await r.json();
      dispatch({
        type: "SET_SCAN",
        picks: data.picks ?? [],
        portfolioReasoning: data.portfolio_reasoning ?? "",
        disclaimer: data.disclaimer ?? "",
        scannedAt: data.scanned_at,
        scanDuration: data.scan_duration_seconds,
      });
    }
  }, []);

  const dismissError = useCallback(() => dispatch({ type: "DISMISS_ERROR" }), []);

  // ── Performance look-back ──────────────────────────────────────────────

  const fetchPerformance = useCallback(async () => {
    dispatch({ type: "PERFORMANCE_LOADING" });
    try {
      const r = await fetch("/performance?weeks=4");
      if (!r.ok) {
        const msg = await extractErrorMessage(r);
        if (r.status === 404) {
          throw new Error(
            "Performance endpoint not reachable (404). Restart the Vite dev " +
            "server to pick up the latest proxy config, or check that the " +
            "backend is running on port 8000."
          );
        }
        throw new Error(msg);
      }
      const data = await r.json();
      dispatch({ type: "PERFORMANCE_LOADED", data });
    } catch (err) {
      const message = err.name === "TypeError"
        ? "Backend unreachable — check that the dev server is running."
        : err.message;
      dispatch({ type: "PERFORMANCE_ERROR", message });
    }
  }, []);

  const handleViewChange = useCallback(newView => {
    dispatch({ type: "SET_VIEW", view: newView });
  }, []);

  // Fetch performance when switching to look-back view (once per session)
  useEffect(() => {
    if (state.view === "lookback" && state.performance === null && !state.performanceLoading) {
      fetchPerformance();
    }
  }, [state.view, state.performance, state.performanceLoading, fetchPerformance]);

  // ── Render ─────────────────────────────────────────────────────────────

  const {
    picks, portfolioReasoning, disclaimer, loading, error, progress,
    scannedAt, scanDuration, history, config,
    view, performance, performanceLoading, performanceError,
    backendUp,
  } = state;

  return (
    <div className="min-h-screen bg-gray-950 text-white flex flex-col">

      {/* Header */}
      <header className="border-b border-gray-800 px-6 py-4 shrink-0">
        <h1 className="text-xl font-bold tracking-tight">Catalyst Scanner</h1>
        <p className="text-xs text-gray-500 mt-0.5">S&amp;P 500 Swing Trade Finder</p>
      </header>

      {/* Backend-down banner (priority over scan errors) */}
      {!backendUp && (
        <div className="bg-red-900 border-b border-red-700 px-6 py-3 text-sm text-red-100 flex items-center justify-between gap-4">
          <span>
            <span className="font-semibold">Backend unreachable.</span>{" "}
            Start it with <code className="bg-red-950 px-1 rounded">./run.ps1</code> or
            check that <code className="bg-red-950 px-1 rounded">http://localhost:8000</code> is alive.
          </span>
          <button
            onClick={() => window.location.reload()}
            className="px-3 py-1 rounded bg-red-800 hover:bg-red-700 text-white text-xs font-semibold"
          >
            Retry
          </button>
        </div>
      )}

      {/* Error banner */}
      <ErrorBanner error={error} onDismiss={dismissError} onRetry={startScan} />

      {/* Refresh bar */}
      <RefreshBar
        scannedAt={scannedAt}
        scanDuration={scanDuration}
        loading={loading}
        config={config}
        onRefresh={startScan}
        view={view}
        onRefreshPerformance={fetchPerformance}
        performanceLoading={performanceLoading}
      />

      {/* Progress bar (only during scan) */}
      {loading && <ProgressBar progress={progress} />}

      {/* Main content */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-6 space-y-6">

        {/* View toggle */}
        <ViewToggle view={view} onChange={handleViewChange} />

        {/* ── Look Back view ── */}
        {view === "lookback" && (
          <PerformanceView
            performance={performance}
            loading={performanceLoading}
            error={performanceError}
          />
        )}

        {/* ── Current Picks view ── */}
        {view === "current" && (
          <>
            {/* History selector */}
            {(history.length > 0 || picks.length > 0) && (
              <ScanHistory
                history={history}
                onLoad={loadHistorical}
                currentScannedAt={scannedAt}
              />
            )}

            {/* Empty state */}
            {picks.length === 0 && !loading && (
              <div className="flex flex-col items-center justify-center py-24 text-center">
                <div className="w-16 h-16 mb-4 rounded-full bg-gray-900 border border-gray-800 flex items-center justify-center">
                  <svg className="w-8 h-8 text-gray-600" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
                      d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
                  </svg>
                </div>
                <p className="text-gray-400 font-medium">No scan data available</p>
                <p className="text-gray-600 text-sm mt-1">
                  Click <span className="text-gray-400 font-medium">Refresh Scan</span> to analyse the S&amp;P 500
                </p>
              </div>
            )}

            {/* Loading placeholder cards */}
            {loading && picks.length === 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                {[...Array(3)].map((_, i) => (
                  <div key={i} className="bg-gray-900 border border-gray-800 rounded-xl h-64 animate-pulse" />
                ))}
              </div>
            )}

            {/* Stock cards */}
            {picks.length > 0 && (
              <>
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                  {picks.map(pick => (
                    <StockCard key={pick.ticker} pick={pick} />
                  ))}
                </div>
                <PortfolioSummary picks={picks} portfolioReasoning={portfolioReasoning} disclaimer={disclaimer} />
              </>
            )}
          </>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t border-gray-800 px-6 py-3 text-center shrink-0">
        <p className="text-xs text-gray-700">
          Catalyst Scanner — for educational purposes only. Not financial advice.
        </p>
      </footer>
    </div>
  );
}
