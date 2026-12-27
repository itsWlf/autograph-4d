<#
.SYNOPSIS
  Install plugins\autograph_4d, run probes\test_palette.py inside a fresh Autograph 2027 and
  print the verdict: exit line, plugin log, failed checks. The palettes, presets and folders of
  the user stay untouched: the test's own files, screenshots and report.json are in
  probes\out\palette.
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:AG4D_PALETTES = Join-Path $root "probes\out\palette\palettes_test.json"
try {
    & (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_palette.py -Install autograph_4d -TimeoutSec 420
}
finally { Remove-Item Env:AG4D_PALETTES -ErrorAction SilentlyContinue }
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-Object -First 60
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d|qt\.qml' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- report"
$r = Get-Content probes\out\palette\report.json -Raw | ConvertFrom-Json
"finished: $($r.finished)   steps: $($r.steps.Count)"
"ERRORS:"; $r.errors
"CHECKS:"
$r.checks.PSObject.Properties | ForEach-Object { "{0,-30} {1} {2}" -f $_.Name, $_.Value.ok, $(if (-not $_.Value.ok) { $_.Value.detail }) }
