<#
.SYNOPSIS
  Copy a plugin from plugins\<Name> into Autograph's start-up scripts folder.

.DESCRIPTION
  Autograph runs <Documents>\Maxon\Autograph\Python\<Name>\init.py at start-up. This script
  replaces that folder with a fresh copy of plugins\<Name> (without __pycache__), so the
  installed copy never keeps files you deleted from the source.
  Restart Autograph afterwards for Python changes; QML-only changes can use the panel's
  "Reload QML" button if the panel has one.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\install-plugin.ps1                 # widget_gallery
  powershell -ExecutionPolicy Bypass -File tools\install-plugin.ps1 -Name my_plugin
  powershell -ExecutionPolicy Bypass -File tools\install-plugin.ps1 -Uninstall
#>
param(
    [string]$Name = "widget_gallery",
    [switch]$Uninstall
)
$ErrorActionPreference = "Stop"

$source = Join-Path (Split-Path -Parent $PSScriptRoot) "plugins\$Name"
$scriptsDir = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Maxon\Autograph\Python"
$target = Join-Path $scriptsDir $Name

if ($Uninstall) {
    if (Test-Path $target) { Remove-Item $target -Recurse -Force; "Removed $target" } else { "Not installed: $target" }
    return
}

if (-not (Test-Path (Join-Path $source "init.py"))) { throw "No init.py in $source" }
if (-not (Test-Path $scriptsDir)) { New-Item -ItemType Directory -Force $scriptsDir | Out-Null }

if (Get-Process | Where-Object { $_.ProcessName -match '^Autograph' }) {
    Write-Warning "Autograph is running. Python changes take effect after a restart."
}

if (Test-Path $target) { Remove-Item $target -Recurse -Force }
Copy-Item $source $target -Recurse
Get-ChildItem $target -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
"Installed $Name -> $target"
Get-ChildItem $target -Recurse -File | ForEach-Object { "  " + $_.FullName.Substring($target.Length + 1) }
