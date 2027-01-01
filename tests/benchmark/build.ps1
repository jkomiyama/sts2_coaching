# Build a separate instrumented host. Run scripts/build.ps1 first.
param([string]$Name = 'bench')
$ErrorActionPreference = 'Stop'
if ($Name -notmatch '^bench[0-9]*$') { throw 'Invalid benchmark directory' }
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$source = (Get-Item "$root\dist\search-build\SpireNet-192d5c650e8156481db515c67fc5fa182e6c7a13\host").FullName
$dir = "$root\dist\bench-src"
$game = [IO.File]::ReadAllText("$root\dist\game-dir.txt").Trim()
New-Item -ItemType Directory -Force $dir | Out-Null
Get-ChildItem -LiteralPath $source -Exclude 'out' | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $dir -Recurse -Force
}
Copy-Item "$PSScriptRoot\Benchmark.cs" "$dir\SpireHost" -Force
Copy-Item "$root\search\*.cs" "$dir\SpireHost.Search" -Force
Copy-Item "$root\mod\HostSrc\SpireHost.Obs\Encoding\*.cs" "$dir\SpireHost.Obs\Encoding" -Force
Copy-Item "$root\mod\HostSrc\SpireHost.Obs\Vocab\Templates.cs" "$dir\SpireHost.Obs\Vocab" -Force
function Set-BenchmarkSource([string]$File, [string]$Before, [string]$After) {
    $path = Join-Path $dir $File
    $sourceText = [IO.File]::ReadAllText($path)
    if (-not $sourceText.Contains($Before)) { throw "Expected source missing in $File" }
    [IO.File]::WriteAllText($path, $sourceText.Replace($Before, $After))
}
Set-BenchmarkSource 'SpireHost\Commands.cs' 'case "coach-search":' 'case "benchmark": return Benchmark.Run(session);
            case "coach-search":'
# Paired experiments use common simulation randomness at identical public roots.
# Do not seed search with the actual game RNG. Leave the mod and release host alone.
Set-BenchmarkSource 'SpireHost.Search\SearchTree.cs' 'Action<Edge, ulong> simulate)' 'Action<Edge, ulong> simulate, ulong world)'
Set-BenchmarkSource 'SpireHost.Search\SearchTree.cs' 'ulong world = (ulong)Random.Shared.NextInt64();' ''
Set-BenchmarkSource 'SpireHost.Search\CoachSearch.cs' 'root.Search(worker.Simulate)' 'root.Search(worker.Simulate, worker._expected ^ 0x923a790bc18d4ef7UL)'
# A busy GPU may be serving hundreds of episodes. Give each root its full budget.
Set-BenchmarkSource 'SpireHost.Search\CoachSearch.cs' '_clock.Elapsed.TotalSeconds > 30' '_clock.Elapsed.TotalSeconds > 300'
dotnet publish "$dir\SpireHost\SpireHost.csproj" -c Release --nologo -v quiet "-p:SpireGameDir=$game/" --no-self-contained -o "$root\dist\$Name"
if ($LASTEXITCODE) { throw 'Benchmark host build failed' }
