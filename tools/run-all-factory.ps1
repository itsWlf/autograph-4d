# Run the tests with Autograph's factory layout: the user's workspace files are set aside, the
# tests run one after another, the files are put back and their hashes compared. Layouts are
# kept in two folders: Autograph's own under %LOCALAPPDATA%, and the ones the user saved by
# name under Documents (a saved layout that is the user's default would be loaded from there).
#   powershell -ExecutionPolicy Bypass -File tools\run-all-factory.ps1 [-Tests panel,outliner,...] [-Repeat 1]
# -Script probes\x.py runs that one script instead of tests (a probe that needs the factory layout),
# with the plugin installed.
# -RestoreOnly puts back what an interrupted run left set aside and starts nothing.
#
# The user's files always go back: in the finally block (also after an error or Ctrl+C), and,
# when this script was killed outright, at the start of the next run, before anything else
# (park folders that still hold files are never deleted). Two runs at once are refused.
param([string[]]$Tests = @("panel", "outliner", "render-queue", "sources", "presets", "toolpanel"), [int]$Repeat = 1,
      [string]$Script = "", [int]$TimeoutSec = 200, [switch]$RestoreOnly)
$root = Split-Path -Parent $PSScriptRoot
$Tests = @($Tests | ForEach-Object { $_ -split "," } | Where-Object { $_ })
if ($Script) { $Tests = @("script") }
$ws = Join-Path $env:LOCALAPPDATA "Maxon\Autograph\Workspaces"
$park = Join-Path $env:TEMP "ag4d_ws_park"
$ws2 = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Maxon\Autograph\Workspaces"
$park2 = Join-Path $env:TEMP "ag4d_ws_park_documents"
$settings = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Maxon\Autograph\Settings\com.leftangle.AppLib.AutographAppSettings.json"
$settingsKeep = Join-Path $env:TEMP "ag4d_factory_appsettings.json"
$lock = Join-Path $env:TEMP "ag4d_factory.lock"
$pairs = @(@($park, $ws, "workspaces"), @($park2, $ws2, "workspaces_documents"))

$out = @{ panel = "panel"; outliner = "outliner"; "render-queue" = "rq"; sources = "sources"; presets = "presets"; toolpanel = "toolpanel"; takeover = "takeover_test"
          release = "release"; viewer = "viewer_test"; palette = "palette"; "outliner-audio" = "outliner_audio"; masks = "masks"
          "ng-panel" = "test_ng_panel.txt"; "ng-project" = "test_ng_project.txt"; "ng-graph" = "test_ng_graph.txt"; script = "" }

function Get-Hashes {
    foreach ($d in @($ws, $ws2)) {
        if (-not (Test-Path -LiteralPath $d)) { continue }
        Get-ChildItem -LiteralPath $d -File -Recurse -Force -ErrorAction SilentlyContinue |
            Sort-Object FullName | ForEach-Object { "{0} {1}" -f $_.FullName, (Get-FileHash -LiteralPath $_.FullName).Hash }
    }
}

function Test-Running {
    [bool](Get-Process | Where-Object { $_.ProcessName -match '^Autograph' -and -not $_.HasExited })
}

function Wait-Gone {
    for ($i = 0; $i -lt 60; $i++) {
        if (-not (Test-Running)) { return }
        Start-Sleep -Seconds 1
    }
}

