<#
.SYNOPSIS
  Install plugins\autograph_4d, run probes\test_viewer.py inside a fresh Autograph 2027 with
  the viewer layout on (AG4D_TAKEOVER=viewer: only Autograph's own Viewer gets a host) and
  print the verdict. Screenshots and report.json land in probes\out\viewer_test; the
  takeover's settings file is written to its "store" folder (the user's stays untouched).
  -Until <step> stops the test after that step (s_start: no layer is made).
#>
param([string]$Until = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$store = Join-Path $root "probes\out\viewer_test\store"
if (Test-Path $store) { Remove-Item $store -Recurse -Force }
New-Item -ItemType Directory -Force $store | Out-Null
$env:AG4D_TAKEOVER = "viewer"
$env:AG4D_TAKEOVER_DIR = $store
if ($Until) { $env:AG_UNTIL = $Until }
try {
    & (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_viewer.py -Install autograph_4d -TimeoutSec 200
}
finally {
    Remove-Item Env:AG4D_TAKEOVER -ErrorAction SilentlyContinue
    Remove-Item Env:AG4D_TAKEOVER_DIR -ErrorAction SilentlyContinue
    Remove-Item Env:AG_UNTIL -ErrorAction SilentlyContinue
}
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-Object -First 80
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d|qt\.qml|Autograph 4D' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- report"
$r = Get-Content probes\out\viewer_test\report.json -Raw | ConvertFrom-Json
"finished: $($r.finished)   steps: $($r.steps.Count)"
"ERRORS:"; $r.errors
"CHECKS:"
$r.checks.PSObject.Properties | ForEach-Object { "{0,-34} {1} {2}" -f $_.Name, $_.Value.ok, $(if (-not $_.Value.ok) { $_.Value.detail }) }
