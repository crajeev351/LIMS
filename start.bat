@echo off
setlocal enabledelayedexpansion
title Imperium LIMS SaaS - Platform Launcher

echo ========================================================
echo        IMPERIUM LIMS SAAS - SYSTEM LAUNCHER
echo ========================================================
echo.

:: 1. Verify Docker Daemon
echo [Step 1/4] Checking Docker status...
docker info >nul 2>&1
if %errorlevel% neq 0 (
    echo   [-] Docker Desktop is not currently running.
    echo   [+] Attempting to launch Docker Desktop automatically...
    if exist "C:\Program Files\Docker\Docker\Docker Desktop.exe" (
        start "" "C:\Program Files\Docker\Docker\Docker Desktop.exe"
        echo   [+] Waiting for Docker engine to initialize (approx 20-30s)...
        :docker_wait_loop
        timeout /t 4 /nobreak >nul
        docker info >nul 2>&1
        if !errorlevel! neq 0 (
            echo   [...] Still initializing Docker engine...
            goto docker_wait_loop
        )
        echo   [v] Docker Desktop is ready!
    ) else (
        echo   [!] Could not locate Docker Desktop executable.
        echo       Please manually start Docker Desktop from your Start Menu, then press any key.
        pause
    )
) else (
    echo   [v] Docker daemon is running and healthy.
)

:: 2. Launch Supporting Services
echo.
echo [Step 2/4] Starting PostgreSQL 16, Redis 7, and Mailpit sandbox...
docker compose up -d postgres redis mailpit

:: 3. Seed Platform Roles & Demo Accounts
echo.
echo [Step 3/4] Ensuring database migrations and demo accounts are seeded...
cd apps\api
.\.venv\Scripts\python.exe -m scripts.seed_demo_accounts
cd ..\..

:: 4. Launch Services in Dedicated Windows
echo.
echo [Step 4/4] Launching FastAPI Backend and Next.js Web Frontend...

:: Start Backend API
start "Imperium LIMS - Backend API (Port 8001)" cmd /k "cd apps\api && .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload"

:: Start Frontend Web
start "Imperium LIMS - Web Frontend (Port 3000)" cmd /k "set NEXT_TELEMETRY_DISABLED=1 && pnpm --filter @lims/web dev"

:: Wait 3 seconds and open browser
timeout /t 3 /nobreak >nul
start http://localhost:3000/login

echo.
echo ========================================================
echo       ALL LIMS PLATFORM SERVICES STARTED!
echo ========================================================
echo   Unified Portal:  http://localhost:3000/login
echo   FastAPI Swagger: http://127.0.0.1:8001/docs
echo   Email Inbox:     http://localhost:8025
echo.
echo   Demo Super Admin: crajeev351@gmail.com / Admin@Imperium2026!
echo   Demo Lab Admin:   labadmin@apexlabs.com / LabAdmin@2026!
echo ========================================================
echo.
echo (Keep the two launched service terminal windows open while working)
echo.
pause
