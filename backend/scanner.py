"""Two-pass scoring engine: 5-factor pass on all tickers, 6-factor pass on top 50."""
import logging
import time
from datetime import date
from typing import Callable

from data_fetcher import (
    SECTOR_ETFS,
    compute_technicals,
    get_earnings_calendar,
    get_price_data,
    get_sp500_metadata,
)

logger = logging.getLogger("catalyst.scanner")

_PROGRESS_NOOP: Callable = lambda *_: None


# ── Public entry point ───────────────────────────────────────────────────────

def run_scan(progress_callback: Callable | None = None) -> list[dict]:
    """
    Full two-pass scan. Returns top-20 candidates with scores and mechanical targets.
    progress_callback(stage, current, total, message) is called throughout.
    """
    emit = progress_callback or _PROGRESS_NOOP
    t_scan_start = time.time()

    # ── Pass 1: fetch data, score 5 factors ──────────────────────────────────
    emit("tickers", 0, 1, "Fetching S&P 500 ticker list...")
    metadata = get_sp500_metadata()
    tickers = list(metadata.keys())
    emit("tickers", 1, 1, f"Found {len(tickers)} tickers")

    all_symbols = list(set(tickers + ["SPY"] + list(SECTOR_ETFS.values())))
    from cache_manager import get_cached
    from datetime import date as _date
    from config import settings as _settings
    _cache_hit = bool(get_cached(f"prices_{_date.today().isoformat()}", _settings.PRICE_CACHE_TTL_HOURS))
    if _cache_hit:
        emit("prices", 0, len(tickers), "Loading prices from cache...")
    else:
        emit("prices", 0, len(tickers), "Downloading price data (~30s, please wait)...")
    price_data = get_price_data(all_symbols)
    emit("prices", len(tickers), len(tickers), "Price data ready")

    spy_tech = compute_technicals(price_data.get("SPY"))
    spy_mom_1m = spy_tech["mom_1m_raw"] if spy_tech else 0.0
    spy_mom_3m = spy_tech["mom_3m_raw"] if spy_tech else 0.0

    sector_mom: dict[str, float] = {}
    for sector, etf in SECTOR_ETFS.items():
        t = compute_technicals(price_data.get(etf))
        sector_mom[sector] = t["mom_1m_raw"] if t else 0.0

    emit("scoring", 0, len(tickers), "Scoring candidates (pass 1)...")
    pass1_candidates: list[dict] = []
    for i, ticker in enumerate(tickers):
        if i % 100 == 0 and i > 0:
            emit("scoring", i, len(tickers), f"Scoring... {i}/{len(tickers)}")

        tech = compute_technicals(price_data.get(ticker))
        if tech is None:
            continue

        info = metadata[ticker]
        sector = info.get("sector", "")
        mom_1m = tech["mom_1m_raw"] - spy_mom_1m
        mom_3m = tech["mom_3m_raw"] - spy_mom_3m

        score, breakdown = _score_pass1(tech, mom_1m, mom_3m, sector_mom.get(sector, 0.0))

        if score >= 30 and tech["above_sma20"]:
            pass1_candidates.append({
                "ticker": ticker,
                "company_name": info.get("company_name", ticker),
                "sector": sector,
                **tech,
                "mom_1m": round(mom_1m, 2),
                "mom_3m": round(mom_3m, 2),
                "score": score,
                "score_breakdown": breakdown,
                "earnings_date": None,
            })

    pass1_candidates.sort(key=lambda x: x["score"], reverse=True)
    top_50 = pass1_candidates[:50]
    emit("scoring", len(tickers), len(tickers), f"Pass 1 complete — {len(top_50)} candidates")
    logger.info("Pass 1: %d pre-filtered candidates, taking top %d", len(pass1_candidates), len(top_50))

    # ── Pass 2: fetch earnings, re-score ─────────────────────────────────────
    top_50_tickers = [c["ticker"] for c in top_50]
    emit("earnings", 0, len(top_50_tickers), "Checking earnings for top candidates...")
    earnings = get_earnings_calendar(top_50_tickers, days_ahead=30)
    emit("earnings", len(top_50_tickers), len(top_50_tickers), "Earnings data ready")

    for c in top_50:
        c["earnings_date"] = earnings.get(c["ticker"])
        score, breakdown = _score_pass2(c)
        c["score"] = score
        c["score_breakdown"] = breakdown

    # Final filter and sort
    final = [
        c for c in top_50
        if c["score"] >= 40 and c["above_sma20"] and c["above_sma50"]
    ]
    final.sort(key=lambda x: x["score"], reverse=True)
    top_20 = final[:20]
    if not top_20:
        logger.warning(
            "Pass 2: 0 candidates passed final filter (score>=40 AND above_sma20 AND above_sma50). "
            "Market conditions may not meet setup criteria — try again tomorrow."
        )
    else:
        logger.info("Pass 2: %d final candidates after filter", len(top_20))

    for c in top_20:
        c.update(_calc_targets(c))
        c["price"] = round(c["price"], 2)
        c["sma20"] = round(c["sma20"], 2)
        c["sma50"] = round(c["sma50"], 2) if c["sma50"] else None
        c["rsi14"] = round(c["rsi14"], 1)
        c["atr14"] = round(c["atr14"], 2)
        c["volume_ratio"] = round(c["volume_ratio"], 2)

    elapsed = round(time.time() - t_scan_start, 1)
    logger.info("Scan complete: %d candidates | %.1fs total", len(top_20), elapsed)
    return top_20


