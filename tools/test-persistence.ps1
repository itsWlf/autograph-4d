<#
.SYNOPSIS
  Install plugins\autograph_4d, run probes\test_persistence.py inside a fresh Autograph 2027
  and print the verdict: exit line, plugin log, failed checks. It tests what the panels keep
  in the workspace and project files (through a real workspace switch and a real save and
  reopen), which is where Autograph ended when a panel had saved a text.
  report.json and the saved project land in probes\out\persistence.
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
& (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_persistence.py -Install autograph_4d -TimeoutSec 120
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-Object -First 60
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d/qml|qt\.qml' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- report"
$r = Get-Content probes\out\persistence\report.json -Raw | ConvertFrom-Json
"finished: $($r.finished)   steps: $($r.steps.Count)"
"ERRORS:"; $r.errors
"CHECKS:"
$r.checks.PSObject.Properties | ForEach-Object { "{0,-28} {1} {2}" -f $_.Name, $_.Value.ok, $(if (-not $_.Value.ok) { $_.Value.detail }) }
