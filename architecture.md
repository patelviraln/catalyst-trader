# Catalyst Scanner — Architecture & Implementation Plan

## Overview

A local Windows-native web application that scans S&P 500 stocks for the top 5 swing-trade candidates using a 6-factor quantitative scoring model, with AI-powered qualitative analysis via OpenRouter (model-swappable). Results are displayed in a dark-themed React dashboard with real-time scan progress via SSE.

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                        Browser (React)                       │
│  ┌──────────┐ ┌──────────┐ ┌────────────┐ ┌──────────────┐ │
│  │RefreshBar│ │StockCards│ │PortfolioSum│ │ ScanHistory  │ │
│  └────┬─────┘ └────▲─────┘ └─────▲──────┘ └──────▲───────┘ │
│       │             │             │                │         │
│       ▼             │             │                │         │
│  ┌─────────────────────────────────────────────────────────┐│
│  │                  State Manager (React Context)          ││
│  └────────────────────────┬────────────────────────────────┘│
│                           │  SSE stream + REST              │
└───────────────────────────┼─────────────────────────────────┘
                            │
                   Vite Dev Proxy (:5173 → :8000)
                            │
┌───────────────────────────┼─────────────────────────────────┐
│                    FastAPI Backend (:8000)                    │
│                           │                                  │
│  ┌────────────────────────▼────────────────────────────────┐│
│  │              Scan Orchestrator (SSE endpoint)            ││
│  │  emits: progress events → "fetching prices 120/503"     ││
│  └──┬──────────┬───────────────┬──────────────┬────────────┘│
│     ▼          ▼               ▼              ▼             │
│  ┌──────┐ ┌────────┐ ┌──────────────┐ ┌──────────────────┐ │
│  │Ticker│ │ Price   │ │   Scoring    │ │  AI Ranker       │ │
│  │Fetch │ │ Fetcher │ │   Engine     │ │  (OpenRouter)    │ │
│  │      │ │(yfinance│ │  6-factor +  │ │  model-swappable │ │
│  │ Wiki │ │ batch)  │ │  mechanical  │ │  qualitative     │ │
│  │scrape│ │        │ │  targets     │ │  analysis only   │ │
│  └──────┘ └────────┘ └──────┬───────┘ └──────────────────┘ │
│                              │                               │
│                    ┌─────────▼──────────┐                    │
│                    │  Earnings Fetcher  │                    │
│                    │  (top 50 only —    │                    │
│                    │   two-pass design) │                    │
│                    └───────────────────┘                    │
│                                                              │
│  ┌──────────────────────────────────────────────────────────┐│
│  │              Cache Layer (JSON files)                     ││
│  │  cache/prices_{date}.json   — TTL: 4 hours               ││
│  │  cache/earnings_{date}.json — TTL: 24 hours              ││
│  │  cache/scans/scan_{timestamp}.json — keep last 28 days   ││
│  └──────────────────────────────────────────────────────────┘│
└──────────────────────────────────────────────────────────────┘
                            │
                   ┌────────▼────────┐
                   │   OpenRouter    │
                   │   /api/v1/...   │
                   │ (OpenAI compat) │
                   └─────────────────┘
