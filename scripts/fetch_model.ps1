# Fetches the newest model and checks it before it replaces the one in models\.
#   scripts\fetch_model.ps1                     from the public download links below (or the links given with -InfoUrl and -ModelUrl)
#   scripts\fetch_model.ps1 -Server root@<address> -Port <port> -Folder <checkpoint folder>
#       over SSH from the training run: the newest *-latest-ema.pt in that folder and its .json (remembered in models\source.json,
#       so that a later call without arguments takes the same way)
param([string]$Server = '', [int]$Port = 0, [string]$Folder = '',
      [string]$InfoUrl = 'https://www.dropbox.com/scl/fi/mlolx5eklnihuiiy81xzp/coach-latest-ema.json?rlkey=fbeoz0mra6ndh4063js5qooxj&dl=1',
      [string]$ModelUrl = 'https://www.dropbox.com/scl/fi/ohqdcszus1tt6kwv7561q/coach-latest-ema.pt?rlkey=e0g0v22z9hlm33g90knr8o9h1&dl=1')
. "$PSScriptRoot\common.ps1"
$models = Join-Path $Root 'models'; $name = 'coach-latest-ema'; $saved = Join-Path $models 'source.json'
$source = if (Test-Path $saved) { Get-Content $saved -Raw | ConvertFrom-Json } else { $null }
$ssh = [bool]($Server -or ($source -and $source.server))
New-Item -ItemType Directory -Force $models | Out-Null

if ($ssh) {
    if (-not $Server) { $Server = $source.server }
    if (-not $Port) { $Port = if ($source) { $source.port } else { 22 } }
    if (-not $Folder) { if (-not $source) { throw 'Give -Folder, the checkpoint folder on the server.' }; $Folder = $source.folder }
    $ErrorActionPreference = 'Continue'
    $t = ssh -o BatchMode=yes -o ConnectTimeout=20 -p $Port $Server "ls -t $Folder/*-latest-ema.pt | head -n 1" 2>$null
    $ErrorActionPreference = 'Stop'
    if ($LASTEXITCODE -ne 0 -or -not $t) { throw "no *-latest-ema.pt in $Folder on $Server" }
    $remote = ($t | Select-Object -First 1).Trim() -replace '\.pt$', ''
    function Get-Info {
        $ErrorActionPreference = 'Continue'
        $t = ssh -o BatchMode=yes -o ConnectTimeout=20 -p $Port $Server "cat $remote.json" 2>$null
        if ($LASTEXITCODE -ne 0) { throw "no answer from $Server" }
        ($t -join '') | ConvertFrom-Json
    }
    function Get-Model([string]$To) { Invoke-Checked 'scp' { scp -P $Port "${Server}:$remote.pt" $To } }
} else {
    if (-not $ModelUrl) { throw 'The download link of the model is not set yet: give -ModelUrl, or -Server for the training run.' }
    $direct = { param($u) if ($u -match 'dropbox\.com') { $u -replace '([?&])dl=0', '${1}dl=1' } else { $u } }
    $InfoUrl = & $direct $InfoUrl; $ModelUrl = & $direct $ModelUrl
    function Get-Info {
        $ErrorActionPreference = 'Continue'
        $t = curl.exe -fsSL $InfoUrl
        if ($LASTEXITCODE -ne 0) { throw "could not download $InfoUrl (curl exit code $LASTEXITCODE)" }
        ($t -join '') | ConvertFrom-Json
    }
    function Get-Model([string]$To) { Invoke-Checked 'the download' { curl.exe -fL --retry 3 -o $To $ModelUrl } }
}

$info = Get-Info
$here = Join-Path $models "$name.json"
if ((Test-Path $here) -and (Test-Path "$models\$name.pt") -and (Get-Content $here -Raw | ConvertFrom-Json).updates -eq $info.updates) { Write-Host "already the newest: update $($info.updates)"; return }
$new = Join-Path $models 'new'
New-Item -ItemType Directory -Force $new | Out-Null
for ($try = 1; ; $try++) {
    Write-Host "fetching update $($info.updates), $([math]::Round($info.bytes / 1MB)) MB ..."
    Get-Model "$new\$name.pt"
    $after = Get-Info   # (a newer one may have been written meanwhile)
    if ($after.updates -eq $info.updates -and (Get-Item "$new\$name.pt").Length -eq $info.bytes) { break }
    if ($try -ge 3) { throw 'The file was incomplete or changed on every try.' }
    $info = $after
}
Write-Host 'checking it ...'
$ErrorActionPreference = 'Continue'
& "$Root\.venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, sys.argv[1]); from coach_engine import Coach; c = Coach(sys.argv[2]); print(c.hello())" "$Root\server" "$new\$name.pt"
if ($LASTEXITCODE -ne 0) { throw "This checkpoint does not fit the coach's network code (the training code has probably changed). The old model stays; the new file is in $new." }
$ErrorActionPreference = 'Stop'
[IO.File]::WriteAllText("$new\$name.json", ($info | ConvertTo-Json -Compress))
foreach ($e in 'pt', 'json') { Move-Item "$new\$name.$e" "$models\$name.$e" -Force }
Remove-Item $new
if ($ssh) { [IO.File]::WriteAllText($saved, (@{ server = $Server; port = $Port; folder = $Folder } | ConvertTo-Json)) }
Write-Host "the coach uses update $($info.updates) from the next start of the game"
