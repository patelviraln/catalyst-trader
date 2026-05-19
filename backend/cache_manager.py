"""JSON file cache with TTL. All cache files live under CACHE_DIR."""


def get_cached(key: str, ttl_hours: int) -> dict | None:
    """Return cached dict if valid and within TTL, else None."""
    raise NotImplementedError("Phase 2")


def set_cached(key: str, data: dict) -> None:
    """Write data to cache with current timestamp."""
    raise NotImplementedError("Phase 2")


def purge_old_scans(keep_days: int = 7) -> None:
    """Delete scan files older than keep_days."""
    raise NotImplementedError("Phase 2")


def list_scan_history() -> list[dict]:
    """Return metadata list of saved scan files."""
    raise NotImplementedError("Phase 2")
