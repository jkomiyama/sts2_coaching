using System;
using System.IO;

namespace SpireAdvisor;   // the name the sources taken from SpireAdvisor use

/// <summary>The coach's log: coach.log in the data folder (a new one per game start, the last one kept) and the game's console.</summary>
public static class Log
{
    private static readonly object Lock = new();
    private static StreamWriter? _w;

    public static string Dir = "";

    public static void Open(string dir)
    {
        lock (Lock)
        {
            Dir = dir;
            Directory.CreateDirectory(dir);
            string file = Path.Combine(dir, "coach.log");
            try { if (File.Exists(file)) File.Move(file, Path.Combine(dir, "coach.previous.log"), true); }
            catch (IOException) { }   // (another game process holds it)
            _w = new StreamWriter(new FileStream(file, FileMode.Append, FileAccess.Write, FileShare.ReadWrite | FileShare.Delete)) { AutoFlush = true };
        }
    }

    public static void Info(string s) => Write("INFO", s);

    public static void Warn(string s) => Write("WARN", s);

    public static void Error(string s) => Write("ERROR", s);

    private static void Write(string level, string s)
    {
        string line = DateTime.Now.ToString("HH:mm:ss.fff") + " " + level + " " + s;
        lock (Lock)
        {
            try { _w?.WriteLine(line); } catch (IOException) { }
            Console.WriteLine("[Sts2Coach] " + line);
        }
    }
}
