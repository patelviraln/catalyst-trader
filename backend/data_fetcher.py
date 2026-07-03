import io
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

from cache_manager import get_cached, set_cached
from config import settings

logger = logging.getLogger("catalyst.fetcher")

_FALLBACK_PATH = Path(__file__).parent / "sp500_fallback.json"

SECTOR_ETFS = {
    "Technology": "XLK",
    "Health Care": "XLV",
    "Financials": "XLF",
    "Energy": "XLE",
    "Consumer Discretionary": "XLY",
    "Industrials": "XLI",
    "Communication Services": "XLC",
    "Materials": "XLB",
    "Real Estate": "XLRE",
    "Utilities": "XLU",
    "Consumer Staples": "XLP",
}


# ── Ticker list + metadata ───────────────────────────────────────────────────

def get_sp500_metadata() -> dict[str, dict]:
    """
    Returns dict[ticker -> {company_name, sector}] for all S&P 500 components.
    Scraped from Wikipedia; falls back to sp500_fallback.json (no sector info).
    """
    cache_key = f"sp500_meta_{date.today().isoformat()}"
    cached = get_cached(cache_key, ttl_hours=24)
    if cached:
        return cached["data"]

    try:
        resp = requests.get(
            "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
            timeout=15,
            headers={"User-Agent": "catalyst-scanner/1.0"},
        )
        resp.raise_for_status()
        table = pd.read_html(io.StringIO(resp.text))[0]
        result = {}
        for _, row in table.iterrows():
            ticker = str(row["Symbol"]).replace(".", "-")
            result[ticker] = {
                "company_name": str(row.get("Security", ticker)),
                "sector": str(row.get("GICS Sector", "")),
            }
        logger.info("Fetched metadata for %d tickers from Wikipedia", len(result))
        set_cached(cache_key, {"data": result})
        return result
    except Exception as exc:
        logger.warning("Wikipedia scrape failed (%s) — using fallback list", exc)
        fallback = json.loads(_FALLBACK_PATH.read_text(encoding="utf-8"))
        result = {t: {"company_name": t, "sector": ""} for t in fallback["tickers"]}
        logger.info("Loaded %d tickers from fallback (no sector info)", len(result))
        set_cached(cache_key, {"data": result})
        return result


def get_sp500_tickers() -> list[str]:
    return list(get_sp500_metadata().keys())


# ── Price data ───────────────────────────────────────────────────────────────

def get_price_data(tickers: list[str], period: str = "6mo") -> dict[str, pd.DataFrame]:
    today = date.today().isoformat()
    cache_key = f"prices_{today}"
    cached = get_cached(cache_key, settings.PRICE_CACHE_TTL_HOURS)
    if cached:
        result = _deserialize_price_cache(cached["data"])
        coverage = sum(1 for t in tickers if t in result) / max(len(tickers), 1)
        if coverage >= 0.90:
            return result
        missing = [t for t in tickers if t not in result]
        sample = missing[:5]
        logger.info(
            "Cache coverage %.0f%% < 90%% — re-fetching (%d missing, e.g. %s)",
            coverage * 100, len(missing), sample,
        )

    logger.info("Downloading price data for %d tickers (period=%s)…", len(tickers), period)
    raw = _download_with_retry(tickers, period)
    result = _split_by_ticker(raw, tickers)
    set_cached(cache_key, {"data": _serialize_price_cache(result)})
    return result


def _download_with_retry(tickers: list[str], period: str, attempts: int = 2) -> pd.DataFrame:
    for attempt in range(1, attempts + 1):
        try:
            df = yf.download(
                tickers,
                period=period,
                auto_adjust=True,
                progress=False,
                threads=True,
            )
            if df.empty:
                raise ValueError("yfinance returned empty DataFrame")
            logger.info("Price download succeeded on attempt %d", attempt)
            return df
        except Exception as exc:
            logger.warning("Price download attempt %d failed: %s", attempt, exc)
            if attempt < attempts:
                time.sleep(5)
    raise RuntimeError(
        "Price data unavailable after 2 attempts. "
        "Check your internet connection — yfinance requires access to finance.yahoo.com."
    )


def _split_by_ticker(df: pd.DataFrame, tickers: list[str]) -> dict[str, pd.DataFrame]:
    result: dict[str, pd.DataFrame] = {}
    if isinstance(df.columns, pd.MultiIndex):
        for ticker in tickers:
            try:
                sub = df.xs(ticker, axis=1, level=1).dropna(how="all")
                if not sub.empty:
                    result[ticker] = sub
            except KeyError:
                pass
    else:
        # Single ticker download — columns are OHLCV directly
        if tickers and not df.empty:
            result[tickers[0]] = df.dropna(how="all")
    return result


