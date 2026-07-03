"""
Trade simulation for look-back performance review.

Given a pick from a past scan and OHLC price history, simulate whether the
trade would have filled (price entered the entry zone) and what the outcome
would have been (win / loss / open / no_fill / no_data).

No I/O here — all functions are pure transforms over data passed in.
"""

import logging
from datetime import datetime, timedelta, timezone

import pandas as pd

logger = logging.getLogger("catalyst.performance")

_PORTFOLIO_SIZE = 5000.0
_DEFAULT_HOLD_DAYS = 30


def simulate_benchmark(
    scan_date: datetime,
    spy_history: pd.DataFrame,
    hold_days: int = _DEFAULT_HOLD_DAYS,
) -> dict | None:
    """
    Buy-and-hold SPY comparison for one scan: invest the full portfolio in SPY
    at the first close after scan_date, sell at min(scan_date + hold_days, today).

    Returns {entry_date, entry_price, exit_date, exit_price, return_pct, pnl_usd}
    or None if SPY data is unavailable for the window.
    """
    if spy_history is None or spy_history.empty:
        return None

    df = spy_history.copy()
    if hasattr(df.index, "tz") and df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    df.index = pd.to_datetime(df.index)

    scan_dt = pd.Timestamp(scan_date.date() if hasattr(scan_date, "date") else scan_date)
    window = df[df.index > scan_dt]
    if window.empty:
        return None

    entry_price = float(window["Close"].iloc[0])
    entry_ts = window.index[0]

    exit_cutoff = scan_dt + timedelta(days=hold_days)
    held = window[window.index <= exit_cutoff]
    exit_row = held.iloc[-1] if not held.empty else window.iloc[-1]
    exit_ts = held.index[-1] if not held.empty else window.index[-1]
    exit_price = float(exit_row["Close"])

    return_pct = ((exit_price - entry_price) / entry_price) * 100.0
    return {
        "entry_date": entry_ts.date().isoformat(),
        "entry_price": round(entry_price, 2),
        "exit_date": exit_ts.date().isoformat(),
        "exit_price": round(exit_price, 2),
        "return_pct": round(return_pct, 2),
        "pnl_usd": round(_PORTFOLIO_SIZE * (return_pct / 100.0), 2),
    }


def simulate_trade(
    pick: dict,
    scan_date: datetime,
    price_history: pd.DataFrame,
    hold_days: int = _DEFAULT_HOLD_DAYS,
) -> dict:
    """
    Simulate a single trade from a past scan pick using realistic fill logic.

    Fill model:
    - Walk forward from scan_date+1. First bar where Low <= entry_high AND
      High >= entry_low → filled at midpoint of entry zone.
    - After fill, walk forward looking for target (High >= target_price) or
      stop (Low <= stop_loss). If both triggered on the same bar, assume stop
      hit first (conservative worst-case).
    - If hold_days elapse without exit: status="open", exit at last close.
    - If price never enters the entry zone: status="no_fill".
    - If price_history is empty / missing: status="no_data".

    Returns a dict with:
        status, entry_date, entry_price, exit_date, exit_price,
        realised_return_pct, realised_pnl_usd, days_held,
        hit_target, hit_stop
    """
    _no = {"entry_date": None, "entry_price": None, "exit_date": None,
           "exit_price": None, "realised_return_pct": None,
           "realised_pnl_usd": None, "days_held": None,
           "hit_target": False, "hit_stop": False}

    if price_history is None or price_history.empty:
        return {"status": "no_data", **_no}

    entry_low = pick.get("entry_low")
    entry_high = pick.get("entry_high")
    target_price = pick.get("target_price")
    stop_loss = pick.get("stop_loss")
    allocation_pct = pick.get("allocation_pct", 20.0)

    if any(v is None for v in [entry_low, entry_high, target_price, stop_loss]):
        return {"status": "no_data", **_no}

    allocation_usd = _PORTFOLIO_SIZE * (allocation_pct / 100.0)

    # Normalise the DataFrame index to timezone-naive dates for comparison
    df = price_history.copy()
    if hasattr(df.index, "tz") and df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    df.index = pd.to_datetime(df.index)

    # Slice: day after scan through end of hold window
    scan_dt = pd.Timestamp(scan_date.date() if hasattr(scan_date, "date") else scan_date)
    window_end = scan_dt + timedelta(days=hold_days + 14)  # +14 for weekends/holidays buffer
    window = df[(df.index > scan_dt) & (df.index <= window_end)]

    if window.empty:
        return {"status": "no_data", **_no}

    # ── Pass 1: find entry fill ───────────────────────────────────────────────
    entry_date = None
    entry_price = None
    trade_day_count = 0

    for ts, row in window.iterrows():
        bar_low = float(row["Low"]) if "Low" in row else None
        bar_high = float(row["High"]) if "High" in row else None
        if bar_low is None or bar_high is None:
            continue

        if bar_low <= entry_high and bar_high >= entry_low:
            entry_date = ts.date().isoformat()
            entry_price = (entry_low + entry_high) / 2.0
            break

        trade_day_count += 1
        if trade_day_count >= hold_days:
            break

    if entry_price is None:
        return {"status": "no_fill", **_no}

    # ── Pass 2: walk forward from entry bar looking for exit ──────────────────
    entry_ts = pd.Timestamp(entry_date)
    post_entry = window[window.index >= entry_ts]

    exit_date = None
    exit_price = None
    hit_target = False
    hit_stop = False
    days_held = 0

    for ts, row in post_entry.iterrows():
        bar_low = float(row["Low"]) if "Low" in row else None
        bar_high = float(row["High"]) if "High" in row else None
        bar_close = float(row["Close"]) if "Close" in row else None
        if bar_low is None or bar_high is None:
            continue

        stop_triggered = bar_low <= stop_loss
        target_triggered = bar_high >= target_price

        if stop_triggered:
            # Conservative: assume stop hit first if both trigger on same bar
            exit_date = ts.date().isoformat()
            exit_price = stop_loss
            hit_stop = True
            days_held = (ts - entry_ts).days
            break

        if target_triggered:
            exit_date = ts.date().isoformat()
            exit_price = target_price
            hit_target = True
            days_held = (ts - entry_ts).days
            break

        days_held = (ts - entry_ts).days
        last_close = bar_close
        last_ts = ts

        if days_held >= hold_days:
            # Hold window expired — close at market
            exit_date = ts.date().isoformat()
            exit_price = bar_close
            break

    if exit_price is None:
        # Position still open (less than hold_days of data available)
        try:
            last_close = float(post_entry["Close"].iloc[-1])
            last_ts = post_entry.index[-1]
            exit_date = last_ts.date().isoformat()
            exit_price = last_close
            days_held = (last_ts - entry_ts).days
        except Exception:
            return {"status": "no_data", **_no}

    status = "win" if hit_target else "loss" if hit_stop else "open"
    realised_return_pct = ((exit_price - entry_price) / entry_price) * 100.0
    realised_pnl_usd = allocation_usd * (realised_return_pct / 100.0)

    return {
        "status": status,
        "entry_date": entry_date,
        "entry_price": round(entry_price, 4),
        "exit_date": exit_date,
        "exit_price": round(exit_price, 4),
        "realised_return_pct": round(realised_return_pct, 2),
        "realised_pnl_usd": round(realised_pnl_usd, 2),
        "days_held": days_held,
        "hit_target": hit_target,
        "hit_stop": hit_stop,
    }


