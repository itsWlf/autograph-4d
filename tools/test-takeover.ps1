<#
.SYNOPSIS
  Install plugins\autograph_4d, run probes\test_takeover.py inside a fresh Autograph 2027 with
  replace mode on (AG4D_TAKEOVER=1: Autograph's own Timeline, Inspector, Project panel and
  Render Manager show the plugin's panels) and print the verdict. Screenshots and report.json
  land in probes\out\takeover_test; the takeover's two files are written to its "store"
  folder (the user's stay untouched).
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$store = Join-Path $root "probes\out\takeover_test\store"
if (Test-Path $store) { Remove-Item $store -Recurse -Force }
New-Item -ItemType Directory -Force $store | Out-Null
$env:AG4D_TAKEOVER = "1"
$env:AG4D_TAKEOVER_DIR = $store
try {
    & (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_takeover.py -Install autograph_4d -TimeoutSec 300
}
finally {
    Remove-Item Env:AG4D_TAKEOVER -ErrorAction SilentlyContinue
    Remove-Item Env:AG4D_TAKEOVER_DIR -ErrorAction SilentlyContinue
}
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-Object -First 80
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d|qt\.qml|Autograph 4D' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- report"
$r = Get-Content probes\out\takeover_test\report.json -Raw | ConvertFrom-Json
"finished: $($r.finished)   steps: $($r.steps.Count)"
"ERRORS:"; $r.errors
"CHECKS:"
$r.checks.PSObject.Properties | ForEach-Object { "{0,-30} {1} {2}" -f $_.Name, $_.Value.ok, $(if (-not $_.Value.ok) { $_.Value.detail }) }
