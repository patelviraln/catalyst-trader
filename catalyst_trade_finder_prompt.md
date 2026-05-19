# Claude Code Prompt — Catalyst Trade Finder UI

> Paste the entire block below into Claude Code. Target: Claude Code (CLI agent).

---

```
## Context (carry forward)
- This is a greenfield project. No existing code.
- Stack decision: Python backend (FastAPI) + React frontend (Vite + Tailwind)
- Data sources: yfinance (price/technicals), earnings-calendar via yfinance or fallback to earningswhispers scrape
- AI ranking layer: Anthropic Claude API (claude-sonnet-4-20250514) called server-side
- Target runtime: local machine, single terminal, `./run.sh` starts everything
- The user is a senior data engineer comfortable reading logs but not maintaining frontend CSS

## Project Goal
Build a local web application called "Catalyst Scanner" that scans S&P 500 stocks for the top 5 swing-trade candidates based on a 6-factor scoring model, and refreshes results on demand via a button click. The entire scan must complete in under 90 seconds.

---

## PHASE 1 — Scaffold (do this first, stop and confirm before Phase 2)

Create this directory structure:
```
catalyst-scanner/
├── backend/
│   ├── main.py             # FastAPI app
│   ├── scanner.py          # Core scoring engine
│   ├── data_fetcher.py     # yfinance + earnings calendar calls
│   ├── claude_ranker.py    # Anthropic API call for final synthesis
│   ├── requirements.txt
│   └── .env.example        # ANTHROPIC_API_KEY placeholder
├── frontend/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── components/
│   │   │   ├── StockCard.jsx
│   │   │   ├── PortfolioSummary.jsx
│   │   │   ├── SignalBadge.jsx
│   │   │   └── RefreshBar.jsx
│   │   └── main.jsx
│   ├── index.html
│   ├── vite.config.js
│   └── package.json
└── run.sh                  # Starts both backend (port 8000) and frontend (port 5173)
```

After scaffolding, output:
✅ Directory structure created
✅ requirements.txt written (list all packages)
✅ package.json written (list all packages)

STOP HERE. Do not proceed to Phase 2 until the user confirms.

---

## PHASE 2 — Backend: Data Fetcher

Implement `data_fetcher.py` with these exact functions. Do NOT add extra functions or refactor beyond what is specified.

### `get_sp500_tickers() -> list[str]`
- Scrape S&P 500 tickers from Wikipedia (https://en.wikipedia.org/wiki/List_of_S%26P_500_companies), column "Symbol"
- Return list of up to 503 tickers as strings
- On failure: raise RuntimeError with message "SP500 ticker fetch failed: {reason}"

### `get_price_data(tickers: list[str], period: str = "3mo") -> dict[str, pd.DataFrame]`
- Use yfinance.download() with group_by="ticker", auto_adjust=True
- Return dict keyed by ticker, value is DataFrame with columns: Open, High, Low, Close, Volume
- Skip tickers where DataFrame is empty or has fewer than 10 rows
- Log skipped tickers at WARNING level using Python logging

### `compute_technicals(df: pd.DataFrame) -> dict`
- Compute and return a dict with these keys ONLY:
  - `price`: float — latest Close
  - `sma20`: float — 20-day simple moving average of Close
  - `sma50`: float — 50-day simple moving average of Close  
  - `rsi14`: float — 14-day RSI using Wilder's smoothing (use pandas-ta or manual implementation)
  - `above_sma20`: bool
  - `above_sma50`: bool
  - `rsi_in_range`: bool — True if 50 <= rsi14 <= 65
  - `mom_1m`: float — percentage return over last 21 trading days
  - `mom_3m`: float — percentage return over last 63 trading days
  - `volume_ratio`: float — today's volume / 20-day average volume

### `get_earnings_calendar(tickers: list[str], days_ahead: int = 30) -> dict[str, str]`
- Use yfinance.Ticker(ticker).calendar to get next earnings date
- Return dict: {ticker: earnings_date_str} for tickers with earnings within `days_ahead` days from today
- earnings_date_str format: "YYYY-MM-DD"
- On any per-ticker failure, skip silently and continue
- Log count of tickers with confirmed upcoming earnings at INFO level

After implementing, output:
✅ data_fetcher.py complete
✅ All 4 functions implemented with described signatures
✅ Error handling in place

STOP HERE. Do not proceed to Phase 3 until the user confirms.

---

## PHASE 3 — Backend: Scoring Engine

Implement `scanner.py`. This is the core of the application.

### Scoring Model

Each ticker receives a score 0–100 built from these 6 factors. Score each factor independently, sum them with the weights below.

| Factor | Weight | Signal | Score Rule |
|--------|--------|--------|------------|
| Technical Setup | 25 | above_sma20 AND above_sma50 AND rsi_in_range | 25 if all 3 true, 12 if 2 true, 0 if fewer |
| Earnings Catalyst | 25 | Has confirmed earnings within 30 days | 25 if within 7 days, 18 if within 14 days, 10 if within 30 days, 0 if none |
| Price Momentum 1M | 20 | mom_1m relative to SPY mom_1m | 20 if outperforms SPY by >3%, 10 if outperforms by 1–3%, 0 if underperforms |
| Price Momentum 3M | 15 | mom_3m relative to SPY mom_3m | 15 if outperforms SPY by >5%, 8 if outperforms by 2–5%, 0 if underperforms |
| Volume Signal | 10 | volume_ratio | 10 if >1.5x average, 5 if 1.2–1.5x, 0 if below |
| Sector Momentum | 5 | Sector ETF 1M return > 0% | 5 if positive, 0 if negative. Map GICS sector to ETF: Technology→XLK, Healthcare→XLV, Financials→XLF, Energy→XLE, Consumer Discretionary→XLY, Industrials→XLI, Communication Services→XLC, Materials→XLB, Real Estate→XLRE, Utilities→XLU, Consumer Staples→XLP |

### `run_scan() -> list[dict]`

1. Call `get_sp500_tickers()` — get full ticker list
2. Call `get_price_data()` for all tickers + ["SPY", "XLK", "XLV", "XLF", "XLE", "XLY", "XLI", "XLC", "XLB", "XLRE", "XLU", "XLP"]
3. Call `get_earnings_calendar()` for all tickers
4. For each ticker: call `compute_technicals()`, then score all 6 factors
5. Pre-filter: ONLY keep tickers where score >= 40 AND above_sma20 == True AND above_sma50 == True
6. Sort descending by score
7. Take top 20 candidates
8. Return list of dicts with these exact keys per ticker:
   - ticker, company_name (from yfinance info if available, else ticker), sector, price, sma20, sma50, rsi14, mom_1m, mom_3m, volume_ratio, earnings_date (or null), score, score_breakdown (dict of factor→points)

Log total scan time at INFO level.

After implementing, output:
✅ scanner.py complete
✅ Scoring model implemented exactly as specified
✅ Pre-filter logic in place
✅ run_scan() returns list[dict] with all required keys

STOP HERE. Do not proceed to Phase 4 until the user confirms.

---

## PHASE 4 — Backend: Claude Ranker

Implement `claude_ranker.py`.

### `rank_with_claude(candidates: list[dict]) -> list[dict]`

Call the Anthropic API once with the top 20 candidates from scanner.py. Use this exact system prompt and user message structure:

**System prompt:**
```
You are a quantitative swing-trade analyst. You receive pre-screened S&P 500 candidates scored by a 6-factor momentum and catalyst model. Your job is to select the top 5 final picks and add qualitative context. You NEVER fabricate price data, analyst ratings, or specific options flow. You work only with the data provided to you plus your training knowledge. You MUST include a risk disclaimer in your output.
```

**User message:** JSON-serialise the candidates list, then append:
```
From these pre-screened candidates, select the top 5 for a 30-day swing trade targeting 16–20% return on a $5,000 portfolio. For each pick return:
- rank (1–5)
- ticker
- company_name
- current_price
- target_price_30d (your estimate based on momentum and analyst context you know)
- expected_return_pct
- primary_catalyst (specific upcoming event or driver)
- entry_range (price range string e.g. "$142–$147")
- key_signals (list of 2–3 strongest signals from the score breakdown)
- risk_factor (single most important downside risk)

