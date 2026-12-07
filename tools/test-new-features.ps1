<#
.SYNOPSIS
  Install plugins\autograph_4d, run probes\test_new_features.py inside a fresh Autograph 2027
  and print the verdict. It tests what was added after release 0.1.0 (the Presets panel, layer
  presets, switch drags and guide layers, file-name tokens, relative export folders, the
  parenting module) and the ten faults the code review of 2026-12-07 found.
  report.json and the project it saves land in probes\out\new_features.
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
& (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_new_features.py -Install autograph_4d -TimeoutSec 150
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-Object -First 60
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d/qml|qt\.qml' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- report"
$r = Get-Content probes\out\new_features\report.json -Raw | ConvertFrom-Json
"finished: $($r.finished)   steps: $($r.steps.Count)"
"ERRORS:"; $r.errors
"CHECKS:"
$r.checks.PSObject.Properties | ForEach-Object { "{0,-44} {1} {2}" -f $_.Name, $_.Value.ok, $(if (-not $_.Value.ok) { $_.Value.detail }) }
