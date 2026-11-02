# PowerShell reset-dev script for local infrastructure
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent (Split-Path -Parent $ScriptDir)

Set-Location $RootDir

Write-Host "=================================================================" -ForegroundColor Red
Write-Host "WARNING: DESTRUCTIVE ACTION" -ForegroundColor Red
Write-Host "This will stop all containers and PERMANENTLY ERASE all local data" -ForegroundColor Yellow
Write-Host "(Postgres databases, Redis caches, and MinIO storage volumes)." -ForegroundColor Yellow
Write-Host "=================================================================" -ForegroundColor Red

$confirmation = Read-Host "Are you sure you want to reset your local development environment? (y/N)"

if ($confirmation -match "^[Yy]$") {
    Write-Host "Tearing down containers and deleting named volumes..." -ForegroundColor Cyan
    docker compose down -v --remove-orphans

    Write-Host "Restarting fresh backing infrastructure..." -ForegroundColor Cyan
    docker compose up -d

    Write-Host "Waiting for services to become healthy..." -ForegroundColor Cyan
    & "$ScriptDir\wait-for-healthy.ps1"

    Write-Host "Development environment has been cleanly reset." -ForegroundColor Green
} else {
    Write-Host "Reset cancelled." -ForegroundColor Gray
}