```

---

## Tech Stack

| Layer | Technology | Why |
|-------|-----------|-----|
| Backend | Python 3.11+ / FastAPI | Async-ready, great for SSE, simple to run |
| Frontend | React 18 / Vite / Tailwind (CDN) | Fast dev server, hot reload, proxy built-in |
| Data | yfinance | Free, no API key, covers price + earnings |
| AI | OpenRouter (OpenAI-compatible SDK) | Swap models via env var, single integration |
| Cache | JSON files in `cache/` directory | No extra dependency, human-readable, easy to debug |
| Runtime | Windows native (PowerShell) | No WSL dependency |
| Default Model | `openai/gpt-oss-120b:free` | Free-tier default; fallback set to `google/gemini-2.5-flash` |

---

## Key Design Decisions

### 1. OpenRouter instead of direct Anthropic API

Uses the `openai` Python SDK pointed at OpenRouter's base URL. Model is configured via `SCANNER_MODEL` env var — change it in `.env` and restart, or expose it in the UI later.

```
OPENROUTER_API_KEY=sk-or-...
SCANNER_MODEL=openai/gpt-oss-120b:free
SCANNER_FALLBACK_MODEL=google/gemini-2.5-flash
```

### 2. Two-pass scan (earnings bottleneck fix)

The original plan called 503 individual yfinance earnings lookups (~10 min). Instead:

- **Pass 1**: Score all 503 tickers on 5 factors (technicals, momentum 1M, momentum 3M, volume, sector) — earnings excluded
- **Pass 2**: Take the top 50 candidates from pass 1, fetch earnings for only those 50 tickers (~30s instead of ~10min)
- **Pass 3**: Re-score top 50 with the earnings factor included, final sort

This cuts the scan from ~12 minutes to ~90 seconds.

### 3. Mechanical price targets (no AI hallucination)

The AI model does NOT generate price targets. Instead:

- **Target price** = current price + (1.5 * ATR14) — based on 14-day Average True Range
- **Stop loss** = current price - (1.0 * ATR14)
- **Entry range** = [price - 0.3*ATR14, price + 0.3*ATR14]

The AI model provides only:
- Qualitative ranking rationale
- Primary catalyst identification
- Risk factor analysis
- Portfolio allocation reasoning

This eliminates fabricated numbers entirely.

### 4. SSE streaming for scan progress

`POST /scan` is replaced by `GET /scan/stream` (SSE). The frontend opens an EventSource connection and receives progress events:

```
event: progress
data: {"stage": "prices", "current": 120, "total": 503, "message": "Fetching prices..."}

event: progress
data: {"stage": "scoring", "current": 400, "total": 503, "message": "Scoring candidates..."}

event: progress
data: {"stage": "earnings", "current": 30, "total": 50, "message": "Checking earnings for top candidates..."}

event: progress
data: {"stage": "ai_ranking", "current": 0, "total": 1, "message": "AI analysing top candidates..."}

event: complete
data: {"picks": [...], "scanned_at": "...", "scan_duration_seconds": 72.3}

event: error
data: {"error": "yfinance rate limited", "detail": "..."}
```

### 5. Scan history (7-day rolling)

Each completed scan is saved to `cache/scans/scan_{YYYYMMDD_HHmmss}.json`. Files older than 7 days are purged on each new scan. The UI provides a dropdown to load and compare historical scans.

### 6. JSON file cache with TTL

```
cache/
├── prices_{YYYY-MM-DD}.json       # All 503 tickers, TTL: 4 hours
├── earnings_{YYYY-MM-DD}.json     # Top-50 earnings, TTL: 24 hours
├── sectors_{YYYY-MM-DD}.json      # Sector ETF returns, TTL: 4 hours
└── scans/
    ├── scan_20260519_143022.json   # Full scan result
    ├── scan_20260518_091500.json
    └── ...                         # Rolling 7 days
