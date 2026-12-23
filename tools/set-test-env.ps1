# Dot-source before launching Autograph for a test run. Sets process-only environment variables so
# the test instance skips third-party OFX plugins (faster start). Nothing is written to the user's
# Autograph settings; a normal launch by the user is unaffected.
# It also gets caches of its own, empty at the start: a picture that is only right because Autograph still
# has it would hide a fault, and the pictures of a test do not belong into the user's cache. A script
# may empty them with Autograph.app.clearCaches() when AG_TEST_CACHE is set (probes/ng_common.py cold()).
# A folder for each run: Maxon's content service, which Autograph starts, keeps a file of the last one open.
$all = Join-Path $env:TEMP "ag_test_cache"
if (Test-Path $all) { Get-ChildItem $all | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue }
$own = Join-Path $all ([guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force (Join-Path $own "main"), (Join-Path $own "media") | Out-Null
$env:AG_MAIN_DISK_CACHE_PATH = Join-Path $own "main"
$env:AG_MEDIA_DISK_CACHE_PATH = Join-Path $own "media"
$env:AG_TEST_CACHE = $own
$cache = Join-Path $env:LOCALAPPDATA "Maxon\Autograph\cache\OFXLoadCache\Cache_2027_0.xml"
if (Test-Path $cache) {
    $names = Select-String -Path $cache -Pattern '<plugin name="([^"]+)"' -AllMatches |
        ForEach-Object { $_.Matches } | ForEach-Object { $_.Groups[1].Value } | Sort-Object -Unique
    if ($names) { $env:AG_OPENFX_PLUGIN_BLACKLIST = ($names -join ",") }
}