# Moves everything in a park folder back to its place. What the tests left there under the
# same name is moved aside (to %TEMP%\ag4d_ws_replaced_<time>), never deleted, and the park
# folder is removed only when it is empty.
function Restore-Park($from, $to, $what) {
    if (-not (Test-Path -LiteralPath $from)) { return }
    $items = @(Get-ChildItem -LiteralPath $from -Force)
    if ($items.Count) { New-Item -ItemType Directory -Force -Path $to | Out-Null }
    $aside = Join-Path $env:TEMP ("ag4d_ws_replaced_" + (Get-Date -Format "yyyyMMdd_HHmmss") + "\" + $what)
    foreach ($it in $items) {
        $dest = Join-Path $to $it.Name
        if (Test-Path -LiteralPath $dest) {
            New-Item -ItemType Directory -Force -Path $aside | Out-Null
            Move-Item -LiteralPath $dest -Destination (Join-Path $aside $it.Name) -Force -ErrorAction Stop
        }
        Move-Item -LiteralPath $it.FullName -Destination $dest -ErrorAction Stop
    }
    if (Test-Path -LiteralPath $aside) { "  the tests' own files of the same names went to $aside" }
    if (-not @(Get-ChildItem -LiteralPath $from -Force).Count) { Remove-Item -LiteralPath $from -Recurse -Force }
}

# A run that was stopped before its end left the user's files in the park folders and the
# settings file in $settingsKeep, and maybe run-in-autograph.ps1's copies: they go back first.
function Restore-Interrupted {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run-in-autograph.ps1") -RestoreOnly
    foreach ($p in $pairs) {
        if (Test-Path -LiteralPath $p[0]) {
            if (@(Get-ChildItem -LiteralPath $p[0] -Force).Count) { "putting back the files of an interrupted run: $($p[0])" }
            Restore-Park $p[0] $p[1] $p[2]
            if (Test-Path -LiteralPath $p[0]) { throw "$($p[0]) still holds files: put them back by hand, nothing else was done" }
        }
    }
    if (Test-Path -LiteralPath $settingsKeep) {
        Copy-Item -LiteralPath $settingsKeep -Destination $settings -Force -ErrorAction Stop
        Remove-Item -LiteralPath $settingsKeep -Force
        "put back from an interrupted run: the settings file"
    }
}

Wait-Gone
if (Test-Running) { "Autograph is running; nothing done."; exit 2 }

# One run at a time: the lock folder holds the PID of the run that owns it and, on a second
# line, when that process started (after a restart of the computer another process may have
# the same PID: only the same PID with the same start is the owner).
try { New-Item -ItemType Directory -Path $lock -ErrorAction Stop | Out-Null }
catch {
    $owner = @(Get-Content -LiteralPath (Join-Path $lock "pid") -ErrorAction SilentlyContinue)
    $old = if ($owner.Count) { $owner[0] } else { "" }
    $alive = $false
    if ($old -match '^\d+$') {
        $proc = Get-Process -Id ([int]$old) -ErrorAction SilentlyContinue
        $alive = $proc -and ($owner.Count -lt 2 -or "$($proc.StartTime.ToFileTimeUtc())" -eq $owner[1])
    }
    if ($alive) {
        "Another run-all-factory.ps1 is running (PID $old; lock $lock); nothing done."
        exit 2
    }
    "taking over the lock of a run that was stopped (PID $old)"
}
Set-Content -LiteralPath (Join-Path $lock "pid") -Value @("$PID", "$((Get-Process -Id $PID).StartTime.ToFileTimeUtc())")

if ($RestoreOnly) {
    $code = 0
    try {
        Restore-Interrupted
        "restore only: nothing of an interrupted run is left set aside"
    }
    catch { "ERROR: $($_.Exception.Message)"; $code = 3 }
    finally { Remove-Item -LiteralPath $lock -Recurse -Force -ErrorAction SilentlyContinue }
    exit $code
}

$parked = $false
$userNames = @{}       # what was in the two folders before the run, by folder
$code = 0
try {
    Restore-Interrupted
    $before = @(Get-Hashes)

    # The settings name the layout used last. With the user's layouts set aside that name can
    # point at a layout that is not there, so for these runs it is "Default": every run then
    # starts the same way, whatever the user used last. The file is put back at the end.
    if (Test-Path -LiteralPath $settings) {
        Copy-Item -LiteralPath $settings -Destination $settingsKeep -Force -ErrorAction Stop
        $text = [IO.File]::ReadAllText($settings)
        $text = [regex]::Replace($text, '("lastUsedWorkspace"\s*:\s*)"[^"]*"', '$1"Default"')
        [IO.File]::WriteAllText($settings, $text, (New-Object Text.UTF8Encoding($false)))
    }

    # All names first: the finally block tells the user's files from the tests' by them.
    foreach ($p in $pairs) {
        $userNames[$p[1]] = @{}
        if (Test-Path -LiteralPath $p[1]) { Get-ChildItem -LiteralPath $p[1] -Force | ForEach-Object { $userNames[$p[1]][$_.Name] = $true } }
    }
    $parked = $true
    foreach ($p in $pairs) {
        if (-not $userNames[$p[1]].Count) { continue }
        New-Item -ItemType Directory -Force -Path $p[0] | Out-Null
        foreach ($it in @(Get-ChildItem -LiteralPath $p[1] -Force)) {
            Move-Item -LiteralPath $it.FullName -Destination (Join-Path $p[0] $it.Name) -ErrorAction Stop
        }
    }

    foreach ($t in $Tests) {
        if (-not $out.ContainsKey($t)) { "unknown test '$t' (known: $(($out.Keys | Where-Object { $_ -ne 'script' } | Sort-Object) -join ', '))"; $code = 1; continue }
        for ($r = 1; $r -le $Repeat; $r++) {
            Wait-Gone
            if (Test-Running) { "test-$t run $r : Autograph is still running; not started"; $code = 1; continue }
            # each run starts from an empty workspace folder (only the tests' files are in there now)
            foreach ($p in $pairs) { Get-ChildItem -LiteralPath $p[1] -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force }
            $started = Get-Date
            if ($t -eq "script") {
                $said = @(& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run-in-autograph.ps1") -Script $Script -Install autograph_4d -TimeoutSec $TimeoutSec 2>&1)
                if ($said -match "ran for") { $said | Where-Object { $_ -match "Exit:|ran for|Timed out" } }
                else {
                    # Autograph was not started (it refused, or the launcher broke off): all it said
                    "the script did not run:"
                    $said | ForEach-Object { "   $_" }
                    $code = 1
                }
                continue
            }
            $log = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "test-$t.ps1") 2>&1
            $exit = ($log | Select-String "Exit:" | Select-Object -Last 1)
            $res = Join-Path $root "probes\out\$($out[$t])"
            if ($out[$t] -notlike "*.txt") { $res = Join-Path $res "report.json" }
            $item = Get-Item -LiteralPath $res -ErrorAction SilentlyContinue
            if (-not $item -or $item.LastWriteTime -lt $started) {
                # Autograph loaded no script, or died before the first write: an older result must not count
                "test-$t run $r : $exit | NO NEW RESULT in $res"
                $code = 1
                continue
            }
            if ($out[$t] -like "*.txt") {
                # the Node Graph tests write lines, not a report: "ok" / "FAIL" for each check, then
                # "ALL OK" or "FAILED: ...", then "DONE" once the project is closed
                $lines = @(Get-Content -LiteralPath $res)
                $bad = @($lines | Where-Object { $_ -match '^FAIL ' } | ForEach-Object { ($_ -split ' ', 3)[1..2] -join ' ' })
                $verdict = $lines | Where-Object { $_ -match '^(ALL OK|FAILED:)' } | Select-Object -Last 1
                if (-not $verdict) { $verdict = "none, the script broke off; last line: " + ($lines | Select-Object -Last 1) }
                if ($bad.Count -or $verdict -ne "ALL OK") { $code = 1 }
                "test-$t run $r : $exit | checks $(@($lines | Where-Object { $_ -match '^(ok  |FAIL) ' }).Count) failed [$($bad -join ' | ')] verdict: $verdict"
                continue
            }
            $rep = Get-Content -LiteralPath $res -Raw | ConvertFrom-Json
            $checks = @($rep.checks.PSObject.Properties)
            $failed = @($checks | Where-Object { -not $_.Value.ok } | ForEach-Object { $_.Name })
            if ($failed.Count -or @($rep.errors).Count -or -not $rep.finished) { $code = 1 }
            "test-$t run $r : $exit | checks $($checks.Count) failed [$($failed -join ',')] errors $(@($rep.errors).Count) finished $($rep.finished)"
            if (@($rep.errors).Count) { $rep.errors | ForEach-Object { "     " + ([string]$_).Substring(0, [Math]::Min(300, ([string]$_).Length)) } }
        }
    }
}
catch {
    "ERROR: $($_.Exception.Message)"
    $code = 3
}
finally {
    Wait-Gone
    if (Test-Running) { "WARNING: an Autograph is still running; it may write its layout over the files put back now when it quits." }
    $restored = $true
    if ($parked) {
        foreach ($p in $pairs) {
            try {
                # What the tests made in the folder goes, the user's files come back from the park
                # folder. A user's file that is still in its place (the parking stopped half-way)
                # has a name of the user's and no copy in the park folder: it stays.
                $names = $userNames[$p[1]]
                Get-ChildItem -LiteralPath $p[1] -Force -ErrorAction SilentlyContinue |
                    Where-Object { -not $names.ContainsKey($_.Name) -or (Test-Path -LiteralPath (Join-Path $p[0] $_.Name)) } |
                    Remove-Item -Recurse -Force -ErrorAction Stop
                Restore-Park $p[0] $p[1] $p[2]
            }
            catch { "ERROR putting back $($p[1]): $($_.Exception.Message) (the files are still in $($p[0]); the next run puts them back)"; $restored = $false }
        }
    }
    if (Test-Path -LiteralPath $settingsKeep) {
        try { Copy-Item -LiteralPath $settingsKeep -Destination $settings -Force -ErrorAction Stop; Remove-Item -LiteralPath $settingsKeep -Force }
        catch { "ERROR putting back the settings file: $($_.Exception.Message) (kept in $settingsKeep)"; $restored = $false }
    }
    if ($null -ne $before) {
        $same = ($before -join "|") -eq (@(Get-Hashes) -join "|")
        "workspace restored, hashes identical: $same"
        if (-not $same) { $restored = $false }
    }
    if (-not $restored -and $code -lt 3) { $code = 3 }
    Remove-Item -LiteralPath $lock -Recurse -Force -ErrorAction SilentlyContinue
}
exit $code