```

On scan start: check if a valid (non-expired) cache file exists. If yes, load from disk instead of fetching. This makes repeat scans within 4 hours near-instant (~5s for scoring + AI call only).

---

## Risk Mitigations

| Risk | Mitigation |
|------|-----------|
| **yfinance rate limiting / flakiness** | Batch download all tickers in one `yfinance.download()` call. Retry once on failure with 5s delay. Cache results for 4 hours. |
| **Earnings calendar bottleneck (503 serial calls)** | Two-pass design — only fetch earnings for top 50 pre-scored candidates. |
| **Wikipedia table structure changes** | Primary: Wikipedia scrape. Fallback: hardcoded `sp500_fallback.json` file with last-known ticker list (updated manually). Log warning on fallback. |
| **AI hallucinated price targets** | Mechanical ATR-based targets only. AI provides qualitative analysis, never numbers. |
| **AI API failure** | Graceful degradation — return top 5 from scoring engine with `ai_enriched: false` flag. UI still renders, just without catalyst/risk text. |
| **Windows compatibility** | `run.ps1` PowerShell script. No bash, no WSL. Use `Start-Process` for background processes. |
| **90s+ scan time with no feedback** | SSE streaming with granular progress events. Frontend shows live progress bar. |
| **Cache lost on restart** | JSON files on disk survive restarts. In-memory latest-scan cache is re-populated from most recent file on startup. |
| **Stale data served as fresh** | Every cache file has a `fetched_at` timestamp. TTL is checked on read. UI shows "Data as of: {time}" prominently. |
| **Large Tailwind CDN payload** | Acceptable for local-only use. No purging needed — not deployed to production. |

---

## Scoring Model (6 Factors)

Total score: 0–100 points.

| # | Factor | Weight | Signal | Score Rule |
|---|--------|--------|--------|------------|
| 1 | Technical Setup | 25 | above_sma20 AND above_sma50 AND rsi_in_range (50-65) | 25 if all 3 true, 12 if 2 true, 0 otherwise |
| 2 | Earnings Catalyst | 25 | Confirmed earnings within 30 days (fetched in pass 2) | 25 if <=7 days, 18 if <=14 days, 10 if <=30 days, 0 if none |
| 3 | Momentum 1M | 20 | mom_1m relative to SPY | 20 if outperforms >3%, 10 if 1-3%, 0 if under |
| 4 | Momentum 3M | 15 | mom_3m relative to SPY | 15 if outperforms >5%, 8 if 2-5%, 0 if under |
| 5 | Volume Signal | 10 | volume_ratio (today vs 20d avg) | 10 if >1.5x, 5 if 1.2-1.5x, 0 if below |
| 6 | Sector Momentum | 5 | Sector ETF 1M return | 5 if positive, 0 if negative |

**Sector ETF mapping**: Technology=XLK, Healthcare=XLV, Financials=XLF, Energy=XLE, Consumer Disc.=XLY, Industrials=XLI, Comms=XLC, Materials=XLB, Real Estate=XLRE, Utilities=XLU, Consumer Staples=XLP

**Pre-filter** (applied after pass 1): score >= 30 AND above_sma20 == true. This is looser than the final filter because earnings data hasn't been added yet.

**Final filter** (applied after pass 2 re-score): score >= 40 AND above_sma20 AND above_sma50.

---

## Mechanical Target Calculation

```
ATR14 = 14-day Average True Range (from price data already fetched)

target_price   = current_price + (1.5 * ATR14)    # ~1.5 ATR upside
stop_loss      = current_price - (1.0 * ATR14)     # ~1.0 ATR downside
entry_low      = current_price - (0.3 * ATR14)     # buy zone bottom
entry_high     = current_price + (0.3 * ATR14)     # buy zone top
risk_reward    = (target_price - current_price) / (current_price - stop_loss)  # should be ~1.5
expected_return = ((target_price - current_price) / current_price) * 100
```

These are displayed as primary numbers. No AI-generated targets anywhere.

---

## API Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | `{"status": "ok", "timestamp": "..."}` |
| GET | `/scan/stream` | SSE endpoint — triggers full scan, streams progress, emits final result |
| GET | `/scan/cached` | Returns latest scan from in-memory cache (loaded from disk on startup) |
| GET | `/scan/history` | Returns list of available historical scans `[{filename, scanned_at, top_pick_ticker}]` |
| GET | `/scan/history/{filename}` | Returns a specific historical scan result |
| GET | `/performance?weeks=N` | Simulates past picks (1–4 weeks) against actual prices |
| GET | `/config` | Returns current model name and cache status (no secrets) |

---

## Implementation Phases

---

### PHASE 1 — Project Scaffold & Configuration

**Goal**: Working project structure, all dependencies declared, run script functional (servers start, nothing crashes).

**Deliverables**:
```
catalyst-scanner/
├── backend/
│   ├── main.py               # FastAPI app (health endpoint only)
│   ├── scanner.py             # Stub
│   ├── data_fetcher.py        # Stub
│   ├── ai_ranker.py           # Stub
│   ├── cache_manager.py       # Stub
│   ├── config.py              # Pydantic settings (env vars)
│   ├── requirements.txt
│   ├── .env.example           # OPENROUTER_API_KEY, SCANNER_MODEL
│   └── sp500_fallback.json    # Fallback ticker list
├── frontend/
│   ├── src/
│   │   ├── App.jsx            # Shell with "Coming in Phase 6" text
│   │   └── main.jsx
│   ├── index.html             # Tailwind CDN link
│   ├── vite.config.js         # Proxy to backend
│   └── package.json
├── cache/                     # Created at runtime
│   └── scans/
├── run.ps1                    # PowerShell: starts backend + frontend
└── architecture.md
```

**run.ps1 behaviour**:
- Check `.env` exists, error if not
- `pip install -r requirements.txt --quiet`
- Start uvicorn in background via `Start-Process`
- `npm install --silent` then `npm run dev` in background
- Print startup URLs
- `Ctrl+C` kills both processes

**Exit criteria**:
- `run.ps1` starts both servers without error
- `http://localhost:8000/health` returns OK
- `http://localhost:5173` shows the React shell
- `.env.example` documents all required env vars

