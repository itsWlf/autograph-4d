<#
.SYNOPSIS
  Install plugins\autograph_4d, run probes\test_masks.py inside a fresh Autograph 2027 and print
  the verdict: exit line, plugin log, QML warnings from the plugin, failed checks. It tries the
  mask box of the Attributes panel (the list in a layer's Mask tab). Screenshots, captures of the
  viewer and report.json land in probes\out\masks. Needs Autograph 2027.1.

  The whole test takes four to eight minutes. In two halves:
    tools\test-masks.ps1 -Until s_switches     (the first eight steps)
    tools\test-masks.ps1 -From s_source        (the scene, then the steps from that one on)
  (Or set AG_UNTIL / AG_FROM in the environment, for tools\run-all-factory.ps1 -Tests masks.)
#>
param([string]$Until = "", [string]$From = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if ($Until) { $env:AG_UNTIL = $Until }
if ($From) { $env:AG_FROM = $From }
try {
    & (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_masks.py -Install autograph_4d -TimeoutSec 480
}
finally {
    if ($Until) { Remove-Item Env:AG_UNTIL -ErrorAction SilentlyContinue }
    if ($From) { Remove-Item Env:AG_FROM -ErrorAction SilentlyContinue }
}
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-Object -First 60
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d/qml|qt\.qml' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- report"
$r = Get-Content probes\out\masks\report.json -Raw | ConvertFrom-Json
"finished: $($r.finished)   steps: $($r.steps.Count)"
"ERRORS:"; $r.errors
"CHECKS:"
$r.checks.PSObject.Properties | ForEach-Object { "{0,-42} {1} {2}" -f $_.Name, $_.Value.ok, $(if (-not $_.Value.ok) { $_.Value.detail }) }
