# Run the tests with Autograph's factory layout: the user's workspace files are set aside, the
# tests run one after another, the files are put back and their hashes compared. Layouts are
# kept in two folders: Autograph's own under %LOCALAPPDATA%, and the ones the user saved by
# name under Documents (a saved layout that is the user's default would be loaded from there).
#   powershell -ExecutionPolicy Bypass -File tools\run-all-factory.ps1 [-Tests panel,outliner,...] [-Repeat 1]
param([string[]]$Tests = @("panel", "outliner", "render-queue", "sources", "presets", "toolpanel"), [int]$Repeat = 1)
$root = Split-Path -Parent $PSScriptRoot
$Tests = @($Tests | ForEach-Object { $_ -split "," } | Where-Object { $_ })
$ws = Join-Path $env:LOCALAPPDATA "Maxon\Autograph\Workspaces"
$park = Join-Path $env:TEMP "ag4d_ws_park"
$ws2 = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Maxon\Autograph\Workspaces"
$park2 = Join-Path $env:TEMP "ag4d_ws_park_documents"
$has2 = Test-Path $ws2

function Get-Hashes {
    $dirs = @($ws)
    if ($has2) { $dirs += $ws2 }
    $dirs | ForEach-Object { Get-ChildItem $_ -File -ErrorAction SilentlyContinue } | ForEach-Object { "{0} {1}" -f $_.FullName, (Get-FileHash $_.FullName).Hash }
}
$out = @{ panel = "panel"; outliner = "outliner"; "render-queue" = "rq"; sources = "sources"; presets = "presets"; toolpanel = "toolpanel" }

function Wait-Gone {
    for ($i = 0; $i -lt 60; $i++) {
        if (-not (Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited })) { return }
        Start-Sleep -Seconds 1
    }
}

Wait-Gone
if (Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited }) { "Autograph is running; nothing done."; exit 2 }
$before = Get-Hashes
if (Test-Path $park) { Remove-Item $park -Recurse -Force }
New-Item -ItemType Directory -Force $park | Out-Null
Get-ChildItem $ws | Move-Item -Destination $park
if ($has2) {
    if (Test-Path $park2) { Remove-Item $park2 -Recurse -Force }
    New-Item -ItemType Directory -Force $park2 | Out-Null
    Get-ChildItem $ws2 | Move-Item -Destination $park2
}
try {
    foreach ($t in $Tests) {
        for ($r = 1; $r -le $Repeat; $r++) {
            Wait-Gone
            # each run starts from an empty workspace folder
            Get-ChildItem $ws -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
            if ($has2) { Get-ChildItem $ws2 -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force }
            $log = & powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "test-$t.ps1") 2>&1
            $exit = ($log | Select-String "Exit:" | Select-Object -Last 1)
            $rep = Get-Content (Join-Path $root "probes\out\$($out[$t])\report.json") -Raw | ConvertFrom-Json
            $checks = @($rep.checks.PSObject.Properties)
            $failed = @($checks | Where-Object { -not $_.Value.ok } | ForEach-Object { $_.Name })
            "test-$t run $r : $exit | checks $($checks.Count) failed [$($failed -join ',')] errors $(@($rep.errors).Count) finished $($rep.finished)"
            if (@($rep.errors).Count) { $rep.errors | ForEach-Object { "     " + ([string]$_).Substring(0, [Math]::Min(300, ([string]$_).Length)) } }
        }
    }
}
finally {
    Wait-Gone
    Get-ChildItem $ws -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    Get-ChildItem $park | Move-Item -Destination $ws
    if ($has2) {
        Get-ChildItem $ws2 -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
        Get-ChildItem $park2 | Move-Item -Destination $ws2
    }
    $after = Get-Hashes
    "workspace restored, hashes identical: " + (($before -join "|") -eq ($after -join "|"))
}
