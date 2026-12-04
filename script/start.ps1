# script/start.ps1 — audible-player backend launcher.
#
#   ./script/start.ps1                run the server (default: scope=test,
#                                      starts tailscale funnel with public,
#                                      unauthenticated access)
#   ./script/start.ps1 -TestOnly      ASR just the 2 test files, print a
#                                      summary, exit. No server, no funnel.
#   ./script/start.ps1 -GoLive        flip scope to "all" (persisted in
#                                      index.sqlite3) so every mp3 under
#                                      data/ gets auto-transcribed from now
#                                      on. Can be run while the server is up.
#   ./script/start.ps1 -NoFunnel      run the server on the LAN only, skip
#                                      tailscale entirely.
#
# See DESIGN.md §5 and §7 for why each of these exists.

[CmdletBinding()]
param(
    [switch]$TestOnly,
    [switch]$GoLive,
    [switch]$NoFunnel
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"

function Require-Command {
    param([string]$Name, [string]$Hint)
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        Write-Error "'$Name' was not found on PATH. $Hint"
        exit 1
    }
}

Require-Command -Name "uv" -Hint "Install it: irm https://astral.sh/uv/install.ps1 | iex  (see https://docs.astral.sh/uv/)"

Push-Location $BackendDir
$serverProcess = $null
$funnelStarted = $false

try {
    Write-Host "Syncing Python deps (uv sync --extra media)..." -ForegroundColor Cyan
    Write-Host "First run downloads torch/cu130 + qwen-asr from the Aliyun mirror; this can take a while." -ForegroundColor DarkGray
    uv sync --extra media
    if ($LASTEXITCODE -ne 0) { throw "uv sync failed (see output above)." }

    if ($GoLive) {
        uv run python -m app.cli go-live
        exit $LASTEXITCODE
    }

    if ($TestOnly) {
        Write-Host "Transcribing the two test files only (no server, no watcher, no funnel)..." -ForegroundColor Yellow
        uv run python -m app.cli test-only
        exit $LASTEXITCODE
    }

    $env:AUDIBLE_TOKEN = ""

    $Port = if ($env:AUDIBLE_PORT) { [int]$env:AUDIBLE_PORT } else { 61000 }

    Write-Host ""
    Write-Host "Starting the backend on port ${Port}..." -ForegroundColor Cyan
    $serverProcess = Start-Process -FilePath "uv" -ArgumentList @("run", "python", "-m", "app.main") `
        -WorkingDirectory $BackendDir -PassThru -NoNewWindow

    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        try {
            $resp = Invoke-WebRequest -Uri "http://localhost:$Port/api/status" -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -eq 200) { $ready = $true; break }
        } catch {
            if ($serverProcess.HasExited) { throw "Backend process exited early (exit code $($serverProcess.ExitCode)); see its output above." }
        }
    }
    if (-not $ready) {
        throw "Backend did not respond on port $Port within 30s."
    }
    Write-Host "Backend is up." -ForegroundColor Green

    if ($NoFunnel) {
        Write-Host "Skipping tailscale funnel (-NoFunnel). Reachable on your LAN at http://<this-pc>:$Port/" -ForegroundColor Yellow
    } else {
        Require-Command -Name "tailscale" -Hint "Install Tailscale and run 'tailscale up' first."
        Write-Host "Starting 'tailscale funnel --bg $Port'..." -ForegroundColor Cyan
        tailscale funnel --bg $Port
        $funnelStarted = $true
        try {
            tailscale funnel status
        } catch {
            Write-Host "(couldn't print funnel status — check 'tailscale funnel status' yourself)" -ForegroundColor DarkGray
        }
    }

    Write-Host ""
    Write-Host "Open this once on your iPhone, then 'Add to Home Screen':" -ForegroundColor Cyan
    Write-Host "  http://localhost:$Port/   (swap localhost for your funnel/tailnet URL)" -ForegroundColor White
    Write-Host "  Public access is enabled; no token is required." -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Running in 'test' scope (2 files auto-transcribed). Run './script/start.ps1 -GoLive' when ready for the whole library." -ForegroundColor DarkGray
    Write-Host "Backend PID $($serverProcess.Id). Press Ctrl+C to stop." -ForegroundColor Cyan
    Wait-Process -Id $serverProcess.Id
}
finally {
    if ($funnelStarted) {
        Write-Host "Resetting tailscale funnel..." -ForegroundColor DarkGray
        try { tailscale funnel reset } catch {}
    }
    if ($serverProcess -and -not $serverProcess.HasExited) {
        Write-Host "Stopping backend (PID $($serverProcess.Id))..." -ForegroundColor DarkGray
        Stop-Process -Id $serverProcess.Id -Force -ErrorAction SilentlyContinue
    }
    Pop-Location
}
