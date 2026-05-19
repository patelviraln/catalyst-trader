"""Data acquisition: tickers, prices, technicals, earnings calendar."""


def get_sp500_tickers() -> list[str]:
    """Scrape S&P 500 tickers from Wikipedia; fall back to sp500_fallback.json."""
    raise NotImplementedError("Phase 2")


def get_price_data(tickers: list[str], period: str = "3mo") -> dict:
    """Batch-download OHLCV data via yfinance. Cached 4 hours."""
    raise NotImplementedError("Phase 2")


def compute_technicals(df) -> dict:
    """Pure computation — no I/O. Returns price, SMAs, RSI, momentum, ATR14."""
    raise NotImplementedError("Phase 2")


def get_earnings_calendar(tickers: list[str], days_ahead: int = 30) -> dict:
    """Per-ticker earnings date lookup. Cached 24 hours. Called for ~50 tickers."""
    raise NotImplementedError("Phase 2")
