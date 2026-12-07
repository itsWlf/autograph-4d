<#
.SYNOPSIS
  Run a Python script inside a fresh Autograph (--exe_script), wait for it to quit, and
  report how it ended. The script itself must quit Autograph (QCoreApplication.quit).

  Which Autograph: -Version, else the environment variable AG_VERSION, else 2027. Every test
  script goes through here, so "$env:AG_VERSION = '2026'" before a test runs it in
  Autograph 2026 (which the plugin does not support: it registers nothing there).
  -OutDir sends a probe's output somewhere else than probes\out (for example to keep the API
  dump of another version apart).

  Refuses to run while Autograph is open. Backs up and restores the workspace folder.
  Optionally installs plugins\<Install> first.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\run-in-autograph.ps1 -Script probes\probe_api.py
#>
param(
    [Parameter(Mandatory = $true)][string]$Script,
    [string]$Install = "",
    [int]$TimeoutSec = 120,
    [string]$Version = "",
    [string]$OutDir = "",
    [string]$Project = "",
    [switch]$NoInitScripts
)
$ErrorActionPreference = "Stop"

$running = Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited }
if ($running) { Write-Error "Autograph is running (PID $($running.Id -join ', ')). Close it first."; exit 2 }

$Script = (Resolve-Path $Script).Path
if (-not $Version) { $Version = if ($env:AG_VERSION) { $env:AG_VERSION } else { "2027" } }
$exe = "C:\Program Files\Maxon Autograph $Version\bin\Autograph.exe"
if (-not (Test-Path $exe)) { Write-Error "Autograph $Version is not installed ($exe)."; exit 2 }
$wsDir = Join-Path $env:LOCALAPPDATA "Maxon\Autograph\Workspaces"
$wsBackup = Join-Path $env:TEMP "autograph_probe_ws_backup"

if ($Install) { & (Join-Path $PSScriptRoot "install-plugin.ps1") -Name $Install | Out-Null }

if (Test-Path $wsBackup) { Remove-Item $wsBackup -Recurse -Force }
Copy-Item $wsDir $wsBackup -Recurse

$env:AG_PROBE_OUT = if ($OutDir) { (Resolve-Path $OutDir).Path } else { Join-Path (Split-Path -Parent $PSScriptRoot) "probes\out" }
New-Item -ItemType Directory -Force $env:AG_PROBE_OUT | Out-Null
. (Join-Path $PSScriptRoot "set-test-env.ps1")
$start = Get-Date
# --no-activate-window keeps the test instance from taking the focus away from the user.
# Autograph 2026 does not know it and quits with exit code 1 when it is given: a 2026 test
# instance therefore does take the focus.
$launch = @("--exe_script", "`"$Script`"", "--no-splashscreen")
if ([int]$Version -ge 2027) { $launch += "--no-activate-window" }
# -NoInitScripts: Autograph without any start-up script, so without this plugin (to tell
# whether something is the plugin's doing).
if ($NoInitScripts) { $launch += "--no_init_scripts" }
# -Project: handed to the script as AG_PROJECT, for the script to open with Project.open().
# (A project file given to Autograph itself on the command line starts it without a window.)
if ($Project) { $env:AG_PROJECT = (Resolve-Path $Project).Path } else { Remove-Item Env:AG_PROJECT -ErrorAction SilentlyContinue }
Start-Process -FilePath $exe -ArgumentList $launch | Out-Null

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

"Autograph $Version ran for $([int]((Get-Date) - $start).TotalSeconds)s. Output: $env:AG_PROBE_OUT"
Get-Content (Join-Path $env:LOCALAPPDATA "Maxon\Autograph_crash_reporter.log") -ErrorAction SilentlyContinue |
    Select-String "exit code" | ForEach-Object { "Exit: " + $_.Line }
"OFX plugins skipped by blacklist: " + @(Get-Content (Join-Path $env:LOCALAPPDATA "Maxon\Autograph.log") -ErrorAction SilentlyContinue | Select-String -SimpleMatch "blacklist").Count
if ($Install) {
    "--- Autograph.log lines that mention $Install"
    Get-Content (Join-Path $env:LOCALAPPDATA "Maxon\Autograph.log") -ErrorAction SilentlyContinue | Select-String -SimpleMatch $Install | ForEach-Object { $_.Line }
}
