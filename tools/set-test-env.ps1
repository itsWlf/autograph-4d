# Dot-source before launching Autograph for a test run. Sets process-only environment variables so
# the test instance skips third-party OFX plugins (faster start). Nothing is written to the user's
# Autograph settings; a normal launch by the user is unaffected.
$cache = Join-Path $env:LOCALAPPDATA "Maxon\Autograph\cache\OFXLoadCache\Cache_2027_0.xml"
if (Test-Path $cache) {
    $names = Select-String -Path $cache -Pattern '<plugin name="([^"]+)"' -AllMatches |
        ForEach-Object { $_.Matches } | ForEach-Object { $_.Groups[1].Value } | Sort-Object -Unique
    if ($names) { $env:AG_OPENFX_PLUGIN_BLACKLIST = ($names -join ",") }
}
