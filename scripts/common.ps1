# Shared by the other scripts.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot

function Find-Game([string]$Game) {
    if ($Game) { $dirs = @($Game) }
    else {
        $steam = (Get-ItemProperty 'HKCU:\Software\Valve\Steam' -ErrorAction SilentlyContinue).SteamPath
        $dirs = @()
        if ($steam) {
            $dirs += Join-Path $steam 'steamapps\common\Slay the Spire 2'
            $list = Join-Path $steam 'steamapps\libraryfolders.vdf'
            if (Test-Path $list) {
                foreach ($m in [regex]::Matches((Get-Content $list -Raw), '"path"\s+"([^"]+)"')) {
                    $dirs += Join-Path ($m.Groups[1].Value -replace '\\\\', '\') 'steamapps\common\Slay the Spire 2'
                }
            }
        }
    }
    foreach ($d in $dirs) { if (Test-Path (Join-Path $d 'SlayTheSpire2.exe')) { return (Resolve-Path $d).Path } }
    throw "Slay the Spire 2 was not found. Give its folder with -Game."
}

function Invoke-Checked([string]$What, [scriptblock]$Command) {
    $ErrorActionPreference = 'Continue'   # (Windows PowerShell takes a line on stderr for an error; the exit code tells)
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)" }
}