---

### PHASE 2 — Data Fetcher + Cache Layer

**Goal**: All data acquisition functions working with caching. No scoring yet.

**Files**: `data_fetcher.py`, `cache_manager.py`

**cache_manager.py**:
- `get_cached(key, ttl_hours) -> dict | None` — reads JSON, checks `fetched_at` against TTL
- `set_cached(key, data)` — writes JSON with `fetched_at` timestamp
- `purge_old_scans(keep_days=7)` — deletes scan files older than 7 days
- `list_scan_history() -> list[dict]` — returns metadata of saved scans
- All paths under `cache/` directory

**data_fetcher.py**:
- `get_sp500_tickers()` — Wikipedia scrape with fallback to `sp500_fallback.json`
- `get_price_data(tickers, period="3mo")` — single `yfinance.download()` call, returns dict of DataFrames. Uses cache (4h TTL). Retry once on failure.
- `compute_technicals(df) -> dict` — pure computation, no I/O. Returns: price, sma20, sma50, rsi14, above_sma20, above_sma50, rsi_in_range, mom_1m, mom_3m, volume_ratio, **atr14** (new — needed for mechanical targets)
- `get_earnings_calendar(tickers, days_ahead=30)` — yfinance per-ticker calls. Uses cache (24h TTL). Only called with ~50 tickers in practice.

**Exit criteria**:
- `get_sp500_tickers()` returns ~503 tickers
- `get_price_data()` fetches and caches successfully
- Second call within 4 hours reads from cache (logged at INFO)
- `compute_technicals()` returns all expected keys including `atr14`
- `get_earnings_calendar()` works for a small test list

---

### PHASE 3 — Scoring Engine

**Goal**: Full 6-factor scoring with two-pass design and mechanical targets.

**File**: `scanner.py`

**`run_scan(progress_callback=None)` flow**:

```
Pass 1 — Score without earnings
  1. get_sp500_tickers()                       → progress("tickers", ...)
  2. get_price_data(all_tickers + ETFs)        → progress("prices", current, total)
  3. compute_technicals() for each ticker
  4. Score factors 1,3,4,5,6 (skip earnings)
  5. Pre-filter: score >= 30 AND above_sma20
  6. Sort descending, take top 50

Pass 2 — Add earnings to top 50
  7. get_earnings_calendar(top_50_tickers)      → progress("earnings", current, total)
  8. Re-score top 50 with all 6 factors
  9. Final filter: score >= 40 AND above_sma20 AND above_sma50
  10. Sort descending, take top 20

Target calculation for top 20
  11. Compute ATR-based targets for each

Return list of dicts with keys:
  ticker, company_name, sector, price, sma20, sma50, rsi14,
  mom_1m, mom_3m, volume_ratio, atr14, earnings_date,
  score, score_breakdown,
  target_price, stop_loss, entry_low, entry_high,
  expected_return_pct, risk_reward_ratio
```

The `progress_callback` is a callable `(stage, current, total, message)` — the SSE endpoint will wire this up in Phase 5.

