# Builds the mod and packs a release: dist\release\Sts2Coach-<mod version>-game<game version>.zip
# The zip holds the prebuilt mod, the AI's server code and vocabulary, the install scripts and the licenses; the model and the
# Python environment are downloaded by install.bat on the player's computer.
param([string]$Game = '')
. "$PSScriptRoot\common.ps1"
& "$PSScriptRoot\build.ps1" -Game $Game -Standalone
$Game = Find-Game $Game
$mod = (Get-Content "$Root\mod\Sts2Coach.json" -Raw | ConvertFrom-Json).version
$gameVersion = (Get-Content (Join-Path $Game 'release_info.json') -Raw | ConvertFrom-Json).version.TrimStart('v')
$name = "Sts2Coach-$mod-game$gameVersion"
$out = Join-Path $Root 'dist\release'
$stage = Join-Path $out $name
if ($name -notmatch '^Sts2Coach-[\w.\-]+$') { throw "Invalid release name: $name" }
if (Test-Path -LiteralPath $stage) {
    if ((Resolve-Path -LiteralPath $stage).Path -ne $stage) { throw "Invalid staging path: $stage" }
    Remove-Item -LiteralPath $stage -Recurse -Force
}
New-Item -ItemType Directory -Force "$stage\scripts", "$stage\dist" | Out-Null
foreach ($f in 'install.bat', 'uninstall.bat', 'update_model.bat', 'model_source.json', 'README.md', 'LICENSE') { Copy-Item "$Root\$f" $stage }
foreach ($d in 'vocab', 'third_party_licenses') { Copy-Item "$Root\$d" $stage -Recurse }
Copy-Item "$Root\dist\Sts2Coach" "$stage\dist" -Recurse
Copy-Item "$Root\dist\search" "$stage\dist" -Recurse
Copy-Item "$Root\server" $stage -Recurse
Get-ChildItem $stage -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
foreach ($f in 'common.ps1', 'setup.ps1', 'fetch_model.ps1', 'install.ps1', 'install_release.ps1', 'requirements.txt', 'search.ps1') { Copy-Item "$PSScriptRoot\$f" "$stage\scripts" }
# Also catch renamed copies of the game assembly and its compile-time reference.
$localHashes = (Get-FileHash -LiteralPath @(
    (Join-Path $Game 'data_sts2_windows_x86_64\sts2.dll'),
    (Join-Path $Root 'mod\refs\sts2.publicized.dll')
)).Hash
$forbidden = Get-ChildItem $stage -File -Recurse | Where-Object {
    $_.Name -match '^(sts2(\..*)?\.dll|SlayTheSpire2\..*|0Harmony\.dll|GodotSharp\.dll|game-dir\.txt|server_dir\.txt|release_info\.json)$' -or
    $_.Extension -in '.pck', '.pt' -or $localHashes -contains (Get-FileHash -LiteralPath $_.FullName).Hash
}
if ($forbidden) { throw "Local game files in release staging area: $($forbidden.FullName -join ', ')" }
$zip = "$stage.zip"
if (Test-Path $zip) { Remove-Item $zip }
# Entry by entry, with "/" in the paths: Compress-Archive and ZipFile of Windows PowerShell write "\", which other unzippers misread.
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::Open($zip, [IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($f in Get-ChildItem $stage -Recurse -File) {
        $entry = $name + '/' + $f.FullName.Substring($stage.Length + 1).Replace('\', '/')
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $f.FullName, $entry, [IO.Compression.CompressionLevel]::Optimal)
    }
} finally { $archive.Dispose() }
Write-Host "made $zip ($([math]::Round((Get-Item $zip).Length / 1MB, 1)) MB)"
