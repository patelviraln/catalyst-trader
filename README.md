# Catalyst Scanner

A local Windows-native web application that scans all 503 S&P 500 stocks for top swing-trade candidates using a 6-factor quantitative scoring model, with AI-powered qualitative analysis via OpenRouter.

## Features

- **Two-pass scan** — scores all 503 tickers in ~30s cold (1–2s warm cache). Earnings data fetched only for the top 50 candidates to avoid the 10-minute bottleneck of serial API calls.
- **6-factor scoring** — technical setup (25 pts), earnings catalyst (25 pts), momentum vs SPY 1M (20 pts), momentum vs SPY 3M (15 pts), volume signal (10 pts), sector ETF momentum (5 pts).
- **Mechanical price targets** — `target = price + 1.5×ATR14`, `stop = price − 1.0×ATR14`. The AI never generates numbers.
- **AI qualitative analysis** — OpenRouter-powered rationale, primary catalyst, and risk factor for each pick. Any model on OpenRouter works via a single env-var change.
- **Real-time SSE progress** — live progress bar streams scan stages to the browser (tickers → prices → scoring → earnings → AI).
- **Performance look-back** — `/performance?weeks=N` simulates how the scanner's past picks would have traded over 1–4 weeks using actual price data. Displayed in a dedicated view alongside the current picks dashboard.
- **Dark React dashboard** — rank badges, colour-coded targets, signal pills, portfolio P&L summary, 28-day scan history, and look-back toggle.
- **Graceful fallback** — if AI is rate-limited or unavailable, the dashboard still renders all mechanical data with `AI unavailable` notice.

---

## Prerequisites

| Requirement | Minimum version | Notes |
|-------------|-----------------|-------|
| Windows | 10 or 11 | No WSL required |
| Python | 3.11 | Anaconda/miniconda or python.org |
| Node.js | 18 | https://nodejs.org |
| OpenRouter API key | — | Free tier available at https://openrouter.ai/keys |

---

## Quick Start

```powershell
# 1. Clone
git clone https://github.com/patelviraln/catalyst-trader.git
cd catalyst-trader

# 2. Configure
copy backend\.env.example backend\.env
# Edit backend\.env — set OPENROUTER_API_KEY

# 3. Run
.\run.ps1
```

Then open **http://localhost:5173** and click **Refresh Scan**.

---

## Configuration (`backend/.env`)

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENROUTER_API_KEY` | **required** | Your OpenRouter key (`sk-or-...`) |
| `SCANNER_MODEL` | `openai/gpt-oss-120b:free` | Primary OpenRouter model ID — swap without code changes |
| `SCANNER_FALLBACK_MODEL` | `google/gemini-2.5-flash` | Used automatically if the primary model errors. Set to `""` to disable. |
| `CACHE_DIR` | `../cache` | Path for JSON cache files (relative to `backend/`) |
| `PRICE_CACHE_TTL_HOURS` | `4` | How long to reuse price data before re-fetching |
| `EARNINGS_CACHE_TTL_HOURS` | `24` | How long to cache earnings calendar |
| `SCAN_HISTORY_KEEP_DAYS` | `28` | Rolling days of saved scan results (28 supports the 4-week look-back) |

To switch AI models, change `SCANNER_MODEL` and restart — no code changes needed. Examples:

```
SCANNER_MODEL=openai/gpt-oss-120b:free         # Free, default
SCANNER_MODEL=google/gemini-2.5-flash          # Better quality
SCANNER_MODEL=anthropic/claude-haiku-4-5       # Anthropic via OpenRouter
```

---

## Scoring Model

Total score: **0–100 points**.

| # | Factor | Max pts | Signal |
|---|--------|---------|--------|
| 1 | Technical Setup | 25 | above SMA20 + above SMA50 + RSI 50–65 |
| 2 | Earnings Catalyst | 25 | Confirmed earnings within 30 days |
| 3 | Momentum 1M vs SPY | 20 | Outperforms SPY by >3% (1M) |
| 4 | Momentum 3M vs SPY | 15 | Outperforms SPY by >5% (3M) |
| 5 | Volume Signal | 10 | Volume ratio vs 20-day average >1.5× |
| 6 | Sector ETF Momentum | 5 | Sector ETF 1M return positive |

**Filters**: pass-1 pre-filter `score ≥ 30 AND above_sma20`; final filter `score ≥ 40 AND above_sma20 AND above_sma50`.

**Price targets** (never AI-generated):
```
target_price = price + 1.5 × ATR14
stop_loss    = price − 1.0 × ATR14
entry_range  = [price − 0.3×ATR14,  price + 0.3×ATR14]
risk_reward  ≈ 1.5
```

---

## Architecture

```
Browser (React 18 + Vite + Tailwind CDN)
        ↕  SSE stream + REST  (Vite proxy :5173 → :8000)
