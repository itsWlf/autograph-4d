<#
.SYNOPSIS
  Build a release (tools\build-release.ps1) and try each of its two editions in a fresh
  Autograph 2027: the built edition is installed in place of the source, probes\test_release.py
  runs inside Autograph and checks what makes the edition (its name and version, the panels in
  the Panels menu, and replace mode: none of it in the standard edition, all of it and switched
  on in the plus edition). The verdict is printed, and probes\out\release holds
  report_<edition>.json, <edition>.png and report.json (both together).

  Afterwards the source (plugins\autograph_4d) is installed again, whatever happened.
  Your own replace-mode settings are not used: the plus edition keeps its files in
  probes\out\release\store_plus for this run.

  Without -Version this is a trial: the build is called 0.0.0-test and goes to dist\test, so
  that a release waiting in dist\ stays as it is. With -Version the release itself is built
  into dist\ and tried. -NoBuild tries what dist\ already holds, for example just before its
  zips are published. To run a panel's own test on a build, see tools\install-plugin.ps1.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\test-release.ps1
  powershell -ExecutionPolicy Bypass -File tools\test-release.ps1 -Version 0.5.0
  powershell -ExecutionPolicy Bypass -File tools\run-all-factory.ps1 -Tests release      # with the factory layout
#>
param(
    [string]$Version = "",
    [ValidateSet("standard", "plus", "both")][string]$Edition = "both",
    [switch]$NoBuild
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$outDir = Join-Path $root "probes\out\release"
New-Item -ItemType Directory -Force $outDir | Out-Null
Remove-Item (Join-Path $outDir "report.json") -ErrorAction SilentlyContinue

$dist = Join-Path $root "dist"
if (-not $NoBuild) {
    if (-not $Version) { $Version = "0.0.0-test"; $dist = Join-Path $dist "test" }
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "build-release.ps1") -Version $Version -Out $dist
    if ($LASTEXITCODE -ne 0) { "the release was not built; nothing tried"; exit 1 }
}
$editions = if ($Edition -eq "both") { @("standard", "plus") } else { @($Edition) }
$errors = @()
$checks = [ordered]@{}
$finished = $true
$set = @("AG4D_PLUGIN_SOURCE", "AG4D_EXPECT_EDITION", "AG4D_EXPECT_VERSION", "AG4D_TAKEOVER", "AG4D_TAKEOVER_DIR")
try {
    foreach ($e in $editions) {
        ""
        "=== the $e edition"
        $source = Join-Path $dist "$e\autograph_4d"
        $built = Join-Path $source "ap_build.py"
        if (-not (Test-Path -LiteralPath $built)) { $errors += "${e}: not built ($source)"; $finished = $false; continue }
        # the version the build itself names: with -NoBuild it is what dist\ holds
        $named = (Select-String -LiteralPath $built -Pattern '^VERSION = "([^"]*)"').Matches[0].Groups[1].Value
        if ($Version -and $named -ne $Version) { $errors += "${e}: $dist holds version $named, not $Version"; $finished = $false; continue }
        $store = Join-Path $outDir "store_$e"
        if (Test-Path -LiteralPath $store) { Remove-Item -LiteralPath $store -Recurse -Force }
        New-Item -ItemType Directory -Force $store | Out-Null
        $env:AG4D_PLUGIN_SOURCE = $source           # tools\install-plugin.ps1 installs this folder
        $env:AG4D_EXPECT_EDITION = $e
        $env:AG4D_EXPECT_VERSION = $named
        $env:AG4D_TAKEOVER = "default"              # as a user gets it, but with the files below
        $env:AG4D_TAKEOVER_DIR = $store
        $report = Join-Path $outDir "report_$e.json"
        Remove-Item -LiteralPath $report -ErrorAction SilentlyContinue
        & (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_release.py -Install autograph_4d -TimeoutSec 180 |
            Where-Object { $_ -match "Exit:|ran for|Timed out" }
        if (-not (Test-Path -LiteralPath $report)) { $errors += "${e}: no report (Autograph did not run the script)"; $finished = $false; continue }
        $r = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
        if (-not $r.finished) { $finished = $false; $errors += "${e}: the script did not get to its end" }
        foreach ($x in @($r.errors)) { $errors += "${e}: $x" }
        foreach ($p in $r.checks.PSObject.Properties) {
            $checks["${e}: $($p.Name)"] = [ordered]@{ ok = [bool]$p.Value.ok; detail = [string]$p.Value.detail }
            "{0,-48} {1} {2}" -f $p.Name, $p.Value.ok, $(if (-not $p.Value.ok) { $p.Value.detail })
        }
    }
}
finally {
    foreach ($name in $set) { Remove-Item "Env:$name" -ErrorAction SilentlyContinue }
    # the installed plugin is the source's again, not the build that was tried last
    & (Join-Path $PSScriptRoot "install-plugin.ps1") -Name autograph_4d | Select-Object -First 1
}

$all = [ordered]@{ finished = $finished; errors = @($errors); checks = $checks }
[IO.File]::WriteAllText((Join-Path $outDir "report.json"), ($all | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding($false)))
$failed = @($checks.Keys | Where-Object { -not $checks[$_].ok })
""
"--- report"
"finished: $finished   checks: $($checks.Count)   failed: $($failed.Count)"
"ERRORS:"; $errors
if (-not $finished -or $failed.Count -or $errors.Count) { exit 1 }
exit 0