**Exit criteria**:
- `run_scan()` completes in under 90 seconds (with warm cache) or under 3 minutes (cold)
- Returns 20 candidates with all required keys
- Score breakdowns are verifiable against the scoring table
- Mechanical targets produce sensible numbers (risk/reward ~1.5)

---

### PHASE 4 — AI Ranker (OpenRouter)

**Goal**: AI selects top 5 from 20 candidates, adds qualitative analysis. No fabricated numbers.

**File**: `ai_ranker.py`

**Integration**:
```python
from openai import OpenAI

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=settings.OPENROUTER_API_KEY,
)
```

**`rank_with_ai(candidates: list[dict]) -> dict`**

System prompt:
```
You are a quantitative swing-trade analyst. You receive pre-screened S&P 500
candidates scored by a 6-factor model with mechanically calculated price targets.
Your job: select the top 5 picks and add qualitative context.

Rules:
- Do NOT invent price targets, analyst ratings, or numbers. Targets are pre-calculated.
- DO provide: ranking rationale, primary catalyst, risk factor, allocation reasoning.
- MUST include a risk disclaimer.
- Return ONLY valid JSON. No markdown, no preamble.
```

User message sends the 20 candidates as JSON, asks for:
```json
{
  "picks": [
    {
      "rank": 1,
      "ticker": "AAPL",
      "rationale": "...",
      "primary_catalyst": "...",
      "key_signals": ["signal1", "signal2"],
      "risk_factor": "..."
    }
  ],
  "portfolio_allocation": [{"ticker": "AAPL", "allocation_pct": 25}],
  "portfolio_reasoning": "...",
  "disclaimer": "..."
}
```

The backend merges this with the mechanical data (targets, scores) before sending to frontend.

**Fallback**: On API error or JSON parse failure → return top 5 by score with `ai_enriched: false`. No qualitative fields, but all numbers still present.

**Exit criteria**:
- AI call completes and returns valid JSON
- Switching `SCANNER_MODEL` in `.env` works without code changes
- Fallback path returns clean top-5 without crashing
- `ai_enriched` flag correctly set on each pick

---

### PHASE 5 — FastAPI Wiring + SSE

**Goal**: All endpoints live, SSE streaming works end-to-end.

**File**: `main.py`

**Endpoints**:
- `GET /health` — returns status + timestamp
- `GET /scan/stream` — SSE endpoint. Creates an async generator that calls `run_scan(progress_callback=emit)` then `rank_with_ai()`. Emits progress, complete, or error events.
- `GET /scan/cached` — returns latest from memory (loaded from disk on startup)
- `GET /scan/history` — lists saved scans
- `GET /scan/history/{filename}` — loads specific historical scan
- `GET /config` — returns model name, cache TTLs (no secrets)

**SSE implementation**:
- Use `sse-starlette` package for clean SSE support
- Lock to prevent concurrent scans (reject with 409 if scan already running)
- On completion: save to `cache/scans/`, update in-memory cache, purge old scans

**Startup**:
- Load most recent scan from `cache/scans/` into memory
- Log startup message with model name and cache directory

**CORS**: Allow `http://localhost:5173`

**Exit criteria**:
- `/scan/stream` emits progress events visible in browser EventSource or curl
- `/scan/cached` returns data after a scan completes
- `/scan/history` lists previous scans
- Concurrent scan requests are rejected with 409
- Backend starts and loads last scan from disk

---

### PHASE 6 — Frontend: Core UI

**Goal**: Functional dashboard that displays scan results and streams progress.

**Component tree**:
```
App.jsx
├── Header                          # Logo, title, subtitle
├── RefreshBar.jsx                  # Last scan time + refresh button
├── ProgressBar.jsx                 # SSE progress (visible during scan)
├── PortfolioSummary.jsx            # Allocation table + total expected P&L
├── StockCard.jsx (x5)              # Individual pick cards
│   └── SignalBadge.jsx             # Pill badges for signals
├── ScanHistory.jsx                 # Dropdown to load historical scans
└── ErrorBanner.jsx                 # Red banner on failure
```

