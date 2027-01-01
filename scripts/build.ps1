# Builds the mod against the installed game into dist\Sts2Coach. -Test also builds the driver of tests\play_in_game.py.
param([string]$Game = '', [switch]$Test, [switch]$Standalone)
. "$PSScriptRoot\common.ps1"
. "$PSScriptRoot\search.ps1"
$Game = Find-Game $Game
$dlls = Join-Path $Game 'data_sts2_windows_x86_64'
$refs = Join-Path $Root 'mod\refs'
New-Item -ItemType Directory -Force $refs | Out-Null
$sts2 = Join-Path $dlls 'sts2.dll'; $public = Join-Path $refs 'sts2.publicized.dll'; $info = "$public.info.txt"
$sha = (Get-FileHash $sts2 -Algorithm SHA256).Hash.ToLower()
if (-not (Test-Path $public) -or -not (Test-Path $info) -or -not ((Get-Content $info -Raw).Contains($sha))) {
    Invoke-Checked 'the publicizer' { dotnet run --project "$PSScriptRoot\publicizer" -c Release -- $sts2 $public }
}
foreach ($f in 'GodotSharp.dll', '0Harmony.dll') { Copy-Item (Join-Path $dlls $f) $refs -Force }
Build-Search $Game -Standalone:$Standalone
Invoke-Checked 'the build of the mod' { dotnet build "$Root\mod\Sts2Coach.csproj" -c Release --nologo -v quiet }
$dist = Join-Path $Root 'dist\Sts2Coach'
if (Test-Path $dist) { Remove-Item $dist -Recurse -Force }
New-Item -ItemType Directory -Force "$dist\vocab" | Out-Null
Copy-Item "$Root\mod\bin\Release\net9.0\Sts2Coach.dll", "$Root\mod\Sts2Coach.json" $dist
foreach ($f in 'vocab.json', 'catalog.json', 'fair-localization-eng.json') { Copy-Item "$Root\vocab\$f" "$dist\vocab" }
Copy-Item "$Root\third_party_licenses" "$dist\licenses" -Recurse
if ($Test) {
    $driver = Join-Path $Root 'tests\game_driver'
    New-Item -ItemType Directory -Force "$driver\obj" | Out-Null
    Invoke-Checked 'the publicizer' { dotnet run --project "$PSScriptRoot\publicizer" -c Release -- "$dist\Sts2Coach.dll" "$driver\obj\Sts2Coach.publicized.dll" }
    Invoke-Checked 'the build of the test driver' { dotnet build "$driver\CoachTest.csproj" -c Release --nologo -v quiet }
}
Write-Host "built $dist"
