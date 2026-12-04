# script/stop.ps1 — stop a running backend instance regardless of how it
# was started (manually via start.ps1, or via the scheduled task), by
# finding whatever is listening on the configured port, and reset tailscale
# funnel. Doesn't touch autostart registration — see uninstall-autostart.ps1
# for that.

[CmdletBinding()]
param(
    [int]$Port = $(if ($env:AUDIBLE_PORT) { [int]$env:AUDIBLE_PORT } else { 61000 })
)

Write-Host "Looking for a process listening on port $Port..." -ForegroundColor Cyan
$connections = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue

if ($connections) {
    $pids = $connections | Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($processId in $pids) {
        Write-Host "Stopping PID $processId..." -ForegroundColor Yellow
        Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
    }
} else {
    Write-Host "Nothing is listening on port $Port." -ForegroundColor DarkGray
}

if (Get-Command tailscale -ErrorAction SilentlyContinue) {
    Write-Host "Resetting tailscale funnel..." -ForegroundColor Cyan
    tailscale funnel reset 2>$null
}

Write-Host "Done." -ForegroundColor Green
