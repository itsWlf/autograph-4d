<#
.SYNOPSIS
  Build a release of the plugin in its two editions (tools\build_release.py does the work):

    dist\autograph_4d_<version>.zip        Autograph 4D: the panels
    dist\autograph_4d_plus_<version>.zip   Autograph 4D+: the panels and replace mode (the "4D"
                                           button in Autograph's own panels)

  Both hold one folder, autograph_4d, for Documents\Maxon\Autograph\Python. The two editions
  unpacked are in dist\standard and dist\plus, and the checksums in dist\SHA256SUMS.txt.
  Autograph is not started. tools\test-release.ps1 builds and then tries both in Autograph.

  The Python that runs it: Autograph's own (-Version of Autograph, else AG_VERSION, else 2027),
  else "python" on the PATH. Any Python 3.9 or newer does.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\build-release.ps1 -Version 0.5.0
  powershell -ExecutionPolicy Bypass -File tools\build-release.ps1              # the tag at HEAD names the version
  powershell -ExecutionPolicy Bypass -File tools\build-release.ps1 -Version 0.5.0 -Edition plus
#>
param(
    [string]$Version = "",
    [ValidateSet("standard", "plus", "both")][string]$Edition = "both",
    [string]$Out = "",
    [string]$Autograph = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

if (-not $Autograph) { $Autograph = if ($env:AG_VERSION) { $env:AG_VERSION } else { "2027" } }
$python = "C:\Program Files\Maxon Autograph $Autograph\bin\autograph-python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $found = Get-Command python -ErrorAction SilentlyContinue
    if (-not $found) { Write-Error "No Python: neither Autograph $Autograph's ($python) nor one on the PATH."; exit 2 }
    $python = $found.Source
}

$arguments = @((Join-Path $PSScriptRoot "build_release.py"), "--edition", $Edition)
if ($Version) { $arguments += @("--version", $Version) }
if ($Out) { $arguments += @("--out", $Out) }
& $python @arguments
exit $LASTEXITCODE
