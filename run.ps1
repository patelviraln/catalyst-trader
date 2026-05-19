# Catalyst Scanner — start backend + frontend
# Usage: .\run.ps1
# Stop: Ctrl+C (kills both processes)

$ErrorActionPreference = "Stop"
$ROOT = $PSScriptRoot

# ── 1. Verify .env ──────────────────────────────────────────────────────────
$envFile = Join-Path $ROOT "backend\.env"
if (-not (Test-Path $envFile)) {
    Write-Host ""
    Write-Host "  ERROR: backend\.env not found." -ForegroundColor Red
    Write-Host "  Copy backend\.env.example to backend\.env and fill in your OPENROUTER_API_KEY." -ForegroundColor Yellow
    Write-Host ""
    exit 1
}

# ── 2. Create cache dirs ────────────────────────────────────────────────────
New-Item -ItemType Directory -Force -Path (Join-Path $ROOT "cache\scans") | Out-Null

# Resolve Python — prefer anaconda, fall back to PATH
$PYTHON = "C:\Users\patel\anaconda3\python.exe"
if (-not (Test-Path $PYTHON)) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $PYTHON = $cmd.Source } else { $PYTHON = $null }
    if (-not $PYTHON) {
        Write-Host "  ERROR: Python not found. Install Python 3.11+ and retry." -ForegroundColor Red
        exit 1
    }
}

# ── 3. Install backend dependencies ─────────────────────────────────────────
Write-Host ""
Write-Host "  Installing backend dependencies..." -ForegroundColor Cyan
Push-Location (Join-Path $ROOT "backend")
& $PYTHON -m pip install -r requirements.txt --quiet
if (-not $?) {
    Write-Host "  ERROR: pip install failed." -ForegroundColor Red
    Pop-Location
    exit 1
}
Pop-Location

# ── 4. Install frontend dependencies ────────────────────────────────────────
Write-Host "  Installing frontend dependencies..." -ForegroundColor Cyan
Push-Location (Join-Path $ROOT "frontend")
cmd.exe /c "npm install --silent"
if (-not $?) {
    Write-Host "  ERROR: npm install failed." -ForegroundColor Red
    Pop-Location
    exit 1
}
Pop-Location

# ── 5. Start backend (uvicorn) ───────────────────────────────────────────────
Write-Host "  Starting backend on http://localhost:8000 ..." -ForegroundColor Green
$backendProc = Start-Process -PassThru -NoNewWindow `
    -FilePath $PYTHON `
    -ArgumentList "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload" `
    -WorkingDirectory (Join-Path $ROOT "backend")

# ── 6. Start frontend (vite) ─────────────────────────────────────────────────
Write-Host "  Starting frontend on http://localhost:5173 ..." -ForegroundColor Green
$frontendProc = Start-Process -PassThru -NoNewWindow `
    -FilePath "cmd.exe" `
    -ArgumentList "/c", "npm run dev" `
    -WorkingDirectory (Join-Path $ROOT "frontend")

# ── 7. Startup banner ────────────────────────────────────────────────────────
Write-Host ""
Write-Host "  ╔════════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "  ║       Catalyst Scanner is running      ║" -ForegroundColor Cyan
Write-Host "  ╠════════════════════════════════════════╣" -ForegroundColor Cyan
Write-Host "  ║  Frontend : http://localhost:5173       ║" -ForegroundColor Cyan
Write-Host "  ║  Backend  : http://localhost:8000       ║" -ForegroundColor Cyan
Write-Host "  ║  Health   : http://localhost:8000/health║" -ForegroundColor Cyan
Write-Host "  ╠════════════════════════════════════════╣" -ForegroundColor Cyan
Write-Host "  ║  Press Ctrl+C to stop both servers     ║" -ForegroundColor Cyan
Write-Host "  ╚════════════════════════════════════════╝" -ForegroundColor Cyan
Write-Host ""

# ── 8. Wait and clean up on Ctrl+C ───────────────────────────────────────────
try {
    while ($true) {
        Start-Sleep -Seconds 2
        if ($backendProc.HasExited -and $frontendProc.HasExited) {
            Write-Host "  Both processes exited." -ForegroundColor Yellow
            break
        }
    }
} finally {
    Write-Host ""
    Write-Host "  Shutting down..." -ForegroundColor Yellow
    if (-not $backendProc.HasExited) {
        Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue
        Write-Host "  Backend stopped." -ForegroundColor Gray
    }
    if (-not $frontendProc.HasExited) {
        Stop-Process -Id $frontendProc.Id -Force -ErrorAction SilentlyContinue
        Write-Host "  Frontend stopped." -ForegroundColor Gray
    }
    Write-Host "  Done." -ForegroundColor Green
}
