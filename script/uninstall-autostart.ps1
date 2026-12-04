# script/uninstall-autostart.ps1 — removes the scheduled task created by
# install-autostart.ps1. Doesn't stop a currently-running instance — use
# ./script/stop.ps1 for that (or run both).

$ErrorActionPreference = "Stop"
$TaskName = "AudiblePlayerBackend"

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Removed scheduled task '$TaskName'. It will no longer start automatically." -ForegroundColor Green
} else {
    Write-Host "No scheduled task named '$TaskName' was found — nothing to remove." -ForegroundColor DarkGray
}

Write-Host "If it's currently running, stop it with: ./script/stop.ps1" -ForegroundColor DarkGray
