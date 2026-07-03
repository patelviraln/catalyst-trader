import asyncio
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from sse_starlette.sse import EventSourceResponse

from ai_ranker import rank_with_ai
from cache_manager import (
    list_scan_history,
    load_latest_scan,
    load_scan,
    purge_old_scans,
    save_scan,
)
from config import settings
from data_fetcher import get_price_data
from performance import aggregate_performance, simulate_benchmark, simulate_trade
from scanner import run_scan

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("catalyst")

app = FastAPI(title="Catalyst Scanner", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── In-memory state ──────────────────────────────────────────────────────────
_latest_scan: dict | None = None
_scan_running: bool = False
# Single-worker executor keeps scans serialised at the OS thread level too
_scan_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="catalyst-scan")
# Separate executor for /performance so a running scan doesn't block lookback fetches
_perf_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="catalyst-perf")


@app.on_event("startup")
async def _startup() -> None:
    global _latest_scan
    _latest_scan = load_latest_scan()
    if _latest_scan:
        picks = len(_latest_scan.get("picks", []))
        scanned_at = _latest_scan.get("scanned_at", "unknown")
        logger.info("Loaded last scan from disk (%d picks, scanned_at=%s)", picks, scanned_at)
    else:
        logger.info("No previous scan found on disk — run a scan to populate")
    logger.info(
        "Catalyst Scanner ready | model=%s | cache=%s",
        settings.SCANNER_MODEL,
        settings.CACHE_DIR,
    )


# ── Health & config ───────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.get("/config")
async def get_config():
    return {
        "model": settings.SCANNER_MODEL,
        "price_cache_ttl_hours": settings.PRICE_CACHE_TTL_HOURS,
        "earnings_cache_ttl_hours": settings.EARNINGS_CACHE_TTL_HOURS,
        "scan_history_keep_days": settings.SCAN_HISTORY_KEEP_DAYS,
    }


# ── SSE scan stream ───────────────────────────────────────────────────────────

@app.get("/scan/stream")
async def scan_stream(request: Request):
    global _scan_running, _latest_scan

    if _scan_running:
        raise HTTPException(status_code=409, detail="Scan already in progress")

    _scan_running = True

    async def _generate():
        global _scan_running, _latest_scan
        t_start = time.time()
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        loop = asyncio.get_running_loop()

        def _on_progress(stage: str, current: int, total: int, message: str) -> None:
            asyncio.run_coroutine_threadsafe(
                queue.put({
                    "event": "progress",
                    "data": json.dumps({
                        "stage": stage,
                        "current": current,
                        "total": total,
                        "message": message,
                    }),
                }),
                loop,
            )

        try:
            scan_future = loop.run_in_executor(
                _scan_executor,
                lambda: run_scan(progress_callback=_on_progress),
            )

            # Drain the queue while the scan thread runs
            while not scan_future.done():
                if await request.is_disconnected():
                    logger.info("Client disconnected during scan")
                    return
                try:
                    yield await asyncio.wait_for(queue.get(), timeout=0.3)
                except asyncio.TimeoutError:
                    pass

            # Drain any remaining progress events posted just before done()
            while not queue.empty():
                yield queue.get_nowait()

            candidates = scan_future.result()  # re-raises if run_scan raised

            # Emit AI ranking progress then run it
            yield {
                "event": "progress",
                "data": json.dumps({
                    "stage": "ai_ranking",
                    "current": 0,
                    "total": 1,
                    "message": f"AI analysing top {len(candidates)} candidates...",
                }),
            }

            # Run AI in executor; send SSE keepalive comments every 15s so the
            # client connection doesn't time out during a slow model response.
            ai_future = loop.run_in_executor(None, lambda: rank_with_ai(candidates))
            ai_deadline = loop.time() + 90.0
            try:
                while not ai_future.done():
                    remaining = ai_deadline - loop.time()
                    if remaining <= 0:
                        ai_future.cancel()
                        raise asyncio.TimeoutError
                    wait = min(15.0, remaining)
                    await asyncio.sleep(wait)
                    if not ai_future.done():
                        yield {"event": "ping", "data": ""}  # keepalive comment
                ai_result = await ai_future
            except asyncio.TimeoutError:
                logger.warning("AI ranking timed out — falling back to score-based top 5")
                from ai_ranker import _fallback_top5
                ai_result = _fallback_top5(candidates)

            scan_duration = round(time.time() - t_start, 1)
            final = {
                **ai_result,
                "scanned_at": datetime.now(timezone.utc).isoformat(),
                "scan_duration_seconds": scan_duration,
            }

            save_scan(final)
            purge_old_scans(settings.SCAN_HISTORY_KEEP_DAYS)
            _latest_scan = final

            logger.info(
                "Scan complete — %d picks | %.1fs | ai_enriched=%s",
                len(final.get("picks", [])),
                scan_duration,
                final["picks"][0].get("ai_enriched") if final.get("picks") else False,
            )

            yield {
                "event": "complete",
                "data": json.dumps(final, default=str),
            }

        except Exception as exc:
            logger.error("Scan failed: %s", exc, exc_info=True)
            yield {
                "event": "error",
                "data": json.dumps({"error": type(exc).__name__, "detail": str(exc)}),
            }
        finally:
            _scan_running = False

    return EventSourceResponse(_generate())


# ── Cached & history ──────────────────────────────────────────────────────────

@app.get("/scan/cached")
async def scan_cached():
    if _latest_scan is None:
        raise HTTPException(status_code=404, detail="No scan available yet")
    return _latest_scan


@app.get("/scan/history")
async def scan_history():
    return list_scan_history()