def _serialize_price_cache(data: dict[str, pd.DataFrame]) -> dict:
    return {ticker: df.reset_index().to_dict(orient="list") for ticker, df in data.items()}


def _deserialize_price_cache(raw: dict) -> dict[str, pd.DataFrame]:
    result = {}
    for ticker, records in raw.items():
        df = pd.DataFrame(records)
        if "Date" in df.columns:
            df["Date"] = pd.to_datetime(df["Date"])
            df = df.set_index("Date")
        result[ticker] = df
    return result


# ── Technicals ───────────────────────────────────────────────────────────────

def compute_technicals(df: pd.DataFrame) -> dict | None:
    if df is None or len(df) < 20:
        return None

    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    volume = df["Volume"]

    price = float(close.iloc[-1])
    sma20 = float(close.rolling(20).mean().iloc[-1])
    sma50 = float(close.rolling(50).mean().iloc[-1]) if len(df) >= 50 else None

    # RSI-14
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi14 = float(100 - 100 / (1 + rs.iloc[-1]))

    # Momentum vs SPY is computed in the scanner after SPY data is available.
    # Here we store raw returns for later relative calculation.
    mom_1m_raw = float((close.iloc[-1] / close.iloc[-21] - 1) * 100) if len(df) >= 21 else 0.0
    mom_3m_raw = float((close.iloc[-1] / close.iloc[-63] - 1) * 100) if len(df) >= 63 else 0.0

    # Volume ratio: latest vs 20-day average
    vol_avg_20 = float(volume.rolling(20).mean().iloc[-1])
    volume_ratio = float(volume.iloc[-1] / vol_avg_20) if vol_avg_20 > 0 else 0.0

    # ATR-14
    tr = pd.concat([
        high - low,
        (high - close.shift(1)).abs(),
        (low - close.shift(1)).abs(),
    ], axis=1).max(axis=1)
    atr14 = float(tr.rolling(14).mean().iloc[-1])

    above_sma20 = price > sma20
    above_sma50 = (price > sma50) if sma50 is not None else False
    rsi_in_range = 50.0 <= rsi14 <= 65.0

    return {
        "price": price,
        "sma20": sma20,
        "sma50": sma50,
        "rsi14": rsi14,
        "above_sma20": above_sma20,
        "above_sma50": above_sma50,
        "rsi_in_range": rsi_in_range,
        "mom_1m_raw": mom_1m_raw,
        "mom_3m_raw": mom_3m_raw,
        "volume_ratio": volume_ratio,
        "atr14": atr14,
    }


# ── Earnings calendar ────────────────────────────────────────────────────────

def get_earnings_calendar(tickers: list[str], days_ahead: int = 30) -> dict[str, str | None]:
    today = date.today().isoformat()
    cache_key = f"earnings_{today}"
    cached = get_cached(cache_key, settings.EARNINGS_CACHE_TTL_HOURS)
    if cached:
        existing: dict = cached.get("data", {})
        # Only use cache if it covers all requested tickers
        if all(t in existing for t in tickers):
            return existing

    cutoff = date.today() + timedelta(days=days_ahead)

    def _fetch_one(ticker: str) -> tuple[str, str | None]:
        try:
            cal = yf.Ticker(ticker).calendar
            raw_date = None
            if isinstance(cal, dict):
                dates = cal.get("Earnings Date")
                if dates:
                    raw_date = dates[0] if isinstance(dates, list) else dates
            elif hasattr(cal, "empty") and not cal.empty:
                if hasattr(cal, "columns") and "Earnings Date" in cal.columns:
                    raw_date = cal["Earnings Date"].iloc[0]
                elif hasattr(cal, "index") and "Earnings Date" in cal.index:
                    raw_date = cal.loc["Earnings Date"].iloc[0]

            if raw_date is not None:
                ed = pd.Timestamp(raw_date).date()
                return ticker, ed.isoformat() if date.today() <= ed <= cutoff else None
            return ticker, None
        except Exception as exc:
            logger.debug("Earnings fetch failed for %s: %s", ticker, exc)
            return ticker, None

    # Parallel fetch — each yf.Ticker has its own session, safe to run concurrently
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="earnings") as pool:
        result: dict[str, str | None] = dict(pool.map(_fetch_one, tickers))

    set_cached(cache_key, {"data": result})
    return result