FastAPI backend (:8000)
  ├── Scan Orchestrator  (/scan/stream — SSE)
  │     ├── data_fetcher.py   Wikipedia scrape, yfinance batch, technicals
  │     ├── scanner.py        Two-pass 6-factor scoring + ATR targets
  │     └── ai_ranker.py      OpenRouter → qualitative analysis only
  └── Cache (JSON files)
        ├── cache/prices_{date}.json      TTL: 4 hours
        ├── cache/earnings_{date}.json    TTL: 24 hours
        └── cache/scans/scan_*.json       28-day rolling history
```

**Key design decisions:**
- **Two-pass scan** — 503 tickers scored on 5 factors in pass 1; earnings fetched for top 50 only in pass 2. Cuts scan time from ~12 min to ~30s.
- **OpenRouter** — single `openai` SDK integration, model is a one-line config change.
- **Mechanical targets** — AI provides qualitative context only; price targets are deterministic ATR formulas, eliminating hallucination risk.
- **JSON file cache** — no database dependency; human-readable; survives restarts.

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | `{"status":"ok","timestamp":"..."}` |
| GET | `/scan/stream` | SSE — triggers full scan, streams progress, emits `complete` |
| GET | `/scan/cached` | Latest scan result from memory (loaded from disk on startup) |
| GET | `/scan/history` | List of historical scans `[{filename, scanned_at, top_pick_ticker}]` |
| GET | `/scan/history/{filename}` | Specific historical scan result |
| GET | `/performance?weeks=N` | Simulates how past picks (last `N` weeks, 1–4) would have traded |
| GET | `/config` | Current model name and cache TTL settings (no secrets) |

---

## Project Structure

```
catalyst-trader/
├── backend/
│   ├── main.py              FastAPI app + SSE endpoint + /performance
│   ├── scanner.py           Two-pass scoring engine
│   ├── data_fetcher.py      yfinance + Wikipedia + earnings
│   ├── ai_ranker.py         OpenRouter integration (with fallback model)
│   ├── cache_manager.py     JSON file cache with TTL
│   ├── performance.py       Trade simulation for the look-back review
│   ├── config.py            Pydantic settings from .env
│   ├── requirements.txt
│   ├── .env.example
│   ├── sp500_fallback.json
│   ├── scripts/
│   │   └── smoke_test.py    Integration smoke test (runs against live server)
│   └── tests/               pytest unit tests (scoring, simulation)
├── frontend/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── App.test.jsx     Vitest unit tests (SSE error handling)
│   │   ├── test-setup.js    Vitest + @testing-library/jest-dom setup
│   │   ├── constants.js     Shared UI constants (e.g. PORTFOLIO_TOTAL)
│   │   └── components/
│   │       ├── RefreshBar.jsx
│   │       ├── ProgressBar.jsx
│   │       ├── StockCard.jsx
│   │       ├── SignalBadge.jsx
│   │       ├── PortfolioSummary.jsx
│   │       ├── ScanHistory.jsx
│   │       ├── ErrorBanner.jsx
│   │       ├── ViewToggle.jsx       Current Picks ↔ Look Back toggle
│   │       └── PerformanceView.jsx  4-week trade-simulation dashboard
│   ├── index.html           Tailwind CDN
│   ├── vite.config.js       Proxy to :8000 + Vitest config
│   └── package.json
├── cache/                   Created at runtime
│   └── scans/
├── run.ps1                  Single-command launcher
└── architecture.md          Full design specification
```

---

## Running Tests

```powershell
# Backend (pytest)
cd backend
python -m pytest tests/ -q

# Frontend (Vitest)
cd frontend
npm test
```

---

## Disclaimer

This tool is for **educational purposes only**. It does not constitute financial advice. Past performance is not indicative of future results. Always do your own due diligence before making any investment decisions.
