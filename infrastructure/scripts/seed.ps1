# ==============================================================================
# Imperium LIMS — Database Seeding Script (PowerShell / Windows)
# ==============================================================================
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Write-Host ">> [Seed] Seeding Module 1 baseline configuration..." -ForegroundColor Cyan

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$apiDir = Join-Path $scriptDir "..\..\apps\api"

Push-Location $apiDir
try {
    uv run python scripts\seed.py
} finally {
    Pop-Location
}

Write-Host ">> [Seed] Seeding completed successfully." -ForegroundColor Green
