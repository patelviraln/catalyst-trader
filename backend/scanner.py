"""Two-pass scoring engine: pass 1 on all tickers, pass 2 (earnings) on top 50."""
from typing import Callable


def run_scan(progress_callback: Callable | None = None) -> list[dict]:
    """
    Full scan returning top-20 candidates with scores and mechanical targets.
    progress_callback(stage, current, total, message) is called throughout.
    """
    raise NotImplementedError("Phase 3")
