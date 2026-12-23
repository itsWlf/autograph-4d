<#
.SYNOPSIS
  Run a Python script inside a fresh Autograph (--exe_script), wait for it to quit, and
  report how it ended. The script itself must quit Autograph (QCoreApplication.quit).

  Which Autograph: -Version, else the environment variable AG_VERSION, else 2027. Every test
  script goes through here, so "$env:AG_VERSION = '2026'" before a test runs it in
  Autograph 2026 (which the plugin does not support: it registers nothing there).
  -OutDir sends a probe's output somewhere else than probes\out (for example to keep the API
  dump of another version apart).

  Refuses to run while Autograph is open. Copies the user's workspace folder and Autograph's
  Settings folder before the start and puts them back after Autograph quit (also after an
  error or Ctrl+C; a run that was killed outright is put back at the start of the next one,
  or by -RestoreOnly). Optionally installs plugins\<Install> first.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\run-in-autograph.ps1 -Script probes\probe_api.py
#>
param(
    [string]$Script = "",
    [string]$Install = "",
    [int]$TimeoutSec = 120,
    [string]$Version = "",
    [string]$OutDir = "",
    [string]$Project = "",
    [switch]$NoInitScripts,
    [switch]$RestoreOnly
)
$ErrorActionPreference = "Stop"

$running = Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited }
if ($running) { Write-Error "Autograph is running (PID $($running.Id -join ', ')). Close it first."; exit 2 }

$wsDir = Join-Path $env:LOCALAPPDATA "Maxon\Autograph\Workspaces"
# Autograph's settings too: a run changes the last used workspace, the recent files and the
# effect statistics in them, and those are the user's.
$setDir = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Maxon\Autograph\Settings"
# The copies live here while Autograph runs and the folder goes once they are back, so a
# folder that is there at the start is from a run that was killed: it is put back first.
$backup = Join-Path $env:TEMP "ag4d_run_backup"
$folders = @(@($wsDir, "Workspaces"), @($setDir, "Settings"))

# -Stale: the copies are of a run that was killed some time ago. The user may have used
# Autograph since, so what is in the folders now is moved aside, not deleted.
function Restore-UserFolders([switch]$Stale) {
    $aside = Join-Path $env:TEMP ("ag4d_run_replaced_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
    if (-not (Test-Path -LiteralPath (Join-Path $backup "complete"))) {
        # the copying itself was stopped: Autograph never ran, the folders are as they were
        Remove-Item -LiteralPath $backup -Recurse -Force
        return
    }
    foreach ($f in $folders) {
        $saved = Join-Path $backup $f[1]
        if (-not (Test-Path -LiteralPath $saved)) { continue }
        if ($Stale -and (Test-Path -LiteralPath $f[0])) {
            New-Item -ItemType Directory -Force -Path $aside | Out-Null
            Copy-Item -LiteralPath $f[0] -Destination (Join-Path $aside $f[1]) -Recurse
            "  what the $($f[1]) folder held until now is kept in $aside"
        }
        if (Test-Path -LiteralPath $f[0]) { Get-ChildItem -LiteralPath $f[0] -Force | Remove-Item -Recurse -Force }
        else { New-Item -ItemType Directory -Force -Path $f[0] | Out-Null }
        Get-ChildItem -LiteralPath $saved -Force | Copy-Item -Destination $f[0] -Recurse -Force
    }
    Remove-Item -LiteralPath $backup -Recurse -Force
}

if (Test-Path -LiteralPath $backup) {
    $complete = Test-Path -LiteralPath (Join-Path $backup "complete")
    Restore-UserFolders -Stale
    if ($complete) { "put back the workspace and settings folders of a run that was stopped before its end" }
}
if ($RestoreOnly) { exit 0 }
if (-not $Script) { Write-Error "-Script is required."; exit 2 }

$Script = (Resolve-Path -LiteralPath $Script).Path
if (-not $Version) { $Version = if ($env:AG_VERSION) { $env:AG_VERSION } else { "2027" } }
$exe = "C:\Program Files\Maxon Autograph $Version\bin\Autograph.exe"
if (-not (Test-Path -LiteralPath $exe)) { Write-Error "Autograph $Version is not installed ($exe)."; exit 2 }

if ($Install) { & (Join-Path $PSScriptRoot "install-plugin.ps1") -Name $Install | Out-Null }

$env:AG_PROBE_OUT = if ($OutDir) { (Resolve-Path -LiteralPath $OutDir).Path } else { Join-Path (Split-Path -Parent $PSScriptRoot) "probes\out" }
New-Item -ItemType Directory -Force $env:AG_PROBE_OUT | Out-Null
. (Join-Path $PSScriptRoot "set-test-env.ps1")
# Replace mode (ap_takeover.py) is the user's own setting. A run does not follow it, and does not
# touch its files: off, unless the caller asked for it (test-takeover.ps1, or AG4D_TAKEOVER=1
# before a panel's test to run that test on the panels inside Autograph's own).
$takeoverWasSet = Test-Path Env:AG4D_TAKEOVER
if (-not $takeoverWasSet) { $env:AG4D_TAKEOVER = "0" }

# The copies. The marker file says they are complete: only a complete copy is ever put back.
New-Item -ItemType Directory -Force -Path $backup | Out-Null
foreach ($f in $folders) {
    if (Test-Path -LiteralPath $f[0]) { Copy-Item -LiteralPath $f[0] -Destination (Join-Path $backup $f[1]) -Recurse }
}
Set-Content -LiteralPath (Join-Path $backup "complete") -Value (Get-Date -Format o)
$start = Get-Date

# The Autograph processes this run started: started after it, and carrying --exe_script (so an
# Autograph the user opens in the meantime is never stopped).
function Get-Mine {
    Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited -and $_.StartTime -ge $start.AddSeconds(-2) } |
        Where-Object {
            $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId = $($_.Id)" -ErrorAction SilentlyContinue).CommandLine
            -not $cmd -or $cmd -like "*--exe_script*"
        }
}

