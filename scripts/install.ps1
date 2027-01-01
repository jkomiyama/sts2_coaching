# Puts the mod into the game's mods folder (only mods\Sts2Coach is written), or takes it out with -Uninstall.
#   -Language auto|eng|jpn|zhs|zht|kor|deu|fra|ita|spa|esp|ptb|rus|pol|tur|tha|ind|ara   the coach's language (the menu in its panel changes it, too)
param([string]$Game = '', [string]$Language = '', [switch]$Uninstall)
. "$PSScriptRoot\common.ps1"
. "$PSScriptRoot\search.ps1"
$Game = Find-Game $Game
$mod = Join-Path $Game 'mods\Sts2Coach'
if (Get-Process SlayTheSpire2 -ErrorAction SilentlyContinue | Where-Object { -not $_.Path -or $_.Path.StartsWith($Game, 'OrdinalIgnoreCase') }) { throw 'Close the game first.' }
if ($Uninstall) {
    if (Test-Path $mod) { Remove-Item $mod -Recurse -Force }
    Write-Host "removed $mod (your settings and logs stay in $env:LOCALAPPDATA\Sts2Coach)"
    return
}
$dist = Join-Path $Root 'dist\Sts2Coach'
if (-not (Test-Path "$dist\Sts2Coach.dll") -or -not (Test-Path "$Root\dist\search\SpireHost.exe")) {
    & "$PSScriptRoot\build.ps1" -Game $Game
}
Set-SearchGame $Game
if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) { throw 'The Python environment is missing: run scripts\setup.ps1 first.' }
if (-not (Test-Path "$Root\models\coach-latest-ema.pt")) { throw 'The model is missing: run scripts\fetch_model.ps1 first.' }
if ($Language) {
    $known = @('auto') + (Get-ChildItem "$Root\mod\lang\*.json" | ForEach-Object BaseName)
    if ($known -notcontains $Language) { throw "Unknown language '$Language'. Known: $($known -join ' ')" }
}
if (Test-Path $mod) { Remove-Item $mod -Recurse -Force }
New-Item -ItemType Directory -Force $mod | Out-Null
Copy-Item "$dist\*" $mod -Recurse
[IO.File]::WriteAllText("$mod\server_dir.txt", $Root)
if ($Language) {
    $data = Join-Path $env:LOCALAPPDATA 'Sts2Coach'; $file = Join-Path $data 'Sts2Coach.config.json'
    New-Item -ItemType Directory -Force $data | Out-Null
    $config = if (Test-Path $file) { Get-Content $file -Raw -Encoding UTF8 | ConvertFrom-Json } else { New-Object PSObject }
    $config | Add-Member -NotePropertyName language -NotePropertyValue $Language -Force
    [IO.File]::WriteAllText($file, ($config | ConvertTo-Json))
}
Write-Host "installed $mod"
Write-Host 'Start the game. If it asks whether to load mods, agree; the mod is called "AI Coach".'
