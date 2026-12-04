# script/install-autostart.ps1 — registers a Windows Scheduled Task so the
# backend starts automatically next time you log in, and starts it right
# now too. Run this ONCE, interactively, on the PC that has the GPU.
#
# IMPORTANT: run ./script/start.ps1 by hand at least once first. First run
# downloads torch/qwen-asr (several GB), and you want to see that succeed
# before it's hidden in the background. This script assumes it already did.
#
#   ./script/install-autostart.ps1                  # starts at your next login (recommended default)
#   ./script/install-autostart.ps1 -AtSystemStartup  # starts at machine boot, before any login (see note below)
#
# Undo with ./script/uninstall-autostart.ps1 — stop a currently-running
# instance (independent of autostart) with ./script/stop.ps1.

[CmdletBinding()]
param(
    [switch]$AtSystemStartup
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$StartScript = Join-Path $RepoRoot "script\start.ps1"
$BackendVenv = Join-Path $RepoRoot "backend\.venv"
$TaskName = "AudiblePlayerBackend"

if (-not (Test-Path $StartScript)) {
    Write-Error "Could not find $StartScript — is this script still inside the repo's script/ folder?"
    exit 1
}
if (-not (Test-Path $BackendVenv)) {
    Write-Warning "backend/.venv doesn't exist yet — it looks like ./script/start.ps1 hasn't been run successfully yet."
    Write-Warning "Run it by hand first (so you can see the first-run download output), THEN re-run this script."
    exit 1
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$StartScript`""

if ($AtSystemStartup) {
    # Runs as SYSTEM before any user logs in. Caveat: SYSTEM has its own
    # PATH/profile, so if `uv` or `tailscale` were only installed for your
    # user account, this will fail silently (hidden window). Prefer the
    # default (-AtLogOn) unless you specifically need pre-login startup and
    # have verified `uv`/`tailscale` are on the SYSTEM-wide PATH.
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
} else {
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
}

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -StartWhenAvailable

Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
    -Description "Starts the audible-player backend (uvicorn + tailscale funnel) automatically." | Out-Null

Write-Host "Registered scheduled task '$TaskName'." -ForegroundColor Green
Write-Host "Starting it now (it'll also start automatically at every future " -NoNewline -ForegroundColor Cyan
Write-Host $(if ($AtSystemStartup) { "system startup)..." } else { "login)..." }) -ForegroundColor Cyan

Start-ScheduledTask -TaskName $TaskName
Start-Sleep -Seconds 3

$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Host ""
Write-Host "Last run result code: $($info.LastTaskResult)  (0 or a blank/'still running' state is normal for a long-lived task)" -ForegroundColor DarkGray
Write-Host ""
Write-Host "Check on it:   Get-ScheduledTask -TaskName '$TaskName' | Get-ScheduledTaskInfo" -ForegroundColor DarkGray
Write-Host "Stop it:       ./script/stop.ps1" -ForegroundColor DarkGray
Write-Host "Disable autostart entirely: ./script/uninstall-autostart.ps1" -ForegroundColor DarkGray
Write-Host "The player is publicly accessible through the configured Tailscale Funnel; no token is required." -ForegroundColor DarkGray
