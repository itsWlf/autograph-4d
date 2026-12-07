<#
.SYNOPSIS
  Run a Python script inside a fresh Autograph 2027 (--exe_script), wait for it to quit, and
  report how it ended. The script itself must quit Autograph (QCoreApplication.quit).

  Refuses to run while Autograph is open. Backs up and restores the workspace folder.
  Optionally installs plugins\<Install> first.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\run-in-autograph.ps1 -Script probes\probe_api.py
#>
param(
    [Parameter(Mandatory = $true)][string]$Script,
    [string]$Install = "",
    [int]$TimeoutSec = 120
)
$ErrorActionPreference = "Stop"

$running = Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited }
if ($running) { Write-Error "Autograph is running (PID $($running.Id -join ', ')). Close it first."; exit 2 }

$Script = (Resolve-Path $Script).Path
$exe = "C:\Program Files\Maxon Autograph 2027\bin\Autograph.exe"
$wsDir = Join-Path $env:LOCALAPPDATA "Maxon\Autograph\Workspaces"
$wsBackup = Join-Path $env:TEMP "autograph_probe_ws_backup"

if ($Install) { & (Join-Path $PSScriptRoot "install-plugin.ps1") -Name $Install | Out-Null }

if (Test-Path $wsBackup) { Remove-Item $wsBackup -Recurse -Force }
Copy-Item $wsDir $wsBackup -Recurse

$env:AG_PROBE_OUT = Join-Path (Split-Path -Parent $PSScriptRoot) "probes\out"
New-Item -ItemType Directory -Force $env:AG_PROBE_OUT | Out-Null
. (Join-Path $PSScriptRoot "set-test-env.ps1")
$start = Get-Date
# --no-activate-window keeps the test instance from taking the focus away from the user.
Start-Process -FilePath $exe -ArgumentList @("--exe_script", "`"$Script`"", "--no-splashscreen", "--no-activate-window") | Out-Null

$deadline = $start.AddSeconds($TimeoutSec)
do {
    Start-Sleep -Seconds 1
    $mine = Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited -and $_.StartTime -ge $start.AddSeconds(-2) }
} while ($mine -and (Get-Date) -lt $deadline)

if ($mine) {
    Write-Warning "Timed out; closing the Autograph this script started."
    $mine | ForEach-Object { $_.CloseMainWindow() | Out-Null }
    Start-Sleep -Seconds 5
    Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited -and $_.StartTime -ge $start.AddSeconds(-2) } | Stop-Process -Force
}

Remove-Item $wsDir -Recurse -Force
Copy-Item $wsBackup $wsDir -Recurse

"Autograph ran for $([int]((Get-Date) - $start).TotalSeconds)s. Output: $env:AG_PROBE_OUT"
Get-Content (Join-Path $env:LOCALAPPDATA "Maxon\Autograph_crash_reporter.log") -ErrorAction SilentlyContinue |
    Select-String "exit code" | ForEach-Object { "Exit: " + $_.Line }
"OFX plugins skipped by blacklist: " + @(Get-Content (Join-Path $env:LOCALAPPDATA "Maxon\Autograph.log") -ErrorAction SilentlyContinue | Select-String -SimpleMatch "blacklist").Count
if ($Install) {
    "--- Autograph.log lines that mention $Install"
    Get-Content (Join-Path $env:LOCALAPPDATA "Maxon\Autograph.log") -ErrorAction SilentlyContinue | Select-String -SimpleMatch $Install | ForEach-Object { $_.Line }
}
