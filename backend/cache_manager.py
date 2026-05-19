import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from config import settings

logger = logging.getLogger("catalyst.cache")

CACHE_DIR = Path(settings.CACHE_DIR)
SCANS_DIR = CACHE_DIR / "scans"


def _ensure_dirs() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    SCANS_DIR.mkdir(parents=True, exist_ok=True)


def _cache_path(key: str) -> Path:
    safe = key.replace("/", "_").replace("\\", "_")
    return CACHE_DIR / f"{safe}.json"


def get_cached(key: str, ttl_hours: int) -> dict | None:
    path = _cache_path(key)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        fetched_at = datetime.fromisoformat(data["fetched_at"])
        age_hours = (datetime.now(timezone.utc) - fetched_at).total_seconds() / 3600
        if age_hours > ttl_hours:
            logger.info("Cache expired for %s (age %.1fh > %dh TTL)", key, age_hours, ttl_hours)
            return None
        logger.info("Cache hit for %s (age %.1fh)", key, age_hours)
        return data
    except Exception as exc:
        logger.warning("Cache read failed for %s: %s", key, exc)
        return None


def set_cached(key: str, data: dict) -> None:
    _ensure_dirs()
    path = _cache_path(key)
    payload = {"fetched_at": datetime.now(timezone.utc).isoformat(), **data}
    path.write_text(json.dumps(payload, default=str), encoding="utf-8")
    logger.info("Cached %s", key)


def save_scan(result: dict) -> str:
    """Write a completed scan result to scans/ and return the filename."""
    _ensure_dirs()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"scan_{ts}.json"
    path = SCANS_DIR / filename
    path.write_text(json.dumps(result, default=str), encoding="utf-8")
    logger.info("Scan saved: %s", filename)
    return filename


def purge_old_scans(keep_days: int = 7) -> None:
    _ensure_dirs()
    cutoff = datetime.now().timestamp() - keep_days * 86400
    removed = 0
    for f in SCANS_DIR.glob("scan_*.json"):
        if f.stat().st_mtime < cutoff:
            f.unlink()
            removed += 1
    if removed:
        logger.info("Purged %d scan(s) older than %d days", removed, keep_days)


def list_scan_history() -> list[dict]:
    _ensure_dirs()
    results = []
    for f in sorted(SCANS_DIR.glob("scan_*.json"), reverse=True):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            top_pick = data.get("picks", [{}])[0].get("ticker", "—") if data.get("picks") else "—"
            results.append({
                "filename": f.name,
                "scanned_at": data.get("scanned_at", ""),
                "top_pick_ticker": top_pick,
                "scan_duration_seconds": data.get("scan_duration_seconds"),
            })
        except Exception as exc:
            logger.warning("Could not read scan file %s: %s", f.name, exc)
    return results


def load_scan(filename: str) -> dict | None:
    path = SCANS_DIR / Path(filename).name  # prevent path traversal
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Could not load scan %s: %s", filename, exc)
        return None


def load_latest_scan() -> dict | None:
    _ensure_dirs()
    files = sorted(SCANS_DIR.glob("scan_*.json"), reverse=True)
    if not files:
        return None
    return load_scan(files[0].name)
