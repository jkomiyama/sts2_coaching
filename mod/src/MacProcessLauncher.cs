using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;

namespace Sts2Coach;

/// <summary>macOS counterpart of Win32ProcessLauncher.Launch: a process without input, whose output the mod reads.</summary>
internal static class MacProcessLauncher
{
    public static Process Launch(string file, string[] args, string dir, Dictionary<string, string?> env, string[] envRemove)
    {
        ProcessStartInfo info = new(file, args)
        {
            WorkingDirectory = dir, UseShellExecute = false, RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
        };
        foreach (string name in envRemove) info.Environment.Remove(name);
        info.Environment.Remove("DYLD_INSERT_LIBRARIES");   // (Steam's overlay: for the game, not for Python)
        foreach ((string name, string? value) in env) info.Environment[name] = value;
        Process p = Process.Start(info) ?? throw new IOException($"{file} did not start");
        p.StandardInput.Close();
        return p;
    }
}
