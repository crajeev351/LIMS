<#
.SYNOPSIS
    Imperium LIMS SaaS - Automated Development Environment Launcher

.DESCRIPTION
    1. Checks if Docker Desktop is running; starts it if needed.
    2. Runs PostgreSQL, Redis, and Mailpit via docker compose.
    3. Seeds baseline configuration and demo accounts.
    4. Launches FastAPI backend server (Port 8001).
    5. Launches Next.js web application (Port 3000).
    6. Opens the default browser to the Super Admin login portal.
#>

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "       IMPERIUM LIMS SAAS - SYSTEM LAUNCHER             " -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan
Write-Host ""

# 1. Verify Docker Daemon
Write-Host "[Step 1/4] Checking Docker status..." -ForegroundColor Yellow
$dockerOk = $false
try {
    $null = docker info 2>&1
    if ($LASTEXITCODE -eq 0) { $dockerOk = $true }
} catch {
    $dockerOk = $false
}

if (-not $dockerOk) {
    Write-Host "  [-] Docker Desktop is not running." -ForegroundColor Red
    Write-Host "  [+] Attempting to launch Docker Desktop..." -ForegroundColor Yellow
    $dockerPath = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (Test-Path $dockerPath) {
        Start-Process $dockerPath
        Write-Host "  [+] Waiting for Docker engine to become ready (approx 20-30s)..." -ForegroundColor Yellow
        while (-not $dockerOk) {
            Start-Sleep -Seconds 4
            try {
                $null = docker info 2>&1
                if ($LASTEXITCODE -eq 0) { $dockerOk = $true }
            } catch {}
            Write-Host "  [...] Still initializing Docker engine..." -ForegroundColor Gray
        }
        Write-Host "  [v] Docker Desktop is ready!" -ForegroundColor Green
    } else {
        Write-Host "  [!] Please manually start Docker Desktop from your Start Menu, then press Enter." -ForegroundColor Red
        Read-Host "Press Enter to continue"
    }
} else {
    Write-Host "  [v] Docker daemon is running." -ForegroundColor Green
}

# 2. Start PostgreSQL, Redis, Mailpit
Write-Host "`n[Step 2/4] Starting database and caching services (PostgreSQL, Redis, Mailpit)..." -ForegroundColor Yellow
docker compose up -d postgres redis mailpit

# 3. Seed demo accounts
Write-Host "`n[Step 3/4] Ensuring demo accounts are seeded..." -ForegroundColor Yellow
Set-Location "$PSScriptRoot\apps\api"
& ".\.venv\Scripts\python.exe" -m scripts.seed_demo_accounts
Set-Location $PSScriptRoot

# 4. Launch Backend API and Web Frontend
Write-Host "`n[Step 4/4] Launching FastAPI Backend (Port 8001) and Next.js Web (Port 3000)..." -ForegroundColor Yellow

# Start Backend API in a separate PowerShell window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$PSScriptRoot\apps\api'; Write-Host '--- Imperium LIMS Backend API ---' -ForegroundColor Cyan; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload"

# Start Frontend in a separate PowerShell window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$PSScriptRoot'; `$env:NEXT_TELEMETRY_DISABLED='1'; Write-Host '--- Imperium LIMS Web Frontend (Turbopack) ---' -ForegroundColor Cyan; pnpm --filter @lims/web dev"

# Wait 3 seconds and launch browser
Start-Sleep -Seconds 3
Start-Process "http://localhost:3000/login"

Write-Host "`n========================================================" -ForegroundColor Green
Write-Host "       ALL LIMS PLATFORM SERVICES STARTED!              " -ForegroundColor Green
Write-Host "========================================================" -ForegroundColor Green
Write-Host "  Unified Portal:  http://localhost:3000/login" -ForegroundColor White
Write-Host "  FastAPI Swagger: http://127.0.0.1:8001/docs" -ForegroundColor White
Write-Host "  Email Inbox:     http://localhost:8025" -ForegroundColor White
Write-Host ""
Write-Host "  Demo Super Admin: crajeev351@gmail.com / Admin@Imperium2026!" -ForegroundColor Cyan
Write-Host "  Demo Lab Admin:   labadmin@apexlabs.com / LabAdmin@2026!" -ForegroundColor Cyan
Write-Host "========================================================`n" -ForegroundColor Green
