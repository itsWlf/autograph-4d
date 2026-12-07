<#
.SYNOPSIS
  Install plugins\autograph_4d (which holds both panels), run probes\test_render_queue.py
  inside a fresh Autograph 2027 and print the verdict: exit line, plugin log, QML warnings from
  the plugin, failed checks. Screenshots and report.json land in probes\out\rq.
  The test renders a few frames into %TEMP%\ag_rq_test.
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
& (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_render_queue.py -Install autograph_4d -TimeoutSec 200
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-Object -First 80
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d/qml|qt\.qml' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- report"
$r = Get-Content probes\out\rq\report.json -Raw | ConvertFrom-Json
"finished: $($r.finished)   steps: $($r.steps.Count)"
"ERRORS:"; $r.errors
"CHECKS:"
$r.checks.PSObject.Properties | ForEach-Object { "{0,-28} {1} {2}" -f $_.Name, $_.Value.ok, $(if (-not $_.Value.ok) { $_.Value.detail }) }
