# PowerShell down script for local infrastructure
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent (Split-Path -Parent $ScriptDir)

Set-Location $RootDir

Write-Host "Stopping local infrastructure containers..." -ForegroundColor Cyan
docker compose down

Write-Host "Containers stopped. Persistent data volumes preserved." -ForegroundColor Green
