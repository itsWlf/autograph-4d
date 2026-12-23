<#
.SYNOPSIS
  Install plugins\autograph_4d, run probes\test_ng_panel.py inside a fresh Autograph 2027 and
  print the verdict. It drives the Node Graph panel
  with mouse and key events; captures land in probes\out\ng_panel.
  The result is probes\out\test_ng_panel.txt: one line for each check, then "ALL OK" or
  "FAILED: ...", then "DONE".
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$txt = Join-Path $root "probes\out\test_ng_panel.txt"
if (Test-Path $txt) { Remove-Item $txt -Force }     # a run that loads nothing must not leave the last result
& (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_ng_panel.py -Install autograph_4d -TimeoutSec 420
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-String -SimpleMatch "node graph" | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d/qml|qt\.qml' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- result"
if (-not (Test-Path $txt)) { "NO RESULT: the script did not run"; exit 1 }
$lines = Get-Content $txt
"checks: $(@($lines | Where-Object { $_ -match '^(ok  |FAIL) ' }).Count)"
$lines | Where-Object { $_ -match '^FAIL ' -or $_ -match 'Traceback' }
# the verdict line comes before the last one ("DONE", written once the project is closed)
$verdict = $lines | Where-Object { $_ -match '^(ALL OK|FAILED:)' } | Select-Object -Last 1
if (-not $verdict) { "VERDICT: none, the script broke off. LAST LINE: " + ($lines | Select-Object -Last 1); exit 1 }
"VERDICT: $verdict"
if ($verdict -ne "ALL OK") { exit 1 }