**Detailed component specs**:

#### App.jsx
- Dark background (`bg-gray-950`, white text)
- Header: "Catalyst Scanner" + "S&P 500 Swing Trade Finder" subtitle
- State managed via `useReducer`: `{picks, loading, error, progress, scannedAt, scanDuration, history}`
- On mount: `GET /scan/cached` — if 404, show empty state
- On mount: `GET /scan/history` — populate history dropdown

#### RefreshBar.jsx
- Dark gray bar, full width
- Left: "Last scan: 19 May 2026 14:30" or "Never"
- Left: "Model: google/gemini-2.5-flash" small gray text (from `/config`)
- Right: Green "Refresh Scan" button
- On click: opens EventSource to `/scan/stream`, sets loading state
- Button disabled while scanning

#### ProgressBar.jsx
- Only visible when `loading === true`
- Thin animated bar at top of content area
- Text below: "{stage message}" — e.g. "Fetching prices... 200/503"
- Percentage calculated from `current/total` of current stage
- Multi-stage: tickers (5%) → prices (40%) → scoring (20%) → earnings (15%) → AI (20%)
- Weighted progress so the bar fills smoothly across all stages

#### StockCard.jsx
```
┌─────────────────────────────────────────────┐
│  #1   AAPL                    Score: 82/100 │
│       Apple Inc.              [AI-Enhanced]  │
│       Technology                             │
│─────────────────────────────────────────────│
│  Price      Target     Stop      Return     │
│  $198.50    $211.30    $189.90   +6.4%      │
│                                              │
│  Entry Range: $197.10 – $199.90             │
│  Earnings: 2026-06-02 (14 days) 🟡          │
│  Risk/Reward: 1.48                           │
│─────────────────────────────────────────────│
│  [RSI Bullish] [Above SMA20] [High Volume]  │
│─────────────────────────────────────────────│
│  Catalyst: iPhone 17 launch cycle driving   │
│  upgraded estimates ahead of Q3 earnings     │
│─────────────────────────────────────────────│
│  ⚠ Risk: China tariff escalation could      │
│  pressure supply chain margins               │
│─────────────────────────────────────────────│
│  ██████████████░░░  $1,250 allocated (25%)  │
└─────────────────────────────────────────────┘
```

- Rank badge: gold for #1, silver for #2, bronze for #3, gray for #4-5
- Earnings date color: orange if <=7 days, yellow if <=30 days, gray otherwise
- Expected return: green text
- Risk factor: red text with warning icon
- Allocation bar: colored proportional to allocation percentage
- If `ai_enriched: false`: hide catalyst, risk, allocation sections. Show "AI unavailable — showing scored results only" in muted text.

#### SignalBadge.jsx
- Small pill: blue bg, white text, rounded-full
- Truncate at 40 chars with ellipsis

#### PortfolioSummary.jsx
```
┌──────────────────────────────────────────────────────────┐
│  Portfolio Summary                            $5,000     │
│──────────────────────────────────────────────────────────│
│  Ticker  │ Allocation │ Entry     │ Target  │ Return    │
│  AAPL    │ $1,250     │ $197-199  │ $211.30 │ +$80.50   │
│  MSFT    │ $1,000     │ ...       │ ...     │ +$62.00   │
│  ...     │ ...        │ ...       │ ...     │ ...       │
│──────────────────────────────────────────────────────────│
│  Total   │ $5,000     │           │         │ +$312.50  │
│                                                          │
│  Expected P&L: +$312.50 (+6.3%)                         │
│                                                          │
│  ⚠ Past performance is not indicative of future results.│
│  This tool is for educational purposes only. Do your own │
│  due diligence before making investment decisions.       │
└──────────────────────────────────────────────────────────┘
```

- Expected P&L calculated mechanically: sum of (allocation * expected_return_pct) for each pick
- If AI provided allocation percentages, use those. Otherwise, equal-weight ($1,000 each).
- Disclaimer always visible, gray italic text

