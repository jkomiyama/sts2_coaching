# Installs the coach from a release (install.bat calls it): no .NET SDK and no Python needed beforehand.
#   1. uv (a small, self-contained Python manager) into tools\, unless it is installed already
#   2. the AI's Python environment (.venv): PyTorch for NVIDIA GPUs, or for the CPU when there is none (or with -Cpu)
#   3. the model (models\, about 1 GB)
#   4. the prebuilt mod (dist\Sts2Coach) into the game's mods folder
# Run it again to update; every step skips what is already there. -Game "folder of the game", -Language jpn (or eng, zhs, ...).
param([string]$Game = '', [string]$Language = '', [switch]$Cpu)
. "$PSScriptRoot\common.ps1"
$Game = Find-Game $Game
if (Get-Process SlayTheSpire2 -ErrorAction SilentlyContinue) { throw 'Close the game first.' }
if (-not (Test-Path "$Root\dist\Sts2Coach\Sts2Coach.dll")) { throw "The prebuilt mod is missing in $Root\dist\Sts2Coach: download the release again." }
$release = Join-Path $Game 'release_info.json'
$version = if (Test-Path $release) { (Get-Content $release -Raw | ConvertFrom-Json).version } else { 'unknown' }
Write-Host "game: $Game ($version)"
if ($version -ne 'v0.115.0') { Write-Warning "The AI and the mod are made for v0.115.0. With $version the mod may not work, or its advice may be wrong." }

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    $tools = Join-Path $Root 'tools'
    if (-not (Test-Path "$tools\uv.exe")) {
        Write-Host 'downloading uv ...'
        New-Item -ItemType Directory -Force $tools | Out-Null
        $zip = Join-Path $tools 'uv.zip'
        Invoke-Checked 'the download of uv' { curl.exe -fsSL --retry 3 -o $zip 'https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip' }
        Expand-Archive $zip $tools -Force
        Remove-Item $zip
    }
    $env:PATH = "$tools;$env:PATH"
}

if (-not $Cpu -and -not (Get-CimInstance Win32_VideoController | Where-Object Name -match 'NVIDIA')) { $Cpu = $true; Write-Host 'no NVIDIA GPU: the AI runs on the CPU' }
Write-Host 'making the Python environment of the AI (some minutes the first time) ...'
& "$PSScriptRoot\setup.ps1" -Cpu:$Cpu
Write-Host 'fetching the model ...'
& "$PSScriptRoot\fetch_model.ps1"
& "$PSScriptRoot\install.ps1" -Game $Game -Language $Language
