<#
.SYNOPSIS
  Install plugins\autograph_4d, run probes\test_outliner_audio.py inside a fresh Autograph 2027
  and print the verdict: exit line, plugin log, QML warnings from the plugin, failed checks. It
  tries the Outliner's audio tracks and its composition and audio popups. Screenshots and
  report.json land in probes\out\outliner_audio. Needs Autograph 2027.1 (its built-in sound).

  With $env:AG4D_TAKEOVER = "1" the same test runs on the Outliner inside Autograph's own
  Timeline (replace mode, plus edition).
#>
param([string]$Until = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if ($Until) { $env:AG_UNTIL = $Until }
try {
    & (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_outliner_audio.py -Install autograph_4d -TimeoutSec 240
}
finally {
    if ($Until) { Remove-Item Env:AG_UNTIL -ErrorAction SilentlyContinue }
}
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-Object -First 60
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d/qml|qt\.qml' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- report"
$r = Get-Content probes\out\outliner_audio\report.json -Raw | ConvertFrom-Json
"finished: $($r.finished)   steps: $($r.steps.Count)"
"ERRORS:"; $r.errors
"CHECKS:"
$r.checks.PSObject.Properties | ForEach-Object { "{0,-34} {1} {2}" -f $_.Name, $_.Value.ok, $(if (-not $_.Value.ok) { $_.Value.detail }) }