def aggregate_performance(simulations: list[dict]) -> dict:
    """
    Aggregate simulation results across all picks from all scans.

    Each item in simulations must have a "simulation" key (the dict returned by
    simulate_trade) plus "ticker" and "scan_date" for best/worst tracking.
    """
    if not simulations:
        return {
            "total_scans": 0,
            "total_picks": 0,
            "filled_picks": 0,
            "fill_rate": 0.0,
            "wins": 0,
            "losses": 0,
            "open_positions": 0,
            "no_fills": 0,
            "win_rate": 0.0,
            "total_pnl_usd": 0.0,
            "avg_return_pct": 0.0,
            "best_pick": None,
            "worst_pick": None,
        }

    wins = losses = open_pos = no_fills = no_data = 0
    total_pnl = 0.0
    returns = []
    best = worst = None
    scan_dates_seen: set = set()

    for item in simulations:
        sim = item.get("simulation", {})
        status = sim.get("status")
        ticker = item.get("ticker", "?")
        scan_date = item.get("scan_date", "")
        scan_dates_seen.add(scan_date)

        if status == "win":
            wins += 1
        elif status == "loss":
            losses += 1
        elif status == "open":
            open_pos += 1
        elif status == "no_fill":
            no_fills += 1
        else:
            no_data += 1
            continue

        ret = sim.get("realised_return_pct")
        pnl = sim.get("realised_pnl_usd", 0.0)

        if ret is not None and status != "no_fill":
            returns.append(ret)
            total_pnl += pnl or 0.0
            entry = {"ticker": ticker, "scan_date": scan_date, "return_pct": ret}
            if best is None or ret > best["return_pct"]:
                best = entry
            if worst is None or ret < worst["return_pct"]:
                worst = entry

    filled_picks = wins + losses + open_pos
    total_picks = len(simulations)

    return {
        "total_scans": len(scan_dates_seen),
        "total_picks": total_picks,
        "filled_picks": filled_picks,
        "fill_rate": round(filled_picks / total_picks, 4) if total_picks else 0.0,
        "wins": wins,
        "losses": losses,
        "open_positions": open_pos,
        "no_fills": no_fills,
        "win_rate": round(wins / filled_picks, 4) if filled_picks else 0.0,
        "total_pnl_usd": round(total_pnl, 2),
        "avg_return_pct": round(sum(returns) / len(returns), 2) if returns else 0.0,
        "best_pick": best,
        "worst_pick": worst,
    }
