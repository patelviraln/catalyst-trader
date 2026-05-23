"""
Unit tests for backend/scanner.py — focuses on the private scoring helpers
which contain the entire scoring model. The full run_scan() is integration-
tested separately (it requires yfinance + Wikipedia network access).

Tests verify that the breakdown dict and total score match the documented
scoring table in architecture.md.

Run: cd backend && python -m pytest tests/test_scanner.py -v
"""

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from scanner import _calc_targets, _score_pass1, _score_pass2


# ── Helpers ──────────────────────────────────────────────────────────────────

def make_tech(
    above_sma20=True, above_sma50=True, rsi_in_range=True,
    volume_ratio=1.6, mom_1m_raw=5.0, mom_3m_raw=10.0,
    price=100.0, atr14=2.0,
):
    """Build a technicals dict matching what compute_technicals() returns."""
    return {
        "price": price,
        "sma20": price * 0.97,
        "sma50": price * 0.94,
        "rsi14": 55.0 if rsi_in_range else 70.0,
        "above_sma20": above_sma20,
        "above_sma50": above_sma50,
        "rsi_in_range": rsi_in_range,
        "mom_1m_raw": mom_1m_raw,
        "mom_3m_raw": mom_3m_raw,
        "volume_ratio": volume_ratio,
        "atr14": atr14,
    }


# ── Pass-1 scoring ────────────────────────────────────────────────────────────

