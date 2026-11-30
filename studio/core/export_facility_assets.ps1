param(
    [Parameter(Mandatory)][string]$Manifest,
    [Parameter(Mandatory)][string]$ToolDirectory,
    [Parameter(Mandatory)][string]$GameDirectory,
    [Parameter(Mandatory)][string]$Workspace,
    [Parameter(Mandatory)][string]$Destination
)
$ErrorActionPreference = 'Stop'
$assemblyDir = Join-Path $ToolDirectory 'bin'
$null = [Reflection.Assembly]::LoadFrom((Join-Path $assemblyDir 'AnimeStudio.dll'))
$gui = [Reflection.Assembly]::LoadFrom((Join-Path $assemblyDir 'AnimeStudio.GUI.dll'))
$archiveType = $gui.GetType('AnimeStudio.GUI.EndfieldVfsArchive', $true)
$archive = $archiveType.GetMethod('Open').Invoke($null, [string[]]@($GameDirectory))
$writer = $gui.GetType('AnimeStudio.GUI.EiemPackageWriter', $true)
$static = [Reflection.BindingFlags]'Static,NonPublic,Public'
$writeMesh = $writer.GetMethod('WriteMeshPayload', $static)
$writeTexture = $writer.GetMethod('WriteSourceTexturePng', $static)
$manager = [AnimeStudio.AssetsManager]::new()
$manager.Game = [AnimeStudio.Game]::new([AnimeStudio.GameType]::ArknightsEndfield, 'ArknightsEndfield', [AnimeStudio.GameCategory]0)
$manager.Silent = $true
$entries = Get-Content -Raw -LiteralPath $Manifest | ConvertFrom-Json
foreach ($group in ($entries | Group-Object bundle)) {
    $bundle = $archiveType.GetMethod('ExtractToCache').Invoke($archive, [string[]]@($group.Name, $Workspace))
    $serialized = @($group.Group | Where-Object { $_.kind -in 'MonoBehaviour','Material' })
    foreach ($entry in $serialized) {
        $scratch = [IO.Path]::Combine($Destination, [guid]::NewGuid().ToString('N'))
        try {
            $filter = '^' + [regex]::Escape($entry.name) + '$'
            & (Join-Path $ToolDirectory 'AnimeStudio.CLI.exe') $bundle $scratch --game ArknightsEndfield --types $entry.kind --names $filter --silent
            if ($LASTEXITCODE -ne 0) { throw "Could not extract $($entry.name)" }
            $json = @(Get-ChildItem -LiteralPath $scratch -File -Recurse -Filter '*.json')
            if ($json.Count -ne 1) { throw "Expected one serialized object for $($entry.name)" }
            $path = [IO.Path]::Combine($Destination, $entry.output)
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))
            [IO.File]::Copy($json[0].FullName, $path, $true)
        } finally {
            if ([IO.Directory]::Exists($scratch)) { [IO.Directory]::Delete($scratch, $true) }
        }
    }
    $binary = @($group.Group | Where-Object { $_.kind -notin 'MonoBehaviour','Material' })
    if (!$binary.Count) { continue }
    try {
        $manager.LoadFiles([string[]]@($bundle))
        foreach ($entry in $binary) {
            $id = [long]::Parse([string]$entry.pathId, [Globalization.CultureInfo]::InvariantCulture)
            $objects = @($manager.assetsFileList | ForEach-Object {
                if ($_.ObjectsDic.ContainsKey($id)) { $_.ObjectsDic[$id] }
            } | Where-Object { $_.GetType().Name -eq $entry.kind })
            if ($objects.Count -ne 1) { throw "Cannot uniquely resolve $($entry.kind) $id in $($group.Name)" }
            $asset = $objects[0].psobject.BaseObject
            $path = [IO.Path]::Combine($Destination, $entry.output)
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))
            switch ($entry.kind) {
                'Mesh' {
                    $arguments = [object[]]::new(4)
                    $arguments[0] = $path.psobject.BaseObject
                    $arguments[1] = $asset
                    $arguments[2] = $entry.source.psobject.BaseObject
                    $arguments[3] = [string[]]::new(0)
                    $writeMesh.Invoke($null, $arguments)
                }
                'Texture2D' {
                    $stream = [IO.File]::Create($path)
                    try {
                        $writeTexture.Invoke($null, [object[]]@($asset, $stream.psobject.BaseObject))
                    } finally { $stream.Dispose() }
                }
                default { throw "Unsupported facility asset type $($entry.kind)" }
            }
        }
    } finally { $manager.ClearLoadedAssets() }
}
