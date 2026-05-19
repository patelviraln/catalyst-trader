# Catalyst Scanner — start backend + frontend
# Usage  : .\run.ps1
# Stop   : Ctrl+C  (kills both servers and their child processes)

$ErrorActionPreference = "Stop"
$ROOT = $PSScriptRoot

# ── Helpers ──────────────────────────────────────────────────────────────────

function Kill-Tree {
    param([int]$Pid)
    try {
        Get-CimInstance Win32_Process -Filter "ParentProcessId = $Pid" -ErrorAction SilentlyContinue |
            ForEach-Object { Kill-Tree $_.ProcessId }
        Stop-Process -Id $Pid -Force -ErrorAction SilentlyContinue
    } catch {}
}

function Read-EnvValue {
    param([string]$File, [string]$Key)
    $line = Get-Content $File -ErrorAction SilentlyContinue |
            Where-Object { $_ -match "^\s*$Key\s*=\s*(.+)" } |
            Select-Object -First 1
    if ($line -match "=\s*(.+)$") { return $Matches[1].Trim() }
    return $null
}

# ── 1. Verify .env ────────────────────────────────────────────────────────────

$envFile = Join-Path $ROOT "backend\.env"
if (-not (Test-Path $envFile)) {
    Write-Host ""
    Write-Host "  ERROR: backend\.env not found." -ForegroundColor Red
    Write-Host "  Copy backend\.env.example to backend\.env and add your OPENROUTER_API_KEY." -ForegroundColor Yellow
    Write-Host ""
    exit 1
}

$apiKey = Read-EnvValue $envFile "OPENROUTER_API_KEY"
if (-not $apiKey -or $apiKey -like "sk-or-your*") {
    Write-Host ""
    Write-Host "  WARNING: OPENROUTER_API_KEY looks like a placeholder." -ForegroundColor Yellow
    Write-Host "  AI ranking will fall back to score-based results." -ForegroundColor Yellow
    Write-Host ""
}

$scannerModel = Read-EnvValue $envFile "SCANNER_MODEL"
if (-not $scannerModel) { $scannerModel = "google/gemma-4-31b-it:free" }

# ── 2. Ensure cache dirs exist ────────────────────────────────────────────────

New-Item -ItemType Directory -Force -Path (Join-Path $ROOT "cache\scans") | Out-Null

# ── 3. Resolve Python 3.11+ ───────────────────────────────────────────────────

$PYTHON = $null

# Priority order: PATH candidates, then common install locations
$pathCandidates = @("python", "python3", "py")
foreach ($c in $pathCandidates) {
    $found = Get-Command $c -ErrorAction SilentlyContinue
    if ($found) {
        $ver = & $found.Source --version 2>&1
        if ($ver -match "Python 3\.(1[1-9]|[2-9]\d)") {
            $PYTHON = $found.Source; break
        }
    }
}

if (-not $PYTHON) {
    $fixedPaths = @(
        "$env:USERPROFILE\anaconda3\python.exe",
        "$env:USERPROFILE\miniconda3\python.exe",
        "$env:USERPROFILE\AppData\Local\Programs\Python\Python311\python.exe",
        "$env:USERPROFILE\AppData\Local\Programs\Python\Python312\python.exe",
        "$env:USERPROFILE\AppData\Local\Programs\Python\Python313\python.exe",
    )
    foreach ($p in $fixedPaths) {
        if (Test-Path $p) { $PYTHON = $p; break }
    }
}

if (-not $PYTHON) {
    Write-Host ""
    Write-Host "  ERROR: Python 3.11+ not found on PATH or in common install locations." -ForegroundColor Red
    Write-Host "  Install from https://python.org and ensure it is on your PATH." -ForegroundColor Yellow
    Write-Host ""
    exit 1
}

$pyVer = & $PYTHON --version 2>&1
Write-Host ""
Write-Host "  Python : $pyVer ($PYTHON)" -ForegroundColor DarkGray

# ── 4. Install backend dependencies ──────────────────────────────────────────

Write-Host "  Installing backend dependencies..." -ForegroundColor Cyan
Push-Location (Join-Path $ROOT "backend")
& $PYTHON -m pip install -r requirements.txt --quiet 2>&1 | Out-Null
if (-not $?) {
    Write-Host "  ERROR: pip install failed. See output above." -ForegroundColor Red
    Pop-Location; exit 1
}
Pop-Location

# ── 5. Install frontend dependencies ─────────────────────────────────────────

Write-Host "  Installing frontend dependencies..." -ForegroundColor Cyan
Push-Location (Join-Path $ROOT "frontend")
cmd.exe /c "npm install --silent" | Out-Null
if (-not $?) {
    Write-Host "  ERROR: npm install failed. Is Node.js installed?" -ForegroundColor Red
    Pop-Location; exit 1
}
Pop-Location

# ── 6. Start backend ──────────────────────────────────────────────────────────

Write-Host "  Starting backend on http://localhost:8000 ..." -ForegroundColor Cyan
$backendProc = Start-Process -PassThru -NoNewWindow `
    -FilePath $PYTHON `
    -ArgumentList "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload" `
    -WorkingDirectory (Join-Path $ROOT "backend")

# Wait for backend to be healthy (up to 30 s)
$backendReady = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    try {
        $r = Invoke-WebRequest "http://localhost:8000/health" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
        if ($r.StatusCode -eq 200) { $backendReady = $true; break }
    } catch {}
}

if (-not $backendReady) {
    Write-Host ""
    Write-Host "  WARNING: Backend did not respond within 30 s — check for startup errors above." -ForegroundColor Yellow
}

# ── 7. Start frontend ─────────────────────────────────────────────────────────

Write-Host "  Starting frontend on http://localhost:5173 ..." -ForegroundColor Cyan
$frontendProc = Start-Process -PassThru -NoNewWindow `
    -FilePath "cmd.exe" `
    -ArgumentList "/c", "npm run dev" `
    -WorkingDirectory (Join-Path $ROOT "frontend")

# Brief pause for Vite to bind
Start-Sleep -Seconds 3

# ── 8. Banner ─────────────────────────────────────────────────────────────────

Write-Host ""
Write-Host "  +------------------------------------------+" -ForegroundColor Cyan
Write-Host "  |      Catalyst Scanner is running         |" -ForegroundColor Cyan
Write-Host "  +------------------------------------------+" -ForegroundColor Cyan
Write-Host "  |  Frontend : http://localhost:5173         |" -ForegroundColor Cyan
Write-Host "  |  Backend  : http://localhost:8000         |" -ForegroundColor Cyan
Write-Host "  |  Health   : http://localhost:8000/health  |" -ForegroundColor Cyan
Write-Host "  |  Model    : $($scannerModel.PadRight(28))|" -ForegroundColor Cyan
Write-Host "  +------------------------------------------+" -ForegroundColor Cyan
Write-Host "  |  Press Ctrl+C to stop                    |" -ForegroundColor Cyan
Write-Host "  +------------------------------------------+" -ForegroundColor Cyan
Write-Host ""

# ── 9. Wait — clean up on Ctrl+C ─────────────────────────────────────────────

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
    Kill-Tree $frontendProc.Id
    Kill-Tree $backendProc.Id
    Write-Host "  Stopped." -ForegroundColor Green
}