class TestScorePass1:

    def test_perfect_score(self):
        """All signals positive: 25+20+15+10+5 = 75 (max pass-1)."""
        tech = make_tech()
        score, b = _score_pass1(tech, mom_1m=5.0, mom_3m=10.0, sector_mom_1m=2.0)
        assert b["technical"] == 25      # 3/3 signals
        assert b["momentum_1m"] == 20    # >3
        assert b["momentum_3m"] == 15    # >5
        assert b["volume"] == 10         # >1.5
        assert b["sector"] == 5          # positive
        assert score == 75

    def test_technical_partial(self):
        """2 out of 3 technical signals → 12 points."""
        tech = make_tech(rsi_in_range=False)
        score, b = _score_pass1(tech, mom_1m=0.0, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["technical"] == 12

    def test_technical_one_signal(self):
        """1 out of 3 → 0 points (only 3/3 or 2/3 score)."""
        tech = make_tech(above_sma50=False, rsi_in_range=False)
        score, b = _score_pass1(tech, mom_1m=0.0, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["technical"] == 0

    def test_momentum_1m_tiers(self):
        """1M momentum: >3% = 20, 1-3% = 10, ≤1% = 0."""
        tech = make_tech()
        # >3% → 20
        _, b = _score_pass1(tech, mom_1m=3.5, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["momentum_1m"] == 20
        # 1-3% → 10
        _, b = _score_pass1(tech, mom_1m=2.0, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["momentum_1m"] == 10
        # =1% → 0 (strict >1)
        _, b = _score_pass1(tech, mom_1m=1.0, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["momentum_1m"] == 0
        # negative → 0
        _, b = _score_pass1(tech, mom_1m=-2.0, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["momentum_1m"] == 0

    def test_momentum_3m_tiers(self):
        """3M momentum: >5% = 15, 2-5% = 8, ≤2% = 0."""
        tech = make_tech()
        _, b = _score_pass1(tech, mom_1m=0.0, mom_3m=6.0, sector_mom_1m=0.0)
        assert b["momentum_3m"] == 15
        _, b = _score_pass1(tech, mom_1m=0.0, mom_3m=3.0, sector_mom_1m=0.0)
        assert b["momentum_3m"] == 8
        _, b = _score_pass1(tech, mom_1m=0.0, mom_3m=2.0, sector_mom_1m=0.0)
        assert b["momentum_3m"] == 0

    def test_volume_tiers(self):
        """Volume ratio: >1.5 = 10, 1.2-1.5 = 5, <1.2 = 0."""
        # >1.5 → 10
        tech = make_tech(volume_ratio=2.0)
        _, b = _score_pass1(tech, mom_1m=0.0, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["volume"] == 10
        # 1.2-1.5 → 5
        tech = make_tech(volume_ratio=1.3)
        _, b = _score_pass1(tech, mom_1m=0.0, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["volume"] == 5
        # <1.2 → 0
        tech = make_tech(volume_ratio=1.0)
        _, b = _score_pass1(tech, mom_1m=0.0, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["volume"] == 0

    def test_sector_momentum(self):
        """Sector ETF positive 1M = 5, zero or negative = 0."""
        tech = make_tech()
        _, b = _score_pass1(tech, mom_1m=0.0, mom_3m=0.0, sector_mom_1m=1.5)
        assert b["sector"] == 5
        _, b = _score_pass1(tech, mom_1m=0.0, mom_3m=0.0, sector_mom_1m=0.0)
        assert b["sector"] == 0
        _, b = _score_pass1(tech, mom_1m=0.0, mom_3m=0.0, sector_mom_1m=-2.0)
        assert b["sector"] == 0

    def test_zero_score(self):
        """All signals negative → 0 total."""
        tech = make_tech(
            above_sma20=False, above_sma50=False, rsi_in_range=False,
            volume_ratio=0.5,
        )
        score, _ = _score_pass1(tech, mom_1m=-5.0, mom_3m=-10.0, sector_mom_1m=-2.0)
        assert score == 0


# ── Pass-2 scoring (adds earnings catalyst factor) ────────────────────────────

class TestScorePass2:

    def _candidate(self, earnings_date=None, base_breakdown=None):
        return {
            "score_breakdown": base_breakdown or {
                "technical": 25, "momentum_1m": 20, "momentum_3m": 15,
                "volume": 10, "sector": 5,
            },
            "earnings_date": earnings_date,
        }

    def test_no_earnings(self):
        c = self._candidate(earnings_date=None)
        score, b = _score_pass2(c)
        assert b["earnings"] == 0
        assert score == 75  # carried-forward pass-1 only

    def test_earnings_within_7_days(self):
        ed = (date.today() + timedelta(days=5)).isoformat()
        c = self._candidate(earnings_date=ed)
        score, b = _score_pass2(c)
        assert b["earnings"] == 25
        assert score == 100  # max possible

    def test_earnings_within_14_days(self):
        ed = (date.today() + timedelta(days=10)).isoformat()
        score, b = _score_pass2(self._candidate(earnings_date=ed))
        assert b["earnings"] == 18

    def test_earnings_within_30_days(self):
        ed = (date.today() + timedelta(days=25)).isoformat()
        score, b = _score_pass2(self._candidate(earnings_date=ed))
        assert b["earnings"] == 10

    def test_earnings_boundary_exactly_7_days(self):
        """Boundary: <= 7 should still hit the top tier."""
        ed = (date.today() + timedelta(days=7)).isoformat()
        _, b = _score_pass2(self._candidate(earnings_date=ed))
        assert b["earnings"] == 25

    def test_pass2_preserves_pass1_breakdown(self):
        base = {"technical": 12, "momentum_1m": 10, "momentum_3m": 0,
                "volume": 5, "sector": 0}
        c = self._candidate(earnings_date=None, base_breakdown=base)
        score, b = _score_pass2(c)
        assert b["technical"] == 12
        assert b["momentum_1m"] == 10
        assert b["volume"] == 5
        # Original dict should not be mutated
        assert "earnings" not in base


# ── Mechanical target calculation ─────────────────────────────────────────────

class TestCalcTargets:

    def test_target_above_price_by_15_atr(self):
        c = {"price": 100.0, "atr14": 2.0}
        t = _calc_targets(c)
        assert t["target_price"] == 103.0   # 100 + 1.5*2
        assert t["stop_loss"] == 98.0       # 100 - 1.0*2
        assert t["entry_low"] == 99.4       # 100 - 0.3*2
        assert t["entry_high"] == 100.6     # 100 + 0.3*2

    def test_risk_reward_ratio(self):
        """R/R = upside / downside = (1.5*atr) / (1.0*atr) = 1.5."""
        c = {"price": 100.0, "atr14": 2.0}
        t = _calc_targets(c)
        assert t["risk_reward_ratio"] == 1.5

    def test_expected_return_pct(self):
        c = {"price": 100.0, "atr14": 2.0}
        t = _calc_targets(c)
        # Upside = 3, return = 3% of 100
        assert t["expected_return_pct"] == 3.0

    def test_zero_atr_returns_empty(self):
        """ATR can be 0 for low-volatility stocks — skip target calc."""
        c = {"price": 100.0, "atr14": 0.0}
        t = _calc_targets(c)
        assert t == {}

    def test_negative_atr_returns_empty(self):
        c = {"price": 100.0, "atr14": -1.0}
        t = _calc_targets(c)
        assert t == {}

    def test_high_atr_stock(self):
        """High-volatility stock (ATR=10 on $50 stock)."""
        c = {"price": 50.0, "atr14": 10.0}
        t = _calc_targets(c)
        assert t["target_price"] == 65.0    # 50 + 15
        assert t["stop_loss"] == 40.0       # 50 - 10
        assert t["expected_return_pct"] == 30.0
