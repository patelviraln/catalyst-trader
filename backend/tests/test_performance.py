"""
Unit tests for backend/performance.py

All tests use hand-built pandas DataFrames — no I/O, no network.
Run: cd backend && python -m pytest tests/test_performance.py -v
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

# Allow importing from backend/ directly
sys.path.insert(0, str(Path(__file__).parent.parent))

from performance import aggregate_performance, simulate_benchmark, simulate_trade


# ── Helpers ──────────────────────────────────────────────────────────────────

def make_df(rows: list[dict]) -> pd.DataFrame:
    """
    Build a minimal OHLCV DataFrame indexed by date.
    Each row dict needs: date (str), Open, High, Low, Close, Volume.
    """
    df = pd.DataFrame(rows)
    df["Date"] = pd.to_datetime(df["date"])
    df = df.drop(columns=["date"]).set_index("Date")
    return df


def bar(date: str, open_=100, high=110, low=90, close=100, volume=1_000_000):
    return {"date": date, "Open": open_, "High": high, "Low": low,
            "Close": close, "Volume": volume}


BASE_PICK = {
    "ticker": "TEST",
    "entry_low": 95.0,
    "entry_high": 105.0,
    "target_price": 120.0,
    "stop_loss": 85.0,
    "allocation_pct": 20.0,   # 20% of $5000 = $1000
}

SCAN_DATE = datetime(2026, 1, 2, 12, 0, 0, tzinfo=timezone.utc)


# ── Phase 2 unit tests ────────────────────────────────────────────────────────

class TestSimulateTrade:

    def test_win_simple(self):
        """Entry fills day 1, target hit day 5."""
        df = make_df([
            bar("2026-01-03", high=104, low=96, close=100),   # entry fills (96<=105, 104>=95)
            bar("2026-01-04", high=108, low=100, close=107),
            bar("2026-01-05", high=112, low=105, close=111),
            bar("2026-01-06", high=118, low=110, close=117),
            bar("2026-01-07", high=122, low=115, close=121),  # target=120 hit
        ])
        result = simulate_trade(BASE_PICK, SCAN_DATE, df)

        assert result["status"] == "win"
        assert result["hit_target"] is True
        assert result["hit_stop"] is False
        assert result["entry_date"] == "2026-01-03"
        assert result["entry_price"] == pytest.approx(100.0)  # midpoint of 95+105
        assert result["exit_price"] == pytest.approx(120.0)
        assert result["realised_return_pct"] == pytest.approx(20.0)
        assert result["realised_pnl_usd"] == pytest.approx(200.0)  # $1000 * 20%

    def test_loss_simple(self):
        """Entry fills day 1, stop hit day 3."""
        df = make_df([
            bar("2026-01-03", high=104, low=96, close=100),   # fills
            bar("2026-01-04", high=99,  low=88, close=90),
            bar("2026-01-05", high=87,  low=82, close=84),    # stop=85 hit (Low=82 <= 85)
        ])
        result = simulate_trade(BASE_PICK, SCAN_DATE, df)

        assert result["status"] == "loss"
        assert result["hit_stop"] is True
        assert result["hit_target"] is False
        assert result["exit_price"] == pytest.approx(85.0)
        assert result["realised_return_pct"] == pytest.approx(-15.0)
        assert result["realised_pnl_usd"] == pytest.approx(-150.0)

    def test_no_fill(self):
        """Price never enters the entry zone in 30 days."""
        # All bars above entry_high=105, so Low never <= 105
        # Use pd.date_range to avoid invalid calendar dates
        dates = pd.date_range("2026-01-03", periods=30, freq="D")
        df = make_df([
            bar(d.strftime("%Y-%m-%d"), high=130, low=110, close=120)
            for d in dates
        ])
        result = simulate_trade(BASE_PICK, SCAN_DATE, df)

        assert result["status"] == "no_fill"
        assert result["entry_date"] is None
        assert result["realised_return_pct"] is None
        assert result["realised_pnl_usd"] is None

    def test_open_position(self):
        """Entry fills, but neither target nor stop hit within hold window — closes at last price."""
        df = make_df([
            bar("2026-01-03", high=104, low=96,  close=100),  # fills
            bar("2026-01-04", high=110, low=100, close=108),
            bar("2026-01-05", high=112, low=104, close=110),  # stays between 85 and 120
        ])
        result = simulate_trade(BASE_PICK, SCAN_DATE, df, hold_days=30)

        assert result["status"] == "open"
        assert result["hit_target"] is False
        assert result["hit_stop"] is False
        assert result["exit_price"] == pytest.approx(110.0)  # last close
        assert result["realised_return_pct"] == pytest.approx(10.0)

    def test_same_bar_target_and_stop(self):
        """Both target and stop triggered on same bar → stop wins (conservative)."""
        df = make_df([
            bar("2026-01-03", high=104, low=96,  close=100),          # fills
            bar("2026-01-04", high=125, low=80,  close=90),           # High>=120 AND Low<=85
        ])
        result = simulate_trade(BASE_PICK, SCAN_DATE, df)

        assert result["status"] == "loss"
        assert result["hit_stop"] is True
        assert result["exit_price"] == pytest.approx(85.0)

    def test_no_data_empty_df(self):
        """Empty DataFrame returns no_data."""
        df = pd.DataFrame()
        result = simulate_trade(BASE_PICK, SCAN_DATE, df)

        assert result["status"] == "no_data"
        assert result["entry_date"] is None

    def test_no_data_none_df(self):
        """None DataFrame returns no_data."""
        result = simulate_trade(BASE_PICK, SCAN_DATE, None)
        assert result["status"] == "no_data"

    def test_missing_pick_fields(self):
        """Pick missing required fields returns no_data."""
        incomplete = {"ticker": "TEST", "allocation_pct": 20.0}  # no entry/target/stop
        df = make_df([bar("2026-01-03")])
        result = simulate_trade(incomplete, SCAN_DATE, df)
        assert result["status"] == "no_data"


class TestAggregatePerformance:

    def _sim(self, status, ret_pct, pnl):
        return {
            "status": status,
            "realised_return_pct": ret_pct,
            "realised_pnl_usd": pnl,
        }

    def _item(self, ticker, scan_date, status, ret_pct=None, pnl=None):
        return {
            "ticker": ticker,
            "scan_date": scan_date,
            "simulation": self._sim(status, ret_pct, pnl),
        }

    def test_aggregate_empty(self):
        result = aggregate_performance([])
        assert result["total_picks"] == 0
        assert result["filled_picks"] == 0
        assert result["win_rate"] == 0.0
        assert result["total_pnl_usd"] == 0.0
        assert result["best_pick"] is None
        assert result["worst_pick"] is None

    def test_aggregate_mixed(self):
        """2 wins, 1 loss, 1 open, 1 no_fill."""
        items = [
            self._item("AAPL", "2026-01-10", "win",     ret_pct=8.0,  pnl=80.0),
            self._item("MSFT", "2026-01-10", "win",     ret_pct=5.0,  pnl=50.0),
            self._item("NVDA", "2026-01-10", "loss",    ret_pct=-3.0, pnl=-30.0),
            self._item("AMZN", "2026-01-10", "open",    ret_pct=2.0,  pnl=20.0),
            self._item("TSLA", "2026-01-10", "no_fill", ret_pct=None, pnl=None),
        ]
        result = aggregate_performance(items)

        assert result["total_picks"] == 5
        assert result["filled_picks"] == 4      # win+loss+open (no_fill excluded from filled)
        assert result["no_fills"] == 1
        assert result["wins"] == 2
        assert result["losses"] == 1
        assert result["open_positions"] == 1
        assert result["win_rate"] == pytest.approx(2 / 4)
        assert result["fill_rate"] == pytest.approx(4 / 5)
        # total_pnl: wins+loss+open = 80+50-30+20 = 120
        assert result["total_pnl_usd"] == pytest.approx(120.0)
        assert result["best_pick"]["ticker"] == "AAPL"
        assert result["worst_pick"]["ticker"] == "NVDA"

    def test_aggregate_all_no_fill(self):
        """All no_fill — win_rate and pnl should be 0, no crash."""
        items = [
            self._item("AAPL", "2026-01-10", "no_fill"),
            self._item("MSFT", "2026-01-10", "no_fill"),
        ]
        result = aggregate_performance(items)
        assert result["filled_picks"] == 0
        assert result["win_rate"] == 0.0
        assert result["total_pnl_usd"] == 0.0
        assert result["best_pick"] is None

    def test_aggregate_counts_unique_scans(self):
        """total_scans should count distinct scan_date values."""
        items = [
            self._item("AAPL", "2026-01-10", "win", 5.0, 50.0),
            self._item("MSFT", "2026-01-10", "win", 3.0, 30.0),   # same scan date
            self._item("NVDA", "2026-01-17", "loss", -2.0, -20.0), # different scan
        ]
        result = aggregate_performance(items)
        assert result["total_scans"] == 2


class TestSimulateBenchmark:

    def test_basic_buy_hold(self):
        """Buy at first close after scan, sell at last close within hold window."""
        df = make_df([
            bar("2026-01-03", close=500.0),
            bar("2026-01-10", close=510.0),
            bar("2026-01-30", close=525.0),
        ])
        result = simulate_benchmark(SCAN_DATE, df)

        assert result["entry_date"] == "2026-01-03"
        assert result["entry_price"] == pytest.approx(500.0)
        assert result["exit_date"] == "2026-01-30"
        assert result["exit_price"] == pytest.approx(525.0)
        assert result["return_pct"] == pytest.approx(5.0)
        assert result["pnl_usd"] == pytest.approx(250.0)  # $5000 * 5%

    def test_exit_capped_at_hold_window(self):
        """Bars beyond scan_date + hold_days are ignored for the exit."""
        df = make_df([
            bar("2026-01-03", close=500.0),
            bar("2026-01-30", close=520.0),   # inside 30-day window
            bar("2026-03-15", close=600.0),   # outside — must be ignored
        ])
        result = simulate_benchmark(SCAN_DATE, df, hold_days=30)

        assert result["exit_date"] == "2026-01-30"
        assert result["exit_price"] == pytest.approx(520.0)

    def test_negative_return(self):
        df = make_df([
            bar("2026-01-03", close=500.0),
            bar("2026-01-20", close=480.0),
        ])
        result = simulate_benchmark(SCAN_DATE, df)
        assert result["return_pct"] == pytest.approx(-4.0)
        assert result["pnl_usd"] == pytest.approx(-200.0)

    def test_no_data(self):
        assert simulate_benchmark(SCAN_DATE, None) is None
        assert simulate_benchmark(SCAN_DATE, pd.DataFrame()) is None

    def test_no_bars_after_scan(self):
        """All price data predates the scan — no benchmark possible."""
        df = make_df([bar("2025-12-01", close=490.0)])
        assert simulate_benchmark(SCAN_DATE, df) is None