@app.get("/scan/history/{filename}")
async def scan_history_file(filename: str):
    data = load_scan(filename)
    if data is None:
        raise HTTPException(status_code=404, detail="Scan file not found")
    return data


# ── Performance look-back ─────────────────────────────────────────────────────

@app.get("/performance")
async def performance_lookback(weeks: int = Query(default=4, ge=1, le=4)):
    """
    Evaluate how past scan picks would have performed if traded.

    For each pick in every scan from the last `weeks` weeks:
    - Simulate entry fill (realistic: waits for price to enter entry_low-entry_high zone)
    - Simulate exit (target hit = win, stop hit = loss, 30d elapsed = open)
    - Aggregate results across all scans
    """
    t_start = time.time()
    evaluated_at = datetime.now(timezone.utc).isoformat()
    cutoff_dt = datetime.now(timezone.utc) - timedelta(weeks=weeks)

    # Load all scan files within the time window
    all_history = list_scan_history()
    scans_in_window = []
    for meta in all_history:
        try:
            scanned_at_str = meta.get("scanned_at", "")
            if not scanned_at_str:
                continue
            scanned_dt = datetime.fromisoformat(scanned_at_str.replace("Z", "+00:00"))
            if scanned_dt >= cutoff_dt:
                data = load_scan(meta["filename"])
                if data and data.get("picks"):
                    scans_in_window.append({
                        "filename": meta["filename"],
                        "scanned_at": scanned_at_str,
                        "data": data,
                    })
        except Exception as exc:
            logger.warning("Skipping scan file %s: %s", meta.get("filename"), exc)

    if not scans_in_window:
        return {
            "weeks_requested": weeks,
            "evaluated_at": evaluated_at,
            "scans_in_window": 0,
            "aggregate": aggregate_performance([]),
            "per_scan": [],
        }

    # Collect all unique tickers across all scans for a single batched price fetch.
    # SPY is included for the buy-and-hold benchmark comparison.
    all_tickers: set[str] = {"SPY"}
    for scan in scans_in_window:
        for pick in scan["data"].get("picks", []):
            if pick.get("ticker"):
                all_tickers.add(pick["ticker"])

    logger.info(
        "Performance: evaluating %d scans, %d unique tickers (last %d weeks)",
        len(scans_in_window), len(all_tickers), weeks,
    )

    # Fetch price history in thread executor (blocking I/O)
    loop = asyncio.get_running_loop()
    try:
        price_data = await loop.run_in_executor(
            _perf_executor,
            lambda: get_price_data(list(all_tickers), period="3mo"),
        )
    except Exception as exc:
        logger.error("Performance: price fetch failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"Could not fetch price data: {exc}")

    # Simulate each pick
    flat_simulations: list[dict] = []
    per_scan_results: list[dict] = []

    for scan in scans_in_window:
        scanned_at_str = scan["scanned_at"]
        try:
            scan_date = datetime.fromisoformat(scanned_at_str.replace("Z", "+00:00"))
        except Exception:
            scan_date = datetime.now(timezone.utc)

        picks_with_sim: list[dict] = []
        for pick in scan["data"].get("picks", []):
            ticker = pick.get("ticker", "")
            df = price_data.get(ticker)
            try:
                sim = simulate_trade(pick, scan_date, df)
            except Exception as exc:
                logger.warning("Simulation failed for %s in %s: %s", ticker, scan["filename"], exc)
                sim = {
                    "status": "no_data",
                    "entry_date": None, "entry_price": None,
                    "exit_date": None, "exit_price": None,
                    "realised_return_pct": None, "realised_pnl_usd": None,
                    "days_held": None, "hit_target": False, "hit_stop": False,
                }

            enriched_pick = {**pick, "simulation": sim}
            picks_with_sim.append(enriched_pick)
            flat_simulations.append({
                **pick,
                "scan_date": scanned_at_str,
                "simulation": sim,
            })

        spy_benchmark = simulate_benchmark(scan_date, price_data.get("SPY"))

        per_scan_results.append({
            "filename": scan["filename"],
            "scanned_at": scanned_at_str,
            "picks": picks_with_sim,
            "spy_benchmark": spy_benchmark,
        })

    aggregate = aggregate_performance(flat_simulations)

    # Aggregate SPY benchmark: same capital deployed per scan, buy-and-hold SPY
    spy_results = [s["spy_benchmark"] for s in per_scan_results if s["spy_benchmark"]]
    if spy_results:
        spy_total_pnl = round(sum(b["pnl_usd"] for b in spy_results), 2)
        spy_avg_return = round(sum(b["return_pct"] for b in spy_results) / len(spy_results), 2)
        aggregate["spy_benchmark"] = {
            "total_pnl_usd": spy_total_pnl,
            "avg_return_pct": spy_avg_return,
            "scans_compared": len(spy_results),
            "strategy_outperformance_usd": round(aggregate["total_pnl_usd"] - spy_total_pnl, 2),
        }
    else:
        aggregate["spy_benchmark"] = None
    duration = round(time.time() - t_start, 2)

    logger.info(
        "Performance evaluated: %d picks | win_rate=%.0f%% | total_pnl=$%.2f | %.2fs",
        aggregate["total_picks"],
        aggregate["win_rate"] * 100,
        aggregate["total_pnl_usd"],
        duration,
    )

    return {
        "weeks_requested": weeks,
        "evaluated_at": evaluated_at,
        "scans_in_window": len(scans_in_window),
        "evaluation_seconds": duration,
        "aggregate": aggregate,
        "per_scan": per_scan_results,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
