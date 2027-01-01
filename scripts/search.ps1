# Store only the local install path. The worker loads sts2.dll directly from the owner's game.
function Set-SearchGame([string]$Game) {
    New-Item -ItemType Directory -Force "$Root\dist" | Out-Null
    $data = (Resolve-Path (Join-Path $Game 'data_sts2_windows_x86_64')).Path
    [IO.File]::WriteAllText("$Root\dist\game-dir.txt", $data)
}

function Build-Search([string]$Game, [switch]$Standalone) {
    Set-SearchGame $Game
    $commit = '192d5c650e8156481db515c67fc5fa182e6c7a13'
    $build = "$Root\dist\search-build"
    $zip = "$build\spirenet.zip"
    New-Item -ItemType Directory -Force $build | Out-Null
    if (-not (Test-Path $zip)) {
        Invoke-Checked 'SpireNet download' { curl.exe -fsSL --retry 3 -o $zip "https://codeload.github.com/YuuLuo/SpireNet/zip/$commit" }
    }
    if ((Get-FileHash $zip).Hash -ne '4F2DEDA0176E8CBE83B9B4956D28022B239F00D571E6079A475213198E74990A') {
        throw "Unexpected SpireNet archive. Check $zip."
    }
    $src = "$build\SpireNet-$commit\host"
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($zip)
    try {
        foreach ($file in $archive.Entries) {
            if ($file.Name -and $file.FullName -like "SpireNet-$commit/host/*") {
                $path = Join-Path $build $file.FullName
                [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))
                [IO.Compression.ZipFileExtensions]::ExtractToFile($file, $path, $true)
            }
        }
    } finally { $archive.Dispose() }
    # Compile both processes against the coach's v0.115 observation schema and previews.
    New-Item -ItemType Directory -Force "$src\publicized" | Out-Null
    Copy-Item "$Root\mod\refs\sts2.publicized.dll" "$src\publicized\sts2.dll" -Force
    Copy-Item "$Root\vocab\vocab.json", "$Root\vocab\catalog.json" "$src\vocab" -Force
    foreach ($d in 'Encoding','Schema') {
        Copy-Item "$Root\mod\HostSrc\SpireHost.Obs\$d\*.cs" "$src\SpireHost.Obs\$d" -Force
    }
    # Shrink switches between Counter and Single. The pinned host cached the
    # first stack type it saw, even across runs in the same worker process.
    Copy-Item "$Root\mod\HostSrc\SpireHost.Obs\Vocab\Templates.cs" "$src\SpireHost.Obs\Vocab" -Force
    Copy-Item "$Root\mod\HostSrc\SpireHost.Driver\HookCache.Previews.cs" "$src\SpireHost.Driver" -Force
    # A loaded room can fire RoomEntered *after* the opening shuffle and the
    # public Imbued placement. A new context has no previous room to forget.
    $f = "$src\SpireHost.Driver\RunContext.cs"
    $runContext = [IO.File]::ReadAllText($f)
    if (-not $runContext.Contains('DrawKnowledge.Clear();')) { throw 'Unexpected room reset code' }
    [IO.File]::WriteAllText($f, $runContext.Replace('DrawKnowledge.Clear();',
        'if (RoomSerial != 1 || string.IsNullOrEmpty(Spec.SavedRunJson)) DrawKnowledge.Clear();'))
    Copy-Item "$Root\search\*.cs" "$src\SpireHost.Search" -Force
    # Apply the same bookkeeping to the diagnostic replay used for frame checks.
    $f = "$src\SpireHost.Search\ShadowServe.cs"
    [IO.File]::WriteAllText($f, [IO.File]::ReadAllText($f).Replace('int act = _replayActions[_replayIdx++];',
        'CoachSearch.ReconcileDrawKnowledge(decision);
                int act = _replayActions[_replayIdx++];'))
    # Adapt the pinned v0.114 boot checks and profile API to the coach's game and English tables.
    $boot = "$src\SpireHost.Core\Boot"
    $f = "$boot\GameAssemblies.cs"
    [IO.File]::WriteAllText($f, [IO.File]::ReadAllText($f).Replace('v0.114.0','v0.115.0').Replace('a7b9a9c0','5b7e59a8').Replace(
        'ddceb87905b6096deb7be975922e24a53992453675df26df545b1c46b1826c5d','395dc11003ea6abed934d9ce13cec62c151715b30399a0d7805978a4e3bdbbf0'))
    $f = "$boot\Bootstraps.cs"
    [IO.File]::WriteAllText($f, [IO.File]::ReadAllText($f).Replace('GameAssemblies.GameDir, BundleName','AppContext.BaseDirectory, "..", "..", "vocab", BundleName').Replace(
        'root.GetProperty("version").GetString() != "v0.114.0"','root.GetProperty("commit").GetString() != "5b7e59a8"').Replace(
        'v0.114.0','v0.115.0').Replace('930ad636b677c4088f68aa3490191884b474cc43877fa27d872951e9524fd6eb','06200e3a94994feae0fcf635876dd9eefe3e27168b183b176626769147d685a8'))
    $f = "$src\SpireHost.Core\Patches\HeadlessPatches.cs"
    [IO.File]::WriteAllText($f, [IO.File]::ReadAllText($f).Replace('GameAssemblies.GameDir, "release_info.json"','GameAssemblies.GameDir, "..", "release_info.json"'))
    $f = "$boot\VeteranProfile.cs"
    [IO.File]::WriteAllText($f, [IO.File]::ReadAllText($f).Replace('cs.Total','cs.StandardStats.Total').Replace('p.NumberOfRuns','p.GetTotalNumberOfRuns()'))
    $f = "$src\SpireHost.Obs\Tests\PublicInputsV2Tests.cs"
    [IO.File]::WriteAllText($f, [IO.File]::ReadAllText($f).Replace('OfType<ConductorsBaton>().First()._triggeredThisTurn = true','OfType<ConductorsBaton>().First()._triggeredCompletions.Add(1)'))
    $f = "$src\SpireHost\Commands.cs"
    [IO.File]::WriteAllText($f, [IO.File]::ReadAllText($f).Replace('case "shadow-serve":','case "coach-search": return SpireHost.Search.CoachSearch.Run(session);
            case "shadow-serve":'))
    # Rebuilding over a standalone publish must also update its runtime. A stale local
    # hostfxr.dll makes a framework-dependent app look for .NET in the output folder.
    [string[]]$publish = if ($Standalone -or (Test-Path "$Root\dist\search\hostfxr.dll")) {
        @('-r','win-x64','--self-contained','true')
    } else { @('--no-self-contained') }
    Invoke-Checked 'the search worker build' {
        dotnet publish "$src\SpireHost\SpireHost.csproj" -c Release --nologo -v quiet "-p:SpireGameDir=$Game\data_sts2_windows_x86_64/" @publish -o "$Root\dist\search"
    }
}