try {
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
    if ($Project) { $env:AG_PROJECT = (Resolve-Path -LiteralPath $Project).Path } else { Remove-Item Env:AG_PROJECT -ErrorAction SilentlyContinue }
    Start-Process -FilePath $exe -ArgumentList $launch | Out-Null

    $deadline = $start.AddSeconds($TimeoutSec)
    do {
        Start-Sleep -Seconds 1
        $mine = Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited -and $_.StartTime -ge $start.AddSeconds(-2) }
    } while ($mine -and (Get-Date) -lt $deadline)
    if ($mine) { Write-Warning "Timed out; closing the Autograph this script started." }
}
finally {
    # after a time-out, an error or Ctrl+C: the test instance goes before the files come back,
    # or it would write its layout over them when it quits
    $left = @(Get-Mine)
    if ($left.Count) {
        $left | ForEach-Object { $_.CloseMainWindow() | Out-Null }
        Start-Sleep -Seconds 5
        Get-Mine | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
    }
    Restore-UserFolders
    if (-not $takeoverWasSet) { Remove-Item Env:AG4D_TAKEOVER -ErrorAction SilentlyContinue }
}

"Autograph $Version ran for $([int]((Get-Date) - $start).TotalSeconds)s. Output: $env:AG_PROBE_OUT"
Get-Content (Join-Path $env:LOCALAPPDATA "Maxon\Autograph_crash_reporter.log") -ErrorAction SilentlyContinue |
    Select-String "exit code" | ForEach-Object { "Exit: " + $_.Line }
"OFX plugins skipped by blacklist: " + @(Get-Content (Join-Path $env:LOCALAPPDATA "Maxon\Autograph.log") -ErrorAction SilentlyContinue | Select-String -SimpleMatch "blacklist").Count
if ($Install) {
    "--- Autograph.log lines that mention $Install"
    Get-Content (Join-Path $env:LOCALAPPDATA "Maxon\Autograph.log") -ErrorAction SilentlyContinue | Select-String -SimpleMatch $Install | ForEach-Object { $_.Line }
}
