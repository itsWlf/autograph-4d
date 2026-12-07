<#
.SYNOPSIS
  Install plugins\autograph_4d (which holds all panels), run probes\test_toolpanel.py
  inside a fresh Autograph 2027 and print the verdict: exit line, plugin log, QML warnings from
  the plugin, failed checks. Screenshots and report.json land in probes\out\toolpanel.
  
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
# The Tool Settings panel is not in the Panels menu for now (init.py TOOL_PANEL_ENABLED);
# this variable registers it for the test's Autograph only.
$env:AG4D_TOOL_PANEL = "1"
try {
    & (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_toolpanel.py -Install autograph_4d -TimeoutSec 200
} finally {
    Remove-Item Env:AG4D_TOOL_PANEL -ErrorAction SilentlyContinue
}
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-Object -First 80
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d/qml|qt\.qml' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- report"
$r = Get-Content probes\out\toolpanel\report.json -Raw | ConvertFrom-Json
"finished: $($r.finished)   steps: $($r.steps.Count)"
"ERRORS:"; $r.errors
"CHECKS:"
$r.checks.PSObject.Properties | ForEach-Object { "{0,-28} {1} {2}" -f $_.Name, $_.Value.ok, $(if (-not $_.Value.ok) { $_.Value.detail }) }
