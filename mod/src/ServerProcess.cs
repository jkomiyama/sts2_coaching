using System;
using System.Diagnostics;
using System.IO;
using SpireAdvisor.Net;

namespace Sts2Coach;

/// <summary>What LocalServer needs of the server's process, whichever launcher started it: Win32ProcessLauncher or MacProcessLauncher.</summary>
internal sealed class ServerProcess : IDisposable
{
    private readonly Win32ProcessLauncher.SpawnedProcess? _windows;
    private readonly Process? _mac;

    public ServerProcess(Win32ProcessLauncher.SpawnedProcess p) { _windows = p; Id = p.Id; StdOut = p.StdOut; StdErr = p.StdErr; }

    public ServerProcess(Process p) { _mac = p; Id = p.Id; StdOut = p.StandardOutput; StdErr = p.StandardError; }

    public int Id { get; }
    public StreamReader StdOut { get; }
    public StreamReader StdErr { get; }
    public int ExitCode => _windows?.ExitCode ?? (_mac!.HasExited ? _mac.ExitCode : -1);

    public void WaitForExit(int timeoutMs)
    {
        _windows?.WaitForExit(timeoutMs);
        _mac?.WaitForExit(timeoutMs);
    }

    public void Dispose()
    {
        _windows?.Dispose();
        _mac?.Dispose();
    }
}
