import logging
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import settings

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


if __name__ == "__main__":
    import uvicorn

    logger.info("Starting Catalyst Scanner — model: %s", settings.SCANNER_MODEL)
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
