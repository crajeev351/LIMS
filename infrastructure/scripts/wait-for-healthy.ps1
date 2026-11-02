# PowerShell wait-for-healthy script for local infrastructure
$ErrorActionPreference = "Stop"

$MaxWaitSeconds = 60
$StopWatch = [System.Diagnostics.Stopwatch]::StartNew()
$Services = @("lims_postgres", "lims_redis", "lims_minio", "lims_mailpit")

Write-Host "Polling container health status (Timeout: ${MaxWaitSeconds}s)..." -ForegroundColor Cyan

foreach ($service in $Services) {
    while ($true) {
        $Elapsed = [math]::Round($StopWatch.Elapsed.TotalSeconds)
        if ($Elapsed -ge $MaxWaitSeconds) {
            Write-Error "[ERROR] Timed out waiting for $service to become healthy."
            docker compose ps
            docker logs $service --tail 20
            exit 1
        }

        $statusJson = docker inspect --format='{{json .State.Health.Status}}' $service 2>$null
        $status = if ($statusJson) { $statusJson.Trim('"') } else { "not_found" }

        if ($status -eq "healthy") {
            Write-Host "[OK] Service $service is HEALTHY." -ForegroundColor Green
            break
        } elseif ($status -eq "unhealthy") {
            Write-Error "[ERROR] Service $service reported UNHEALTHY."
            docker logs $service --tail 30
            exit 1
        } else {
            Write-Host "Waiting for $service (current status: $status, elapsed: ${Elapsed}s)..." -ForegroundColor Gray
            Start-Sleep -Seconds 3
        }
    }
}

Write-Host "All infrastructure backing services are healthy and ready." -ForegroundColor Green
