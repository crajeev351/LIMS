<#
.SYNOPSIS
    Runs Alembic database migrations for Imperium LIMS.
.PARAMETER Action
    Migration action: upgrade, downgrade, current, history (default: upgrade).
.PARAMETER Target
    Target revision identifier (default: head).
#>
[CmdletBinding()]
param(
    [string]$Action = "upgrade",
    [string]$Target = "head"
)

$ErrorActionPreference = "Stop"

Write-Host ">> [Migrations] Running database migration '$Action' to '$Target'..." -ForegroundColor Cyan

$RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$ApiDir = Join-Path $RepoRoot "apps\api"

# Check if Docker api container is running
$ApiRunning = $false
try {
    $psOut = docker compose ps api 2>$null
    if ($psOut -match "Up") {
        $ApiRunning = $true
    }
} catch {
    $ApiRunning = $false
}

if ($ApiRunning) {
    Write-Host ">> [Migrations] Executing via Docker 'api' container..." -ForegroundColor Gray
    docker compose exec -T api alembic $Action $Target
} else {
    Write-Host ">> [Migrations] Executing via local virtual environment..." -ForegroundColor Gray
    Push-Location $ApiDir
    try {
        & ".\.venv\Scripts\alembic.exe" $Action $Target
    } finally {
        Pop-Location
    }
}

Write-Host ">> [Migrations] Migration completed successfully." -ForegroundColor Green