Also return:
- portfolio_allocation: how to split $5,000 across the 5 picks (list of {ticker, allocation_usd})
- portfolio_expected_pnl: total expected P&L if all targets hit
- disclaimer: standard risk disclaimer text

Return ONLY a valid JSON object. No markdown, no preamble, no explanation outside the JSON.
```

Parse the response as JSON. On parse failure, log ERROR and return the top 5 candidates from the input list with only the raw scored fields (no Claude enrichment), setting a flag `claude_enriched: false`.

On success, set `claude_enriched: true` on each pick.

**API call parameters:**
- model: "claude-sonnet-4-20250514"
- max_tokens: 4000
- Read ANTHROPIC_API_KEY from environment variable

After implementing, output:
✅ claude_ranker.py complete
✅ Fallback to raw top-5 on API failure
✅ claude_enriched flag set correctly

STOP HERE. Do not proceed to Phase 5 until the user confirms.

---

## PHASE 5 — Backend: FastAPI App

Implement `main.py` with these endpoints ONLY. Do NOT add extra endpoints.

### `GET /health`
Returns: `{"status": "ok", "timestamp": "<ISO datetime>"}`

### `POST /scan`
- Calls `run_scan()` then `rank_with_claude()`  
- Returns: `{"picks": [...], "scanned_at": "<ISO datetime>", "scan_duration_seconds": float, "total_candidates_scored": int}`
- If scan raises an exception, return HTTP 500 with `{"error": "<message>", "detail": "<traceback first line>"}`
- Set CORS to allow origin `http://localhost:5173`
- Set request timeout awareness: log a warning if scan takes >90s

