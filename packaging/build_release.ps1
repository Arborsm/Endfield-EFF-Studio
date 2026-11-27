param(
  [string]$Output = "release/efmi-to-eff-converter",
  [switch]$Zip,
  [string]$AddonSource = "$env:APPDATA\Blender Foundation\Blender\5.2\scripts\addons\EFF_Blender"
)
$ErrorActionPreference = 'Stop'
$root = Resolve-Path "$PSScriptRoot/.."
Push-Location $root
try {
  python -m PyInstaller --noconfirm --clean --onefile --console --name efmi-converter-cli `
    --hidden-import=configparser --hidden-import=dataclasses --hidden-import=ast `
    --hidden-import=numpy tools/convert_mod.py
  python -m PyInstaller --noconfirm --clean --onefile --windowed --name efmi-to-eff-converter `
    --exclude-module PySide6.QtWebEngine --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtPdf --exclude-module PySide6.QtPdfWidgets `
    --exclude-module PySide6.Qt3DCore --exclude-module PySide6.Qt3DRender --exclude-module PySide6.Qt3DInput `
    --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtMultimediaWidgets `
    --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQuickWidgets `
    --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization `
    tools/convert_gui.py
  if (Test-Path $Output) { Remove-Item -Recurse -Force $Output }
  New-Item -ItemType Directory -Force $Output | Out-Null
  Copy-Item dist/efmi-converter-cli.exe $Output/
  Copy-Item dist/efmi-to-eff-converter.exe $Output/
  robocopy tools "$Output/tools" /E /XD __pycache__ /XF *.pyc | Out-Host
  if ($LASTEXITCODE -ge 8) { throw "robocopy tools failed with exit code $LASTEXITCODE" }
  $global:LASTEXITCODE = 0
  Copy-Item -Recurse config "$Output/config"
  New-Item -ItemType Directory -Force "$Output/reference/upstream" | Out-Null
  Copy-Item -Recurse reference/upstream/EFF-blender "$Output/reference/upstream/EFF-blender"

  if (-not (Test-Path $AddonSource)) {
    throw "EFF_Blender addon source not found: $AddonSource"
  }
  New-Item -ItemType Directory -Force "$Output/addon-scripts/addons" | Out-Null
  robocopy $AddonSource "$Output/addon-scripts/addons/EFF_Blender" /E /XD __pycache__ /XF *.pyc | Out-Host
  if ($LASTEXITCODE -ge 8) { throw "robocopy failed with exit code $LASTEXITCODE" }
  $global:LASTEXITCODE = 0

  Copy-Item README.md "$Output/README.txt" -ErrorAction SilentlyContinue
  if ($Zip) {
    $zipPath = "$Output.zip"
    if (Test-Path $zipPath) { Remove-Item -Force $zipPath }
    Compress-Archive -Path "$Output/*" -DestinationPath $zipPath -CompressionLevel Optimal
    Write-Host "Zip written to $zipPath"
  }
  Write-Host "Release written to $Output"
  Write-Host "Blender 5.2 and AnimeStudio are resolved by the CLI; missing dependencies can be downloaded after confirmation."
} finally { Pop-Location }
