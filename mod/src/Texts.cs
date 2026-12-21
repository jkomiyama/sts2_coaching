using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using Godot;
using MegaCrit.Sts2.Core.Localization;
using MegaCrit.Sts2.Core.Localization.Fonts;
using SpireAdvisor.Game;

namespace Sts2Coach;

/// <summary>
/// The coach's words in the game's 17 languages (lang/*.json, in the assembly). The names of cards, relics, enemies and event options are
/// the game's own, in the game's language.
/// </summary>
public static class Texts
{
    /// <summary>The languages with their names, as in the game's settings.</summary>
    public static readonly (string Code, string Name)[] Languages =
    {
        ("eng", "English"), ("zhs", "中文"), ("zht", "繁體中文"), ("jpn", "日本語"), ("kor", "한국어"), ("deu", "Deutsch"), ("fra", "Français"),
        ("ita", "Italiano"), ("spa", "Español (Castellano)"), ("esp", "Español (Latinoamérica)"), ("ptb", "Português Brasileiro"),
        ("rus", "Русский"), ("pol", "Polski"), ("tur", "Türkçe"), ("tha", "ไทย"), ("ind", "Bahasa Indonesia"), ("ara", "العربية"),
    };

    private static Dictionary<string, string> _words = new(), _english = new();

    public static string Language { get; private set; } = "eng";

    public static string GameLanguage => (LocManager.Instance?.Language ?? "eng").ToLowerInvariant();

    /// <summary>Takes "auto" (the game's language) or a language code.</summary>
    public static void Use(string setting)
    {
        string want = setting.Trim().ToLowerInvariant();
        if (want == "auto") want = GameLanguage;
        Language = Languages.Any(l => l.Code == want) ? want : "eng";
        _english = Read("eng");
        _words = Read(Language);
    }

    private static Dictionary<string, string> Read(string code)
    {
        using Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("lang/" + code)!;
        return JsonSerializer.Deserialize<Dictionary<string, string>>(s)!;
    }

    public static string Get(string key) => _words.TryGetValue(key, out string? s) || _english.TryGetValue(key, out s) ? s : key;

    public static string Get(string key, params object[] args) => string.Format(Get(key), args);
}

/// <summary>The game's fonts for the coach's language; characters of other languages fall back to the font of the game's language.</summary>
public static class Fonts
{
    public static Font? Regular { get; private set; }

    public static Font? Bold { get; private set; }

    public static void Load(Node game)
    {
        try
        {
            Regular = Make(game, FontType.Regular);
            Bold = Make(game, FontType.Bold);
        }
        catch (Exception e)
        {
            SpireAdvisor.Log.Warn("fonts: " + e.Message);
        }
    }

    private static Font? Make(Node game, FontType type)
    {
        // The game's Latin font, from one of its labels: it stands for every language without a font of its own.
        Font? latin = Assist.FindAll<Label>(game).Select(l => l.GetThemeFont("font")).FirstOrDefault(f => f?.ResourcePath is { Length: > 0 });
        List<Font> fonts = new();
        foreach (string lang in new[] { Texts.Language, Texts.GameLanguage })
        {
            Font? f = FontManager.NeedsFontSubstitution(lang) ? FontManager.GetSubstituteFont(lang, type) : latin;
            if (f != null && !fonts.Contains(f)) fonts.Add(f);
        }
        if (latin != null && !fonts.Contains(latin)) fonts.Add(latin);
        if (fonts.Count == 0) return null;
        Godot.Collections.Array<Font> rest = new();
        foreach (Font f in fonts.Skip(1)) rest.Add(f);
        return new FontVariation { BaseFont = fonts[0], Fallbacks = rest };
    }
}