# ── Scoring helpers ───────────────────────────────────────────────────────────

def _score_pass1(tech: dict, mom_1m: float, mom_3m: float, sector_mom_1m: float) -> tuple[int, dict]:
    b: dict[str, int] = {}

    # Factor 1: Technical Setup (25 pts)
    signals = sum([tech["above_sma20"], tech["above_sma50"], tech["rsi_in_range"]])
    b["technical"] = 25 if signals == 3 else (12 if signals == 2 else 0)

    # Factor 3: Momentum 1M vs SPY (20 pts)
    b["momentum_1m"] = 20 if mom_1m > 3 else (10 if mom_1m > 1 else 0)

    # Factor 4: Momentum 3M vs SPY (15 pts)
    b["momentum_3m"] = 15 if mom_3m > 5 else (8 if mom_3m > 2 else 0)

    # Factor 5: Volume Signal (10 pts)
    vr = tech["volume_ratio"]
    b["volume"] = 10 if vr > 1.5 else (5 if vr >= 1.2 else 0)

    # Factor 6: Sector Momentum (5 pts)
    b["sector"] = 5 if sector_mom_1m > 0 else 0

    return sum(b.values()), b


def _score_pass2(candidate: dict) -> tuple[int, dict]:
    # Carry forward pass-1 scores for factors 1,3,4,5,6 — only add factor 2 (earnings)
    b = dict(candidate["score_breakdown"])

    ed = candidate.get("earnings_date")
    if ed:
        days = (date.fromisoformat(ed) - date.today()).days
        b["earnings"] = 25 if days <= 7 else (18 if days <= 14 else (10 if days <= 30 else 0))
    else:
        b["earnings"] = 0

    return sum(b.values()), b


def _calc_targets(c: dict) -> dict:
    price = c["price"]
    atr = c["atr14"]
    if atr <= 0:
        return {}
    target = round(price + 1.5 * atr, 2)
    stop = round(price - 1.0 * atr, 2)
    entry_low = round(price - 0.3 * atr, 2)
    entry_high = round(price + 0.3 * atr, 2)
    upside = target - price
    downside = price - stop
    rr = round(upside / downside, 2) if downside > 0 else 0.0
    expected_return = round((upside / price) * 100, 2) if price > 0 else 0.0
    return {
        "target_price": target,
        "stop_loss": stop,
        "entry_low": entry_low,
        "entry_high": entry_high,
        "risk_reward_ratio": rr,
        "expected_return_pct": expected_return,
    }