### `GET /scan/cached`
- Returns the last successful `/scan` result from an in-memory cache (simple module-level dict)
- If no cache exists: return HTTP 404 with `{"error": "No scan results cached yet. Run /scan first."}`

Start uvicorn on port 8000. Log startup message: "Catalyst Scanner backend ready on http://localhost:8000"

After implementing, output:
✅ main.py complete
✅ /health, /scan, /scan/cached endpoints implemented
✅ CORS configured for localhost:5173
✅ In-memory cache for last scan

STOP HERE. Do not proceed to Phase 6 until the user confirms.

---

## PHASE 6 — Frontend: React UI

Implement the frontend. Use Tailwind CSS via CDN in index.html (do NOT set up PostCSS or a build plugin). Use React 18 via Vite.

### App.jsx — top-level layout
- Dark background (`bg-gray-950`)
- Header: "⚡ Catalyst Scanner" in white bold, subtitle "S&P 500 Swing Trade Finder"
- `<RefreshBar />` component below header
- `<PortfolioSummary />` component below RefreshBar (only visible when picks loaded)
- Grid of 5 `<StockCard />` components below that (1 column mobile, 2 cols tablet, 3 cols desktop)
- If loading: show centered spinner with text "Scanning {count} S&P 500 stocks…" where count is 503
- If error: show red banner with error message and "Retry" button
- State: `picks` (array), `loading` (bool), `error` (string|null), `scannedAt` (string|null), `scanDuration` (float|null)

On mount: call `GET /scan/cached`. If 404, show empty state with "Hit Refresh to run your first scan." If success, populate state.

### RefreshBar.jsx
- Full-width bar with dark gray background
- Left side: "Last scan: {scannedAt formatted as 'DD MMM YYYY HH:mm'}" or "Never" if null
- Right side: green "🔄 Refresh Scan" button
- On click: POST to /scan, set loading=true, disable button, show progress text "Running scan… (~60–90s)"
- On success: update all state, set loading=false, re-enable button
- On error: set error state, re-enable button

### StockCard.jsx — props: `pick` (object), `rank` (number)
Card layout (dark card, rounded, subtle border):
```
[Rank badge] [Ticker bold large] [Company name small gray]
[Sector tag] [claude_enriched badge if true: "🤖 AI-Enhanced"]

Row: Current Price | Target Price | Expected Return (green if positive)
Row: Entry Range  | Earnings Date (orange if within 7 days, yellow if within 30)

Signal badges row: map key_signals array → <SignalBadge />
Primary Catalyst: italic text block
Risk Factor: small red text prefixed with ⚠️

Allocation bar: "$X,XXX allocated" with thin colored progress bar (allocation/5000 * 100%)
Score: right-aligned "Score: XX/100"
```

