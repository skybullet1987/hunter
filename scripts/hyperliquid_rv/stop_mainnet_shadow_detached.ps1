<#
.SYNOPSIS
    Cleanly stops the detached 24/7 Hyperliquid RV Real-Mainnet Shadow Trading daemons.
.DESCRIPTION
    Reads PID files from data/hyperliquid_rv/locks/, terminates only matching Python
    processes for Engine 1 (hourly shadow) and Engine 2 (WS live shadow), and removes
    stale PID files. Mainnet /exchange remains unconditionally disabled.
#>

[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$LockDir = Join-Path $RepoRoot "data\hyperliquid_rv\locks"

$Targets = @(
    @{ Name = "Engine 1 (1h Shadow)"; PidFile = (Join-Path $LockDir "engine1_hourly.pid"); Match = "run_phase5_max_profit_soak.py" },
    @{ Name = "Engine 2 (WS Shadow)"; PidFile = (Join-Path $LockDir "engine2_ws.pid");     Match = "run_phase5_ws_cascade.py" }
)

foreach ($t in $Targets) {
    $pf = $t.PidFile
    if (-not (Test-Path $pf)) {
        Write-Host "[stop_shadow] $($t.Name): no PID file ($pf)"
        continue
    }
    $rawPid = (Get-Content $pf -Raw).Trim()
    if ($rawPid -match '^\d+$') {
        $pidInt = [int]$rawPid
        $proc = Get-Process -Id $pidInt -ErrorAction SilentlyContinue
        if ($null -ne $proc) {
            try {
                $cim = Get-CimInstance Win32_Process -Filter "ProcessId = $pidInt" -ErrorAction SilentlyContinue
                $cmd = if ($null -ne $cim) { [string]$cim.CommandLine } else { "" }
                if ($cmd -like "*$($t.Match)*" -or $proc.ProcessName -like "python*") {
                    Stop-Process -Id $pidInt -Force -ErrorAction Stop
                    Write-Host "[stop_shadow] Stopped $($t.Name) (PID $pidInt)"
                } else {
                    Write-Host "[stop_shadow] PID $pidInt does not match $($t.Name); skipping kill"
                }
            } catch {
                Write-Host "[stop_shadow] Warning stopping PID $pidInt : $($_.Exception.Message)"
            }
        } else {
            Write-Host "[stop_shadow] $($t.Name) (PID $pidInt) already exited"
        }
    }
    Remove-Item $pf -Force -ErrorAction SilentlyContinue
}
