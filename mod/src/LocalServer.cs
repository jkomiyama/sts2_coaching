using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Threading;
using SpireAdvisor;
using SpireAdvisor.Net;

namespace Sts2Coach;

/// <summary>
/// The Python server (server/coach_server.py), started hidden with the game on a free port of this computer. It ends by itself when the
/// game's process ends, however that happens.
/// </summary>
public sealed class LocalServer
{
    private readonly Config _cfg;
    private readonly string _dir;
    private readonly string _dataDir;

    public int Port { get; private set; }

    /// <summary>Why the server is not running: a key of Texts with its argument, or null while it starts or runs.</summary>
    public volatile Tuple<string, string>? Problem;

    public LocalServer(Config cfg, string modDir, string dataDir)
    {
        _cfg = cfg;
        _dataDir = dataDir;
        string file = Path.Combine(modDir, "server_dir.txt");
        _dir = cfg.ServerDir.Length > 0 ? cfg.ServerDir : File.Exists(file) ? File.ReadAllText(file).Trim() : "";
        TcpListener free = new(IPAddress.Loopback, 0);
        free.Start();
        Port = ((IPEndPoint)free.LocalEndpoint).Port;
        free.Stop();
        new Thread(Run) { IsBackground = true, Name = "Sts2Coach.server" }.Start();
    }

    private void Run()
    {
        try
        {
            string script = Path.Combine(_dir, "server", "coach_server.py");
            string python = _cfg.Python.Length > 0 ? _cfg.Python : Path.Combine(_dir, ".venv", "Scripts", "python.exe");
            if (OperatingSystem.IsMacOS() && _cfg.Python.Length == 0) python = Path.Combine(_dir, ".venv", "bin", "python");
            if (_dir.Length == 0 || !File.Exists(script) || !File.Exists(python))
            {
                Log.Error($"the AI's files were not found: {script}, {python}");
                Problem = Tuple.Create("not_installed", "");
                return;
            }
            for (int start = 0; ; start++)
            {
                string[] args = { "-u", script, "--port", Port.ToString(), "--device", _cfg.Device, "--parent-pid", System.Environment.ProcessId.ToString(), "--log", Path.Combine(_dataDir, "server.log") };
                DateTime t = DateTime.UtcNow;
                Dictionary<string, string?> env = new() { ["PYTHONUTF8"] = "1" };
                string[] envRemove = { "SENTRY_GODOT_LIB_PATH", "PYTHONHOME", "PYTHONPATH" };
                using ServerProcess p = OperatingSystem.IsMacOS()
                    ? new(MacProcessLauncher.Launch(python, args, _dir, env, envRemove))
                    : new(Win32ProcessLauncher.Launch(python, args, _dir, env, envRemove));
                Log.Info($"started the AI: process {p.Id}, port {Port}, device {_cfg.Device}, {_dir}");
                Thread drain = new(() => { try { while (p.StdOut.ReadLine() != null) { } } catch (Exception e) when (e is IOException or ObjectDisposedException) { } }) { IsBackground = true };
                drain.Start();
                string error = "";
                while (p.StdErr.ReadLine() is { } line)
                {
                    if (line.StartsWith("ERROR ", StringComparison.Ordinal)) error = line[6..];
                    else if (line.IndexOf(" ERROR ", StringComparison.Ordinal) is var i and >= 0 && error.Length == 0) error = line[(i + 7)..];   // (a logging line: time, level, text)
                }
                p.WaitForExit(5000);
                if (error.Length == 0) error = "exit code " + p.ExitCode;
                Log.Error("the AI has ended: " + error);
                if (start < 3 && DateTime.UtcNow - t > TimeSpan.FromMinutes(2)) continue;   // it worked for a while: again
                Problem = Tuple.Create("failed", error);
                return;
            }
        }
        catch (Exception e)
        {
            Log.Error("the AI could not be started: " + e);
            Problem = Tuple.Create("failed", e.Message);
        }
    }
}
