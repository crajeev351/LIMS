# PowerShell up script for local infrastructure
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent (Split-Path -Parent $ScriptDir)

Set-Location $RootDir

if (-not (Test-Path ".env")) {
    Write-Warning "No .env file found. Copying .env.example to .env..."
    Copy-Item ".env.example" ".env"
}

Write-Host "Starting local infrastructure backing services..." -ForegroundColor Cyan
docker compose up -d

Write-Host "Waiting for services to become healthy..." -ForegroundColor Cyan
& "$ScriptDir\wait-for-healthy.ps1"
