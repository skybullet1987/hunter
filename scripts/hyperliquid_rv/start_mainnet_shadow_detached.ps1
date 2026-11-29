<#
.SYNOPSIS
    Starts (or inspects) the restart-proof 24/7 Hyperliquid RV Real-Mainnet Shadow Trading daemons.
.DESCRIPTION
    Launches two idempotent, detached Windows background processes (surviving IDE/Antigravity restarts):
      - Engine 1: 1h 6.0x Certified Cascade (p3_cascade_liquid_basket) + Live-Gated Idle-Cash Carry
      - Engine 2: Live WS Tape-Verified Alo 120m/480m z=2.50 Intra-Bar Cascade (+ L2/Ctx/Trade SQLite Recorder)
    Strictly verifies Mainnet write locks (live_trading_enabled=false, networks.mainnet.read_only=true)
    before starting. PIDs stored under data/hyperliquid_rv/locks/, logs under data/hyperliquid_rv/logs/.
#>

[CmdletBinding()]
param(
    [switch]$Status,
    [double]$ShadowEquity = 600.0
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$CfgPath = Join-Path $RepoRoot "config\hyperliquid_rv_config.json"
$LockDir = Join-Path $RepoRoot "data\hyperliquid_rv\locks"
$LogDir  = Join-Path $RepoRoot "data\hyperliquid_rv\logs"

$PyHourly = "C:\Program Files\LibreOffice\program\python.exe"
$PyWs     = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $PyHourly)) { throw "Missing LibreOffice Python: $PyHourly" }
if (-not (Test-Path $PyWs))     { throw "Missing .venv Python (with websockets): $PyWs" }

# 1. Hard Mainnet Read-Only Safety Lock Check
$cfgObj = Get-Content $CfgPath -Raw | ConvertFrom-Json
if ($cfgObj.live_trading_enabled -ne $false -or $cfgObj.networks.mainnet.read_only -ne $true) {
    throw "SAFETY ABORT: Mainnet write lock is not enforced in $CfgPath!"
}

New-Item -ItemType Directory -Force -Path $LockDir | Out-Null
New-Item -ItemType Directory -Force -Path $LogDir  | Out-Null

function Get-LiveDaemonPid([string]$PidFile, [string]$MatchStr) {
    if (-not (Test-Path $PidFile)) { return $null }
    $raw = (Get-Content $PidFile -Raw).Trim()
    if ($raw -notmatch '^\d+$') { return $null }
    $pidInt = [int]$raw
    $proc = Get-Process -Id $pidInt -ErrorAction SilentlyContinue
    if ($null -eq $proc) { return $null }
    $cim = Get-CimInstance Win32_Process -Filter "ProcessId = $pidInt" -ErrorAction SilentlyContinue
    $cmd = if ($null -ne $cim) { [string]$cim.CommandLine } else { "" }
    if ($cmd -like "*$MatchStr*" -or $proc.ProcessName -like "python*") {
        return $pidInt
    }
    return $null
}

$Specs = @(
    @{
        Name    = "Engine 1 (1h 6.0x Cascade + Carry)"
        PidFile = (Join-Path $LockDir "engine1_hourly.pid")
        OutLog  = (Join-Path $LogDir "engine1_hourly.out.log")
        ErrLog  = (Join-Path $LogDir "engine1_hourly.err.log")
        Match   = "run_phase5_max_profit_soak.py"
        Exe     = $PyHourly
        Args    = @(
            "scripts/hyperliquid_rv/run_phase5_max_profit_soak.py",
            "--loop",
            "--shadow-only",
            "--target-leverage", "6.0",
            "--enable-idle-carry",
            "--shadow-equity", "$ShadowEquity",
            "--state-dir", "data/hyperliquid_rv/mainnet_shadow_hourly/state",
            "--scorecard-json", "data/hyperliquid_rv/mainnet_shadow_hourly/soak_scorecard.json",
            "--status-markdown", "docs/hyperliquid_rv/MAINNET_SHADOW_HOURLY_STATUS.md"
        )
    },
    @{
        Name    = "Engine 2 (WS Tape-Verified 120m/480m z=2.50 Cascade)"
        PidFile = (Join-Path $LockDir "engine2_ws.pid")
        OutLog  = (Join-Path $LogDir "engine2_ws.out.log")
        ErrLog  = (Join-Path $LogDir "engine2_ws.err.log")
        Match   = "run_phase5_ws_cascade.py"
        Exe     = $PyWs
        Args    = @(
            "scripts/hyperliquid_rv/run_phase5_ws_cascade.py",
            "--shadow-only",
            "--tape-verify-alo",
            "--window-minutes", "120",
            "--hold-minutes", "480",
            "--z-enter", "2.50",
            "--vol-burst-mult", "1.25",
            "--wick-bounce-bps", "2.0",
            "--max-slots", "3",
            "--target-leverage", "4.5",
            "--shadow-equity", "$ShadowEquity",
            "--state-dir", "data/hyperliquid_rv/mainnet_shadow_ws/state",
            "--scorecard-json", "data/hyperliquid_rv/mainnet_shadow_ws/ws_scorecard.json",
            "--status-markdown", "docs/hyperliquid_rv/MAINNET_SHADOW_WS_STATUS.md"
        )
    }
)

if ($Status) {
    foreach ($s in $Specs) {
        $livePid = Get-LiveDaemonPid $s.PidFile $s.Match
        if ($null -ne $livePid) {
            Write-Host "[shadow_status] RUNNING | $($s.Name) | PID=$livePid | Log=$($s.OutLog)"
        } else {
            Write-Host "[shadow_status] STOPPED | $($s.Name)"
        }
    }
    exit 0
}

foreach ($s in $Specs) {
    $livePid = Get-LiveDaemonPid $s.PidFile $s.Match
    if ($null -ne $livePid) {
        Write-Host "[start_shadow] ALREADY RUNNING | $($s.Name) | PID=$livePid"
        continue
    }
    $p = Start-Process -FilePath $s.Exe `
                       -ArgumentList $s.Args `
                       -WorkingDirectory $RepoRoot `
                       -WindowStyle Hidden `
                       -RedirectStandardOutput $s.OutLog `
                       -RedirectStandardError $s.ErrLog `
                       -PassThru
    Set-Content -Path $s.PidFile -Value "$($p.Id)" -Encoding ASCII
    Write-Host "[start_shadow] STARTED | $($s.Name) | PID=$($p.Id) | Log=$($s.OutLog)"
}

Write-Host "[start_shadow] Mainnet lock verified: live_trading_enabled=false, networks.mainnet.read_only=true"
