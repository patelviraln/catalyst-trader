"""Integration smoke test — runs against a live server on port 8770.

Usage (from repo root):
    python backend/scripts/smoke_test.py
"""
import json
import os
import subprocess
import sys
import time
import threading
import requests

BASE = "http://localhost:8770"
PYTHON = sys.executable
# backend/ directory is one level up from this script
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_CMD = [PYTHON, "-m", "uvicorn", "main:app",
              "--host", "0.0.0.0", "--port", "8770", "--log-level", "info"]

PASS = "[PASS]"
FAIL = "[FAIL]"
SKIP = "[SKIP]"

def start_server():
    proc = subprocess.Popen(SERVER_CMD, cwd=BACKEND_DIR,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(40):
        time.sleep(0.2)
        try:
            if requests.get(f"{BASE}/health", timeout=1).status_code == 200:
                print(f"  Server started (pid={proc.pid})")
                return proc
        except Exception:
            pass
    proc.kill()
    raise RuntimeError("Server failed to start within 8s")

def stop_server(proc):
    proc.terminate()
    try: proc.wait(timeout=5)
    except subprocess.TimeoutExpired: proc.kill()

failures = []

def check(name, cond, detail=""):
    if cond:
        print(f"  {PASS} {name}")
    else:
        print(f"  {FAIL} {name}{' -- ' + detail if detail else ''}")
        failures.append(name)

# ── Tests ─────────────────────────────────────────────────────────────────────

def t_health():
    r = requests.get(f"{BASE}/health", timeout=5)
    check("Health endpoint returns 200", r.status_code == 200)
    body = r.json()
    check("Health body has status=ok", body.get("status") == "ok")
    check("Health body has timestamp", "timestamp" in body)

def t_config():
    r = requests.get(f"{BASE}/config", timeout=5)
    check("Config endpoint returns 200", r.status_code == 200)
    body = r.json()
    check("Config has model field", "model" in body)
    check("Config has no API key", "api_key" not in str(body).lower() and "sk-or" not in str(body))
    print(f"         model={body.get('model')}")

def t_cached_on_startup():
    r = requests.get(f"{BASE}/scan/cached", timeout=5)
    check("Startup loads last scan (200 or 404)", r.status_code in (200, 404))
    if r.status_code == 200:
        body = r.json()
        check("Cached scan has picks", len(body.get("picks", [])) > 0)
        check("Cached scan has scanned_at", "scanned_at" in body)
        print(f"         loaded {len(body.get('picks', []))} picks from disk")
    else:
        print(f"         no prior scan on disk (first run)")

def t_history():
    r = requests.get(f"{BASE}/scan/history", timeout=5)
    check("History endpoint returns 200", r.status_code == 200)
    history = r.json()
    check("History is a list", isinstance(history, list))
    if history:
        newest = history[0]
        check("History entry has filename", "filename" in newest)
        check("History entry has top_pick_ticker", "top_pick_ticker" in newest)
    print(f"         {len(history)} scans in history")

def t_history_404():
    r = requests.get(f"{BASE}/scan/history/nonexistent_file.json", timeout=5)
    check("Missing history file returns 404", r.status_code == 404)

def t_concurrent_409():
    got_first = threading.Event()
    got_second_status = [None]

    def first_scan():
        with requests.get(f"{BASE}/scan/stream", stream=True, timeout=120) as r:
            got_first_status = r.status_code
            got_first.set()
            # hold connection; drain until complete/error
            ev = None
            deadline = time.time() + 120
            for line in r.iter_lines(decode_unicode=True):
                if time.time() > deadline: r.close(); break
                if not line or line.startswith(":"): continue
                if line.startswith("event:"): ev = line.split(":", 1)[1].strip()
                elif line.startswith("data:") and ev in ("complete", "error"):
                    r.close(); break

    t = threading.Thread(target=first_scan, daemon=True)
    t.start()
    assert got_first.wait(timeout=10), "First scan never connected"
    r2 = requests.get(f"{BASE}/scan/stream", timeout=10)
    got_second_status[0] = r2.status_code
    t.join(timeout=90)

    check("Concurrent scan rejected with 409", got_second_status[0] == 409,
          f"got {got_second_status[0]}")

def t_full_sse_scan():
    print("  Running SSE scan (warm cache ~2-60s)...")
    progress_events = []
    complete_event = None
    error_event = None
    t0 = time.time()

    with requests.get(f"{BASE}/scan/stream", stream=True, timeout=60) as resp:
        check("SSE stream returns 200", resp.status_code == 200)
        ev = None
        for line in resp.iter_lines(decode_unicode=True):
            if not line: continue
            if line.startswith(":"): continue          # SSE comment / keepalive ping
            if line.startswith("event:"): ev = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                try: data = json.loads(line.split(":", 1)[1].strip())
                except: data = {}
                if ev == "progress": progress_events.append(data)
                elif ev == "complete":
                    complete_event = data; resp.close(); break
                elif ev == "error":
                    error_event = data; resp.close(); break
                elif ev == "ping": pass                # ignore ping events
                ev = None

    elapsed = round(time.time() - t0, 1)
    check("SSE scan completed (no error)", complete_event is not None,
          f"error={error_event}")
    if not complete_event: return None

    stages = {e.get("stage") for e in progress_events if isinstance(e, dict)}
    for stage in ("tickers", "prices", "scoring", "earnings", "ai_ranking"):
        check(f"Progress stage '{stage}' emitted", stage in stages)

    picks = complete_event.get("picks", [])
    check("Complete event has 1-5 picks", 1 <= len(picks) <= 5, f"got {len(picks)}")
    check("Complete event has scanned_at", "scanned_at" in complete_event)
    check("Complete event has scan_duration_seconds", "scan_duration_seconds" in complete_event)

    for p in picks:
        for k in ("ticker", "rank", "score", "price", "target_price", "stop_loss",
                  "expected_return_pct", "risk_reward_ratio", "ai_enriched", "key_signals"):
            check(f"Pick {p.get('ticker')} has key '{k}'", k in p)
        check(f"Pick {p.get('ticker')} RR=1.5", p.get("risk_reward_ratio") == 1.5)
        check(f"Pick {p.get('ticker')} target > price",
              (p.get("target_price") or 0) > (p.get("price") or 0))
        check(f"Pick {p.get('ticker')} stop < price",
              (p.get("stop_loss") or 999) < (p.get("price") or 0))

    print(f"         {len(picks)} picks | {elapsed}s | {len(progress_events)} events | "
          f"top={picks[0].get('ticker')} score={picks[0].get('score')} "
          f"ai_enriched={picks[0].get('ai_enriched')}")
    return complete_event

def t_cached_after_scan(complete):
    if not complete: return
    r = requests.get(f"{BASE}/scan/cached", timeout=5)
    check("Cached scan matches just-completed scan (200)", r.status_code == 200)
    body = r.json()
    check("Cached scan_at matches", body.get("scanned_at") == complete.get("scanned_at"))

def t_history_after_scan():
    r = requests.get(f"{BASE}/scan/history", timeout=5)
    check("History lists new scan", r.status_code == 200)
    history = r.json()
    check("History has at least 1 entry", len(history) >= 1)
    if history:
        fn = history[0]["filename"]
        r2 = requests.get(f"{BASE}/scan/history/{fn}", timeout=5)
        check(f"History file {fn} loads (200)", r2.status_code == 200)
        check("History file has picks", len(r2.json().get("picks", [])) > 0)
    return history

def t_warm_cache_speed():
    print("  Testing warm cache scan speed...")
    t0 = time.time()
    with requests.get(f"{BASE}/scan/stream", stream=True, timeout=60) as resp:
        ev = None
        for line in resp.iter_lines(decode_unicode=True):
            if not line or line.startswith(":"): continue
            if line.startswith("event:"): ev = line.split(":", 1)[1].strip()
            elif line.startswith("data:") and ev == "complete":
                resp.close(); break
    elapsed = round(time.time() - t0, 1)
    check("Warm cache scan completes in <90s", elapsed < 90, f"took {elapsed}s")
    print(f"         warm cache scan: {elapsed}s")

def t_no_secrets_in_source():
    import glob, re
    src_files = (
        glob.glob(os.path.join(BACKEND_DIR, "*.py")) +
        glob.glob(os.path.join(BACKEND_DIR, "..", "frontend", "src", "**", "*.jsx"), recursive=True) +
        glob.glob(os.path.join(BACKEND_DIR, "..", "frontend", "src", "**", "*.js"), recursive=True)
    )
    secret_pattern = re.compile(r"sk-or-[a-zA-Z0-9]{20,}")
    found = []
    for path in src_files:
        try:
            content = open(path, encoding="utf-8").read()
            if secret_pattern.search(content):
                found.append(os.path.basename(path))
        except Exception:
            pass
    check("No API keys in source files", len(found) == 0, f"found in: {found}")

# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("SMOKE TESTS")
    print("=" * 60)

    proc = start_server()
    try:
        print("\n[1] Basic endpoints")
        t_health()
        t_config()
        t_cached_on_startup()
        t_history()
        t_history_404()

        print("\n[2] Security")
        t_no_secrets_in_source()

        print("\n[3] Concurrent scan rejection")
        t_concurrent_409()

        print("\n[4] Full SSE scan")
        time.sleep(1)
        complete = t_full_sse_scan()

        print("\n[5] Post-scan state")
        t_cached_after_scan(complete)
        t_history_after_scan()

        print("\n[6] Warm cache speed")
        time.sleep(2)
        t_warm_cache_speed()

    finally:
        stop_server(proc)
        print("\nServer stopped.")

    print("\n" + "=" * 60)
    if failures:
        print(f"RESULT: {len(failures)} FAILURE(S)")
        for f in failures: print(f"  {FAIL} {f}")
        print("=" * 60)
        sys.exit(1)
    else:
        print("ALL SMOKE TESTS PASSED")
        print("=" * 60)
