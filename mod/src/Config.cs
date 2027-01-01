using System;
using System.IO;
using System.Text.Encodings.Web;
using System.Text.Json;

namespace Sts2Coach;

/// <summary>Sts2Coach.config.json in the data folder. The mod writes it back when something is changed in the game.</summary>
public sealed class Config
{
    /// <summary>"auto" (the game's language) or one of the game's language codes: eng jpn zhs zht kor deu fra ita spa esp ptb rus pol tur tha ind ara.</summary>
    public string Language { get; set; } = "auto";

    /// <summary>The folder with server/, models/ and .venv/. Empty: written by install.ps1 into server_dir.txt next to the mod.</summary>
    public string ServerDir { get; set; } = "";

    public string Python { get; set; } = "";

    /// <summary>"auto" (the first NVIDIA GPU, else the CPU), "cuda:0", "cuda:1" or "cpu".</summary>
    public string Device { get; set; } = "auto";

    /// <summary>false: connect to a server started by hand at 127.0.0.1:Port. The coach never connects to another machine.</summary>
    public bool StartServer { get; set; } = true;

    public int Port { get; set; } = 47810;

    /// <summary>The advice stays hidden until you have moved (or press RevealKey).</summary>
    public bool ThinkFirst { get; set; }

    /// <summary>off, boss (bosses only), elite (bosses and elites), or all fights.</summary>
    public string Lookahead { get; set; } = "off";

    public bool Badges { get; set; } = true;

    /// <summary>How many moves get a badge on the game's own cards and buttons, and how many the panel lists.</summary>
    public int BadgeCount { get; set; } = 3;

    public int RowCount { get; set; } = 6;

    public float HudX { get; set; } = -1;

    public float HudY { get; set; } = 110;

    public float HudScale { get; set; } = 1;

    public bool HudFolded { get; set; }

    public string BadgesKey { get; set; } = "F6";

    public string ThinkKey { get; set; } = "F7";

    public string HideKey { get; set; } = "F8";

    public string RevealKey { get; set; } = "F9";

    /// <summary>Writes every decision, your move and the AI's opinion to decisions-*.jsonl in the data folder.</summary>
    public bool LogDecisions { get; set; } = true;

    /// <summary>For debugging: saves every frame sent to the server.</summary>
    public bool DumpFrames { get; set; }

    private static readonly JsonSerializerOptions Json = new()
    {
        WriteIndented = true,
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        ReadCommentHandling = JsonCommentHandling.Skip,
        AllowTrailingCommas = true,
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    private string _path = "";

    public static Config Load(string path)
    {
        Config c = new();
        if (File.Exists(path))
        {
            try { c = JsonSerializer.Deserialize<Config>(File.ReadAllText(path), Json) ?? c; }
            catch (Exception e) when (e is JsonException or IOException or UnauthorizedAccessException)
            {
                SpireAdvisor.Log.Warn($"{path} is not valid, using the defaults: {e.Message}");
                return c;   // (without a path: the broken file is left for its owner to mend)
            }
        }
        c._path = path;
        if (!CombatSearch.Modes.Contains(c.Lookahead)) c.Lookahead = "off";
        c.BadgeCount = Math.Clamp(c.BadgeCount, 0, 10);
        c.RowCount = Math.Clamp(c.RowCount, 1, Hud.MaxRows);
        c.HudScale = Math.Clamp(c.HudScale, 0.6f, 2f);
        return c;
    }

    public void Save()
    {
        if (_path.Length == 0) return;
        try { File.WriteAllText(_path, JsonSerializer.Serialize(this, Json)); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { SpireAdvisor.Log.Warn("the settings were not saved: " + e.Message); }
    }
}
