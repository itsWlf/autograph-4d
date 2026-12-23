<#
.SYNOPSIS
  Install plugins\autograph_4d, run probes\test_ng_graph.py inside a fresh Autograph 2027 and
  print the verdict. It converts compositions into
  node graphs and compares the pictures, then edits, folders, undo, save and reopen.
  The result is probes\out\test_ng_graph.txt: one line for each check, then "ALL OK" or
  "FAILED: ...", then "DONE".
#>
param([string]$Scenes = "", [int]$TimeoutSec = 420)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$txt = Join-Path $root "probes\out\test_ng_graph.txt"
if (Test-Path $txt) { Remove-Item $txt -Force }     # a run that loads nothing must not leave the last result
# The whole test takes longer than one run allows: name the scenes to run (see "Tests" in
# references\docs\node-graph.md), for example -Scenes "plain,tbm,mask,time". A part needs the scene
# it builds on in the same run: "plain,dead", "plain,group", "folders,save", "folders,outside".
if ($Scenes) { $env:NG_SCENES = $Scenes }
& (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script probes\test_ng_graph.py -Install autograph_4d -TimeoutSec $TimeoutSec
"--- plugin log"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph-autograph_4d.log" -ErrorAction SilentlyContinue | Select-String -SimpleMatch "node graph" | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- QML warnings from the plugin"
Get-Content "$env:LOCALAPPDATA\Maxon\Autograph.log" | Select-String -Pattern 'autograph_4d/qml|qt\.qml' | Select-Object -First 40 | ForEach-Object { $_.Line }
"--- result"
if (-not (Test-Path $txt)) { "NO RESULT: the script did not run"; exit 1 }
$lines = Get-Content $txt
"checks: $(@($lines | Where-Object { $_ -match '^(ok  |FAIL) ' }).Count)"
$lines | Where-Object { $_ -match '^FAIL ' -or $_ -match 'Traceback' }
# the verdict line comes before the last one ("DONE", written once the project is closed)
$verdict = $lines | Where-Object { $_ -match '^(ALL OK|FAILED:)' } | Select-Object -Last 1
if (-not $verdict) { "VERDICT: none, the script broke off. LAST LINE: " + ($lines | Select-Object -Last 1); exit 1 }
"VERDICT: $verdict"
if ($verdict -ne "ALL OK") { exit 1 }