#### ScanHistory.jsx
- Dropdown select: "Current scan" + list of historical scans by date
- On select: `GET /scan/history/{filename}` → populate state
- Badge showing "N scans saved" in muted text

#### ErrorBanner.jsx
- Red background banner at top of content
- Error message text + "Retry" button
- Auto-dismiss after 30 seconds or on retry click

**Exit criteria**:
- Dashboard loads and shows empty state or cached results
- Refresh triggers SSE scan with live progress bar
- All 5 stock cards render with correct data
- Portfolio summary calculates correctly
- History dropdown loads previous scans
- Error states display and recover correctly
- Responsive: 1-col mobile, 2-col tablet, 3-col desktop (cards only)

---

### PHASE 7 — Polish, Run Script & Final Testing

**Goal**: Everything works end-to-end from a single `run.ps1` command.

**Tasks**:

1. **run.ps1 finalization**:
   - Verify `.env` exists
   - Create `cache/scans/` directory if missing
   - Install backend deps
   - Install frontend deps
   - Start both servers with proper cleanup on Ctrl+C
   - Print startup banner with URLs

2. **Error edge cases**:
   - yfinance returns empty data for all tickers → clear error message
   - OpenRouter API key invalid → scan completes without AI, clear warning in UI
   - Network offline → cached data still displays, scan fails gracefully
   - Browser refresh during scan → loads cached data, no crash

3. **Logging**:
   - Backend logs to stdout with timestamps
   - Log levels: INFO for normal flow, WARNING for fallbacks/skips, ERROR for failures
   - Scan timing logged at INFO

4. **Final smoke test checklist**:
   - [ ] `run.ps1` starts both servers
   - [ ] Health check passes
   - [ ] Frontend loads with empty state
   - [ ] Refresh scan completes with progress
   - [ ] 5 stock cards display correctly
   - [ ] Portfolio summary calculates correctly
   - [ ] History dropdown works
   - [ ] Switching `SCANNER_MODEL` in `.env` and restarting works
   - [ ] Stopping and restarting preserves last scan
   - [ ] Second scan within 4 hours uses cached prices (visible in logs)
   - [ ] No API keys in any source file (grep check)

**Exit criteria**:
- Full end-to-end flow works from `run.ps1`
- All smoke test items pass
- No hardcoded secrets
- Cache directory created automatically

---

## Directory Structure (Final)

```
catalyst-trader/
├── backend/
│   ├── main.py                # FastAPI app + SSE endpoint + /performance
│   ├── scanner.py             # Two-pass scoring engine
│   ├── data_fetcher.py        # yfinance + Wikipedia + earnings
│   ├── ai_ranker.py           # OpenRouter integration (primary + fallback)
│   ├── cache_manager.py       # JSON file cache with TTL
│   ├── performance.py         # Trade simulation for look-back review
│   ├── config.py              # Pydantic settings from .env
│   ├── requirements.txt
│   ├── .env.example
│   ├── sp500_fallback.json
│   ├── scripts/
│   │   └── smoke_test.py      # Integration smoke test (live server)
│   └── tests/                 # pytest unit tests
│       ├── test_scanner.py
│       └── test_performance.py
├── frontend/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── App.test.jsx       # Vitest unit tests (SSE error handling)
│   │   ├── test-setup.js      # Vitest + @testing-library/jest-dom setup
│   │   ├── constants.js       # Shared UI constants (PORTFOLIO_TOTAL)
│   │   ├── main.jsx
│   │   └── components/
│   │       ├── RefreshBar.jsx
│   │       ├── ProgressBar.jsx
│   │       ├── StockCard.jsx
│   │       ├── SignalBadge.jsx
│   │       ├── PortfolioSummary.jsx
│   │       ├── ScanHistory.jsx
│   │       ├── ErrorBanner.jsx
│   │       ├── ViewToggle.jsx        # Current Picks vs Look Back toggle
│   │       └── PerformanceView.jsx   # 4-week trade-simulation dashboard
│   ├── index.html
│   ├── vite.config.js         # Proxy to backend + Vitest config
│   └── package.json
├── cache/
│   └── scans/
├── run.ps1
└── architecture.md
```

