import asyncio
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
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
        queue: asyncio.Queue = asyncio.Queue()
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


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
