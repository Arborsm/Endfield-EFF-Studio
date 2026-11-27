param(
  [string]$Output = "dist/efmi-to-eff-converter"
)
$ErrorActionPreference = 'Stop'
$root = Resolve-Path "$PSScriptRoot/.."
Push-Location $root
try {
  python -m PyInstaller --noconfirm --clean --windowed --name efmi-to-eff-converter tools/convert_gui.py
  if (Test-Path $Output) { Remove-Item -Recurse -Force $Output }
  New-Item -ItemType Directory -Force $Output | Out-Null
  Copy-Item -Recurse dist/efmi-to-eff-converter/* $Output
  Copy-Item -Recurse tools "$Output/tools"
  Copy-Item -Recurse config "$Output/config"
  Copy-Item README.md "$Output/README.txt" -ErrorAction SilentlyContinue
  Write-Host "Release written to $Output"
  Write-Host "Note: this build still requires Blender 5.2 at the configured path. bpy-module backend is experimental."
} finally { Pop-Location }