### SignalBadge.jsx — props: `label` (string)
- Small pill badge, blue background, white text
- Truncate at 40 chars

### PortfolioSummary.jsx — props: `picks` (array), `allocation` (array), `expectedPnl` (number), `disclaimer` (string)
- Summary card at top spanning full width
- "Portfolio Summary" heading
- Table: Ticker | Allocation | Target Return | Expected P&L
- Total row bolded
- Expected total P&L in large green text: "+£X,XXX" (use GBP symbol since user is UK-based)
- Disclaimer text at bottom in small gray italic

### vite.config.js
```js
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/scan': 'http://localhost:8000',
      '/health': 'http://localhost:8000'
    }
  }
})
```

After implementing frontend, output:
✅ All 5 components implemented
✅ /scan/cached called on mount
✅ POST /scan called on Refresh click
✅ Loading/error states handled
✅ Proxy configured so frontend calls go to backend

STOP HERE. Do not proceed to Phase 7 until the user confirms.

---

## PHASE 7 — Run Script and Final Wiring

### `run.sh`
```bash
#!/bin/bash
set -e

# Check .env exists
if [ ! -f backend/.env ]; then
  echo "ERROR: backend/.env not found. Copy backend/.env.example to backend/.env and set ANTHROPIC_API_KEY"
  exit 1
fi

# Install backend deps
cd backend
pip install -r requirements.txt --quiet
source .env && export ANTHROPIC_API_KEY

# Start backend
uvicorn main:app --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!
echo "✅ Backend started (PID $BACKEND_PID)"

# Install and start frontend
cd ../frontend
npm install --silent
npm run dev &
FRONTEND_PID=$!
echo "✅ Frontend started (PID $FRONTEND_PID)"

echo ""
echo "🚀 Catalyst Scanner running at http://localhost:5173"
echo "   Press Ctrl+C to stop both processes"

# Cleanup on exit
trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; echo 'Stopped.'" EXIT
wait
```

Make run.sh executable: `chmod +x run.sh`

### Final smoke test
1. Run `cd catalyst-scanner && ./run.sh`
2. Verify backend responds: `curl http://localhost:8000/health`
3. Verify frontend loads: confirm no console errors in a new browser tab at http://localhost:5173
4. Do NOT run the actual /scan endpoint — that costs API credits and takes ~90s. The user will trigger it manually.

After completing, output:
✅ run.sh created and executable
✅ Backend health check passes
✅ Frontend loads at localhost:5173 with empty state ("Hit Refresh to run your first scan")
✅ ANTHROPIC_API_KEY is read from backend/.env and NOT hardcoded anywhere
✅ No credentials committed to any file

---

## Hard Constraints — NEVER violate these across all phases

- NEVER hardcode ANTHROPIC_API_KEY in any source file
- NEVER run the /scan endpoint automatically — only on explicit user button click
- NEVER add features beyond what is specified in each phase
- NEVER modify a phase that has already been confirmed by the user
- NEVER install packages not in requirements.txt or package.json without listing them first
- ALWAYS stop at the end of each phase and wait for user confirmation before proceeding
- ALWAYS output the ✅ checklist at the end of each phase
- If any step fails, output the exact error, your diagnosis, and your proposed fix. Ask for approval before applying the fix.
- The app MUST work with a single `./run.sh` command — no manual multi-step startup
```

---

🎯 **Target:** Claude Code (CLI agent)  
💡 **Optimised for:** Agentic multi-phase build with hard stop-and-confirm gates after each phase — prevents Claude Code from over-building, ensures the user can validate data correctness before the expensive AI ranking layer is wired in. All destructive or API-credit-consuming actions require explicit user confirmation.

**Before pasting:** Create `catalyst-scanner/backend/.env` with your `ANTHROPIC_API_KEY=sk-ant-...` after Phase 1 completes. Claude Code will remind you if it's missing.
