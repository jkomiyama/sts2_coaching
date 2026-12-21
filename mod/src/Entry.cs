using System;
using System.IO;
using System.Threading.Tasks;
using Godot;
using HarmonyLib;
using MegaCrit.Sts2.Core.Debug;
using MegaCrit.Sts2.Core.Modding;
using MegaCrit.Sts2.Core.Nodes;
using SpireAdvisor;
using SpireAdvisor.Advisor;
using SpireAdvisor.Game;

namespace Sts2Coach;

/// <summary>
/// The mod's entry (the game's ModManager calls Init once while it starts): patches that only read, the AI's server in the background,
/// and the coach's loop once the game is up. Nothing in the game is changed or clicked, and no save is touched.
/// </summary>
[ModInitializer("Init")]
public static class Entry
{
    public const string Version = "1.0.0";

    public static CoachLoop? Loop;

    private static string _modDir = "";
    private static Config _config = new();
    private static LocalServer? _server;

    public static void Init()
    {
        try
        {
            _modDir = Path.GetDirectoryName(typeof(Entry).Assembly.Location) ?? "";
            string? other = System.Environment.GetEnvironmentVariable("STS2_COACH_DATA");
            string data = !string.IsNullOrEmpty(other) ? other
                : Path.Combine(System.Environment.GetFolderPath(System.Environment.SpecialFolder.LocalApplicationData), "Sts2Coach");
            Log.Open(data);
            _config = Config.Load(Path.Combine(data, "Sts2Coach.config.json"));
            Log.Info($"Sts2Coach {Version}, mod {_modDir}, data {data}");
            if (_config.StartServer) _server = new LocalServer(_config, _modDir, data);

            Harmony h = new("jkomiyama.sts2coach");
            Patch("SelectionCapture", () => SelectionCapture.Install(h));
            Patch("IntentTracker", () => IntentTracker.Install(h));
            Patch("PreviewCloneGuard", () => PreviewCloneGuard.Install(h));
            Patch("AsyncActivityTracker", () => AsyncActivityTracker.Install(h));
            Patch("DrawKnowledgeTracker", () => DrawKnowledgeTracker.Install(h));
            Patch("InputLog", () => InputLog.Install(h));
            Log.Info($"patches: {SelectionCapture.PatchCount} card prompts, {DrawKnowledgeTracker.PatchCount}/{DrawKnowledgeTracker.ExpectedPatchCount} draw pile, {InputLog.PatchCount} inputs");
            Callable.From(() => { _ = Start(); }).CallDeferred();
        }
        catch (Exception e)
        {
            Log.Error("init failed: " + e);
        }
    }

    private static void Patch(string name, Action install)
    {
        try { install(); }
        catch (Exception e) { Log.Error($"the patches of {name} failed: {e}"); }
    }

    private static async Task Start()
    {
        try
        {
            SceneTree tree = (SceneTree)Engine.GetMainLoop();
            for (int i = 0; NGame.Instance == null && i < 60; i++) await tree.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
            NGame game = NGame.Instance ?? throw new InvalidOperationException("the game's root node is missing");
            await game.GameStartupComplete;
            string version = ReleaseInfoManager.Instance?.ReleaseInfo?.Version ?? "?";
            FrameSource frames = new(Path.Combine(_modDir, "vocab"), version);
            Log.Info($"game {version}, vocabulary {frames.Vocab.GameVersion} {unchecked((int)frames.VocabHash)}, {frames.ModdedModelCount} entries of other mods");
            Loop = new CoachLoop(_config, frames, tree.Root, game, _server, version);
            tree.Connect(SceneTree.SignalName.ProcessFrame, Callable.From(Loop.OnFrame));
            Log.Info("the coach is running");
        }
        catch (Exception e)
        {
            Log.Error("start failed: " + e);
            try { ShowFailure(e.Message); }
            catch (Exception e2) { Log.Error(e2.ToString()); }
        }
    }

    /// <summary>Without the panel: one line in the corner, so that the player is not left wondering.</summary>
    private static void ShowFailure(string why)
    {
        CanvasLayer layer = new() { Layer = 90 };
        Label line = new() { Text = $"AI Coach {Version}: {why}\n{Log.Dir}", Position = new Vector2(24, 24), MouseFilter = Control.MouseFilterEnum.Ignore };
        line.AddThemeColorOverride("font_color", new Color(1, 0.5f, 0.4f));
        line.AddThemeColorOverride("font_outline_color", Colors.Black);
        line.AddThemeConstantOverride("outline_size", 6);
        layer.AddChild(line);
        ((SceneTree)Engine.GetMainLoop()).Root.AddChild(layer);
    }
}
