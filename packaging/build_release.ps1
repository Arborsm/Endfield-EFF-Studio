param(
  [string]$Version = "",
  [string]$Output = "",
  [switch]$Zip,
  [switch]$SkipPluginBuild,
  [string]$AddonSource = "$env:APPDATA\Blender Foundation\Blender\5.2\scripts\addons\EFF_Blender"
)
$ErrorActionPreference = 'Stop'
$root = Resolve-Path "$PSScriptRoot/.."
Push-Location $root
try {
  $py = "python"
  if (Test-Path ".venv/Scripts/python.exe") {
    $venvPy = (Resolve-Path ".venv/Scripts/python.exe").Path
    try {
      & $venvPy -c "import PySide6, PyInstaller" *>$null
      if ($LASTEXITCODE -eq 0) { $py = $venvPy }
    } catch {
      # A partial .venv without GUI/build dependencies must not abort packaging;
      # fall back to the system Python below.
    }
  }
  if (-not $Version) {
    $Version = (& $py -c "from studio.version import APP_VERSION; print(APP_VERSION)").Trim()
  }
  $pkgName = (& $py -c "from studio.version import PACKAGE_NAME; print(PACKAGE_NAME)").Trim()
  if (-not $Output) {
    $Output = "release/$pkgName-v$Version-win64"
  }

  if (-not $SkipPluginBuild) {
    Write-Host "=== Building eff_mod_switcher.dll + running C++ unit tests ==="
    cmd /c "plugins\eff-mod-switcher\build.bat"
    if ($LASTEXITCODE -ne 0) { throw "plugins/eff-mod-switcher/build.bat failed ($LASTEXITCODE)" }
  }
  $switcherDll = "plugins/eff-mod-switcher/bin/eff_mod_switcher.dll"
  if (-not (Test-Path $switcherDll)) {
    throw "Bundled plugin DLL not found: $switcherDll"
  }

  Write-Host "=== Packaging $pkgName v$Version ==="
  & $py -m PyInstaller --noconfirm --clean --onefile --console --name efmi2eff-cli `
    --hidden-import=configparser --hidden-import=dataclasses --hidden-import=ast `
    --hidden-import=numpy --hidden-import=PIL --hidden-import=PIL.Image `
    --paths=. tools/convert_mod.py
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller CLI build failed" }

  $iconArgs = @()
  if (Test-Path "assets/app_icon.ico") {
    $iconArgs = @("--icon=assets/app_icon.ico")
  }
  & $py -m PyInstaller --noconfirm --clean --onefile --windowed --name $pkgName @iconArgs `
    --exclude-module PySide6.QtWebEngine --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtPdf --exclude-module PySide6.QtPdfWidgets `
    --exclude-module PySide6.Qt3DCore --exclude-module PySide6.Qt3DRender --exclude-module PySide6.Qt3DInput `
    --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtMultimediaWidgets `
    --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQuickWidgets `
    --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization `
    --paths=. tools/convert_gui.py
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller GUI build failed" }

  if (Test-Path $Output) { Remove-Item -Recurse -Force $Output }
  New-Item -ItemType Directory -Force $Output | Out-Null
  Copy-Item "dist/efmi2eff-cli.exe" "$Output/"
  Copy-Item "dist/$pkgName.exe" "$Output/"

  robocopy studio "$Output/studio" /E /XD __pycache__ /XF *.pyc | Out-Host
  if ($LASTEXITCODE -ge 8) { throw "robocopy studio failed with exit code $LASTEXITCODE" }
  $global:LASTEXITCODE = 0

  # Transitional thin compatibility entrypoints; product runtime now lives in studio/.
  robocopy tools "$Output/tools" /E /XD __pycache__ blender_addons /XF *.pyc | Out-Host
  if ($LASTEXITCODE -ge 8) { throw "robocopy tools failed with exit code $LASTEXITCODE" }
  $global:LASTEXITCODE = 0

  if (Test-Path "blender_addons") {
    robocopy blender_addons "$Output/blender_addons" /E /XD __pycache__ /XF *.pyc *.zip | Out-Host
    if ($LASTEXITCODE -ge 8) { throw "robocopy blender_addons failed with exit code $LASTEXITCODE" }
    $global:LASTEXITCODE = 0

    $previewAddonSource = "blender_addons/eff_preview_materials.py"
    if (Test-Path $previewAddonSource) {
      $previewZip = "$Output/blender_addons/eff_preview_materials_addon.zip"
      if (Test-Path $previewZip) { Remove-Item -Force $previewZip }
      Compress-Archive -Path $previewAddonSource -DestinationPath $previewZip -CompressionLevel Optimal
    }
  }
  if (Test-Path "locales") {
    robocopy locales "$Output/locales" /E /XD __pycache__ /XF *.pyc | Out-Host
    if ($LASTEXITCODE -ge 8) { throw "robocopy locales failed with exit code $LASTEXITCODE" }
    $global:LASTEXITCODE = 0
  }

  Copy-Item -Recurse config "$Output/config"
  New-Item -ItemType Directory -Force "$Output/assets" | Out-Null
  if (Test-Path "assets/app_icon.svg") { Copy-Item "assets/app_icon.svg" "$Output/assets/" }
  if (Test-Path "assets/app_icon.ico") { Copy-Item "assets/app_icon.ico" "$Output/assets/" }
  if (Test-Path "assets/character_icons") {
    Copy-Item -Recurse "assets/character_icons" "$Output/assets/character_icons"
  }

  # Bundle EFF Mod Switcher plugin (installable directly from Studio's Dependencies page)
  New-Item -ItemType Directory -Force "$Output/plugins/eff-mod-switcher/bin" | Out-Null
  Copy-Item $switcherDll "$Output/plugins/eff-mod-switcher/bin/eff_mod_switcher.dll"
  if (Test-Path "plugins/eff-mod-switcher/README.md") {
    Copy-Item "plugins/eff-mod-switcher/README.md" "$Output/plugins/eff-mod-switcher/README.md"
  }

  if (Test-Path "reference/upstream/EFF-blender") {
    New-Item -ItemType Directory -Force "$Output/reference/upstream" | Out-Null
    Copy-Item -Recurse reference/upstream/EFF-blender "$Output/reference/upstream/EFF-blender"
  }

  if (Test-Path $AddonSource) {
    New-Item -ItemType Directory -Force "$Output/addon-scripts/addons" | Out-Null
    robocopy $AddonSource "$Output/addon-scripts/addons/EFF_Blender" /E /XD __pycache__ /XF *.pyc | Out-Host
    if ($LASTEXITCODE -ge 8) { throw "robocopy addon failed with exit code $LASTEXITCODE" }
    $global:LASTEXITCODE = 0
  } else {
    Write-Host "Note: EFF_Blender addon not bundled from $AddonSource (Studio Dependencies page will auto-download it)."
  }

  Copy-Item README.md "$Output/README.md" -ErrorAction SilentlyContinue
  Copy-Item README.zh-CN.md "$Output/README.zh-CN.md" -ErrorAction SilentlyContinue
  Copy-Item CHANGELOG.md "$Output/CHANGELOG.md" -ErrorAction SilentlyContinue
  Copy-Item LICENSE "$Output/LICENSE" -ErrorAction SilentlyContinue
  if (Test-Path docs) {
    Copy-Item -Recurse docs "$Output/docs"
  }

  if ($Zip) {
    $zipPath = "$Output.zip"
    if (Test-Path $zipPath) { Remove-Item -Force $zipPath }
    Compress-Archive -Path "$Output/*" -DestinationPath $zipPath -CompressionLevel Optimal
    Write-Host "ZIP_WRITTEN $zipPath"
  }
  Write-Host "RELEASE_WRITTEN $Output"
} finally { Pop-Location }