---

## Environment Variables (.env)

```
OPENROUTER_API_KEY=sk-or-...                  # Required
SCANNER_MODEL=openai/gpt-oss-120b:free        # Optional, defaults to openai/gpt-oss-120b:free
SCANNER_FALLBACK_MODEL=google/gemini-2.5-flash # Optional, used when primary errors
CACHE_DIR=../cache                            # Optional, defaults to ../cache
PRICE_CACHE_TTL_HOURS=4                       # Optional, defaults to 4
EARNINGS_CACHE_TTL_HOURS=24                   # Optional, defaults to 24
SCAN_HISTORY_KEEP_DAYS=28                     # Optional, defaults to 28 (supports 4-week look-back)
```

---

## Hard Constraints (All Phases)

- NEVER hardcode API keys in source files
- NEVER auto-trigger a scan — user must click Refresh
- NEVER let the AI model generate price targets or numerical predictions
- NEVER install unlisted packages — add to requirements.txt/package.json first
- ALWAYS stop at phase end and wait for user confirmation
- ALWAYS output exit criteria checklist at end of each phase
- ALWAYS use OpenRouter (never direct provider APIs)
- IF any step fails: log exact error, diagnose, propose fix, wait for approval

---

## Post-Phase-7 Additions

### PHASE 8 — Performance Look-Back

Added `backend/performance.py` with `simulate_trade()` and `aggregate_performance()`. The `/performance?weeks=N` endpoint (N = 1–4) loads scan history files within the window, fetches actual price data, and simulates each pick's outcome (entry at scan-day close, measured against target/stop/time-exit). Frontend additions: `PerformanceView.jsx` (table of simulated trades + win-rate/avg-return summary) and `ViewToggle.jsx` (tab bar toggling between Current Picks and Look Back views).

AI ranker resilience: `ai_ranker.py` now uses a primary model (`SCANNER_MODEL`) with automatic retry on a fallback model (`SCANNER_FALLBACK_MODEL`) before degrading to the no-AI path.

### PHASE 9 — Stability & Test Coverage

- Fixed currency symbol inconsistency across UI components (all amounts use `$`).
- Added backend-down banner in `ErrorBanner.jsx` — shown on startup if `/scan/cached` is unreachable.
- Added `backend/tests/test_scanner.py` (scoring logic) and `backend/tests/test_performance.py` (simulation logic): 32 pytest unit tests total.

### PHASE 10 — Evaluation Fixes

- **C1 — SSE `onerror` stale closure**: `useReducer`'s `dispatch` does not accept function updaters; the `onerror` handler was silently no-op'ing. Fixed by mirroring loading state into `useRef(false)` (`loadingRef`) so the callback always reads the current value.
- **C2 — Smoke test portability**: Replaced hardcoded Anaconda path with `sys.executable`; relocated `backend/_smoke_test.py` → `backend/scripts/smoke_test.py`.
- **H1–H4 — Doc/config drift**: Canonicalised default model, added `SCANNER_FALLBACK_MODEL`, updated `SCAN_HISTORY_KEEP_DAYS` to 28 across `README.md`, `architecture.md`, and `.env.example`.
- Added `frontend/src/App.test.jsx` (3 Vitest tests: SSE drop shows error banner, backend error shows detail, clean complete hides banner). Added Vitest config to `vite.config.js`.

### PHASE 11 — Cleanup

- Extracted `PORTFOLIO_TOTAL = 5000` to `frontend/src/constants.js`; `StockCard` and `PortfolioSummary` import from single source.
- Fixed `loadHistorical("current")` — was dispatching `SET_SCAN` without `portfolioReasoning`/`disclaimer`, causing AI portfolio text to vanish when switching back from history view.
- Moved `scanner.py` inline imports (`get_cached`, `settings`) to module top-level.
- Added `_perf_executor` (max_workers=2) in `main.py` so `/performance` price fetches use their own thread pool and cannot stall behind a running scan.
- Improved cache-coverage miss log to include a sample of missing tickers.
