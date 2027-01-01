using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using Godot;
using MegaCrit.Sts2.Core.AutoSlay;
using MegaCrit.Sts2.Core.AutoSlay.Launchers;
using MegaCrit.Sts2.Core.Entities.Players;
using MegaCrit.Sts2.Core.Helpers;
using MegaCrit.Sts2.Core.Map;
using MegaCrit.Sts2.Core.Rooms;
using MegaCrit.Sts2.Core.Modding;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Models.Events;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Nodes.CommonUi;
using MegaCrit.Sts2.Core.Nodes.Screens.Capstones;
using MegaCrit.Sts2.Core.Nodes.Screens.Map;
using MegaCrit.Sts2.Core.Nodes.Screens.Overlays;
using MegaCrit.Sts2.Core.Random;
using MegaCrit.Sts2.Core.Runs;
using MegaCrit.Sts2.Core.Saves;
using MegaCrit.Sts2.Core.Settings;
using MegaCrit.Sts2.Core.Unlocks;
using SpireAdvisor;
using SpireAdvisor.Decisions;
using SpireAdvisor.Game;
using SpireHost.Driver;
using Sts2Coach;

[assembly: System.Runtime.CompilerServices.IgnoresAccessChecksTo("sts2")]
[assembly: System.Runtime.CompilerServices.IgnoresAccessChecksTo("Sts2Coach")]

namespace System.Runtime.CompilerServices
{
    [AttributeUsage(AttributeTargets.Assembly, AllowMultiple = true)]
    internal sealed class IgnoresAccessChecksToAttribute(string assemblyName) : Attribute
    {
        public string AssemblyName { get; } = assemblyName;
    }
}

namespace CoachTest
{
    /// <summary>
    /// TEST ONLY. Reads plan.json (env STS2_COACH_TEST), starts the runs in it and answers every decision that the coach shows through the
    /// game's own buttons: the AI's first choice, or now and then another move. Writes what it did to driver.jsonl, so that
    /// tests/play_in_game.py can compare it with what the coach says the player did; saves pictures of the screen.
    /// </summary>
    [ModInitializer("Init")]
    public static class Driver
    {
        private static JsonObject _plan = new();
        private static string _out = "";
        private static readonly Stopwatch Clock = Stopwatch.StartNew();
        private static readonly Dictionary<string, int> Shots = new();
        private static int _shot, _run;
        private static System.Random _dice = new(1);

        public static ScanResult? Scan => Entry.Loop?._scanner._result;

        private static CoachLoop Coach => Entry.Loop!;

        public static void Init()
        {
            string? file = System.Environment.GetEnvironmentVariable("STS2_COACH_TEST");
            if (string.IsNullOrEmpty(file)) return;
            _plan = (JsonObject)JsonNode.Parse(File.ReadAllText(file))!;
            _out = Path.GetDirectoryName(file)!;
            Callable.From(() => { _ = Main(); }).CallDeferred();
        }

        private static void Say(string what, JsonObject? more = null)
        {
            JsonObject o = new() { ["t"] = Math.Round(Clock.Elapsed.TotalSeconds, 2), ["run"] = _run, ["what"] = what };
            foreach ((string k, JsonNode? v) in more ?? new JsonObject()) o[k] = v?.DeepClone();
            File.AppendAllText(Path.Combine(_out, "driver.jsonl"), o.ToJsonString(new JsonSerializerOptions { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping }) + "\n");
        }

        private static async Task Main()
        {
            int code = 1;
            try
            {
                for (int i = 0; NGame.Instance == null && i < 600; i++) await Assist.Frames(1);
                await NGame.Instance!.GameStartupComplete;
                Say("game is up");
                if (!await Until(() => Entry.Loop != null, 30)) throw new Exception("the coach did not start");
                bool connected = await Until(() => Coach._client.Connected || Coach._server?.Problem != null, 90) && Coach._client.Connected;
                await Wait(0.3);
                Say("coach", new JsonObject { ["connected"] = connected, ["panel"] = Coach._hud.Dump() });
                if (!connected) throw new Exception("no answer from the AI");
                await Wait(1);
                Shot("menu");
                SaveManager.Instance.PrefsSave.FastMode = FastModeType.Fast;
                SaveManager.Instance.PrefsSave.UploadData = false;
                SaveManager.Instance.SetFtuesEnabled(enabled: false);
                AutoSlayUnlocks.Apply(SaveManager.Instance.Progress, AutoSlayMode.Dread, false);
                Engine.TimeScale = (double?)_plan["time_scale"] ?? 1;
                foreach (JsonNode? run in (JsonArray)_plan["runs"]!)
                {
                    _run++;
                    _dice = new System.Random(_run);
                    await Play((JsonObject)run!);
                }
                code = 0;
            }
            catch (Exception e)
            {
                Say("error", new JsonObject { ["error"] = e.ToString() });
                Shot("error");
            }
            Say("quit", new JsonObject { ["code"] = code });
            NGame.Instance!.GetTree().Quit(code);
        }

        private static async Task<bool> Until(Func<bool> done, double seconds)
        {
            double end = Clock.Elapsed.TotalSeconds + seconds;
            while (!done())
            {
                if (Clock.Elapsed.TotalSeconds > end) return false;
                await Assist.Frames(1);
            }
            return true;
        }

        private static async Task Wait(double seconds) => await Until(() => false, seconds);

        private static void Shot(string name)
        {
            if (_plan["full_run"] != null && _plan["render"] == null) return;
            try
            {
                using Image im = NGame.Instance!.GetViewport().GetTexture().GetImage();
                string file = $"{++_shot:D3}-{name}.jpg";
                im.SaveJpg(Path.Combine(_out, file), 0.88f);
                Say("shot", new JsonObject { ["file"] = file, ["panel"] = Entry.Loop?._hud.Dump() });
            }
            catch (Exception e) { Say("no shot", new JsonObject { ["error"] = e.Message }); }
        }

        private static async Task Play(JsonObject run)
        {
            string name = (string)run["character"]!, seed = (string)run["seed"]!;
            bool dread = (bool?)run["dread"] ?? false;
            double seconds = (double)run["seconds"]!, other = (double?)run["other"] ?? 0;
            Coach._cfg.Language = (string?)run["language"] ?? "auto";
            Coach._rebuild = true;
            CharacterModel character = ModelDb.AllCharacters.First(c => c.Id.Entry == name);
            Player player = Player.CreateForNewRun(character, UnlockState.all, 1UL);
            List<ActModel> acts = ActModel.GetRandomList(new Rng(StringHelper.GetDeterministicHashCode(seed), "act_selection"), UnlockState.all, false).ToList();
            int hp = (int?)run["hp"] ?? 0;
            if (hp > 0)
            {
                player.Creature.SetMaxHpInternal(hp);
                player.Creature.SetCurrentHpInternal(hp);
            }
            Say("start", new JsonObject { ["character"] = name, ["dread"] = dread, ["seed"] = seed });
            if (run["resume"] != null)   // the "Continue" of the main menu
            {
                MegaCrit.Sts2.Core.Nodes.Screens.MainMenu.NMainMenu menu = Assist.FindAll<MegaCrit.Sts2.Core.Nodes.Screens.MainMenu.NMainMenu>(NGame.Instance!).First();
                if (!Assist.Clickable(menu._continueButton)) throw new Exception("there is no run to continue");
                menu._continueButton.ForceClick();
            }
            else await NewRun(player, character, acts, seed, dread);
            bool matrix = _plan["combat_matrix"] != null;
            bool full = _plan["full_run"] != null;
            int fights = 0;
            bool bossShot = false;
            CombatRoom? active = null;
            if (matrix)
            {
                // TEST ONLY. Stage nine fights before the real act boss. The game generates
                // the encounters and saves the map so the worker can replay the same rooms.
                foreach (MapPoint point in RunManager.Instance.DebugOnlyGetState()!.Map.GetAllMapPoints())
                    if (point.coord.row >= 1 && point.PointType != MapPointType.Boss)
                        point.PointType = point.coord.row switch
                        {
                            1 or 2 or 3 or 5 or 6 or 7 or 12 => MapPointType.Monster,
                            10 or 14 => MapPointType.Elite,
                            9 => MapPointType.Treasure,
                            _ => MapPointType.RestSite,
                        };
            }
            double end = Clock.Elapsed.TotalSeconds + seconds;
            long serial = -1;
            int same = 0, tries = 0;
            DecisionKind? lastKind = null;
            HashSet<int> returned = new();
            double since = Clock.Elapsed.TotalSeconds, moved = since;
            ScanState last = ScanState.NoRun;
            while (Clock.Elapsed.TotalSeconds < end)
            {
                await Assist.Frames(1);
                double now = Clock.Elapsed.TotalSeconds;
                if (Coach._state == ScanState.NoRun && last != ScanState.NoRun) break;
                last = Coach._state;
                // Pandora's Box can open a read-only list of the transformed cards.
                if (full && now - moved > 1 && NCapstoneContainer.Instance is { InUse: true } cap &&
                    cap.CurrentCapstoneScreen?.GetType().Name is "NSimpleCardsViewScreen" or "NCardsViewScreen" or "NDeckViewScreen")
                {
                    Say("closed card list", new JsonObject { ["screen"] = cap.CurrentCapstoneScreen.GetType().Name });
                    cap.Close();
                    await Wait(0.25);
                    continue;
                }
                if (Assist.TryDismissFtueModal()) { await Wait(0.2); continue; }
                // The Architect may present successive lines with identical policy inputs.
                // The coach deduplicates those observations, but each line needs a click.
                if (full && lastKind == DecisionKind.Event && now - moved > 1 && !Assist.Running &&
                    RunManager.Instance.DebugOnlyGetState() is { CurrentRoom: EventRoom } currentRun &&
                    RunManager.Instance.EventSynchronizer.GetEventForPlayer(currentRun.Players[0]) is TheArchitect architect &&
                    NRun.Instance?.EventRoom?.Layout?.OptionButtons.FirstOrDefault(b => b.Option != null && Assist.Clickable(b)) is { } button)
                {
                    Say("dialogue", new JsonObject { ["line"] = architect.CurrentLineIndex });
                    button.ForceClick();
                    moved = now;
                    continue;
                }
                if (now - moved > (matrix || full ? 50 : 25))
                {
                    Say("stuck", new JsonObject { ["state"] = Coach._state.ToString(), ["note"] = Scan?.Note, ["overlay"] = NOverlayStack.Instance?.Peek()?.GetType().Name, ["modal"] = NModalContainer.Instance?.OpenModal?.GetType().Name });
                    Shot("stuck");
                    if (++tries >= 3) break;
                    moved = now;
                    serial = -1;
                }
                if (Coach._state is not (ScanState.Ask or ScanState.Auto) || Coach._hash == 0 || Coach._serial == serial) { since = now; continue; }
                if (Coach._state == ScanState.Ask && (Coach._shown != Coach._serial || Coach._moves == null)) { since = now; continue; }
                if (Coach._peek)   // the open map is only looked at: its advice is there too, then back
                {
                    if (now - since < 0.3) continue;
                    Say("looked at the map", new JsonObject { ["panel"] = Coach._hud.Dump() });
                    CloseMap();
                    await Wait(0.8);
                    continue;
                }
                if (InputLog.Events.Count > 0 || Assist.Running || Scan is not { } r || r.State != Coach._state) { since = now; continue; }
                if (now - since < (matrix || full ? 0.035 : 0.12)) continue;
                Decision d = r.Decision;
                bool ask = Coach._state == ScanState.Ask;
                if (full && _plan["render"] != null && !bossShot && ask && d.Kind == DecisionKind.Combat &&
                    d.Episode.Run.CurrentRoom is CombatRoom { RoomType: RoomType.Boss } &&
                    Coach._asked?.Reply?["search"]?["status"]?.GetValue<string>() == "ok")
                {
                    bossShot = true;
                    await Assist.Frames(3);
                    Shot("boss-search");
                }
                if (matrix)
                {
                    if (active != null && d.Kind is DecisionKind.Reward or DecisionKind.CardReward or DecisionKind.Map)
                    {
                        Say("fight_end", new JsonObject { ["fight"] = fights, ["room"] = active.RoomType.ToString() });
                        active = null;
                        if (fights == 10) break;
                    }
                    if (d.Kind == DecisionKind.Map)
                    {
                        string mode = (fights + 1) switch { 1 or 2 or 8 => "all", 5 or 6 or 9 => "elite", _ => "boss" };
                        if (Coach._cfg.Lookahead != mode)
                        {
                            ChooseScope(mode);
                            await Assist.Frames(3);
                            continue;
                        }
                    }
                    if (active == null && d.Kind == DecisionKind.Combat && d.Episode.Run.CurrentRoom is CombatRoom room)
                    {
                        active = room;
                        Say("fight", new JsonObject { ["fight"] = ++fights, ["room"] = room.RoomType.ToString(),
                            ["enemy"] = room.Encounter.Id.Entry, ["mode"] = Coach._cfg.Lookahead, ["floor"] = d.Episode.Run.TotalFloor });
                    }
                }
                int row = 0;
                if (ask)
                {
                    List<CoachLoop.Move> moves = Coach._moves!;
                    int k = other > 0 && moves.Count > 1 && _dice.NextDouble() < other ? 1 + _dice.Next(Math.Min(4, moves.Count - 1)) : 0;
                    row = moves[k].First;
                    if (row >= d.Actions.Count || !Sts2Coach.Labels.Of(d, row).Equals(Coach._labels[row], StringComparison.Ordinal)) { since = now; continue; }
                }
                if (run["back"] != null && d.Kind == DecisionKind.Map && lastKind == DecisionKind.Reward && NOverlayStack.Instance?.Peek() != null && d.Episode?.Run?.TotalFloor is { } fl && returned.Add(fl))
                {
                    // back to the rewards that were left, once per floor
                    Say("back to the rewards");
                    CloseMap();
                    await Wait(0.8);
                    continue;
                }
                if (run["back"] != null && d.Kind == DecisionKind.Combat && NMapScreen.Instance is { IsOpen: false } map && _dice.NextDouble() < 0.1)
                {
                    Say("map during a fight", new JsonObject { ["step"] = Coach._step });
                    map.Open(false);
                    await Wait(0.8);
                    Shot("map-in-fight");
                    CloseMap();
                    await Wait(0.8);
                }
                string kind = d.Kind + (d.Context is CardSelectContext sc ? "-" + sc.Kind : "");
                int seen = Shots.GetValueOrDefault(kind);
                if (ask && seen < ((int?)_plan["shots_per_kind"] ?? 1))
                {
                    Shots[kind] = seen + 1;
                    await Wait(0.8);
                    Shot(kind);
                    if (_plan["languages"] is JsonArray langs && seen == 0 && d.Kind is DecisionKind.Combat or DecisionKind.CardReward) await Languages(langs, kind);
                    if (run["keys"] != null && seen == 0 && d.Kind == DecisionKind.Combat) await Keys();
                    since = Clock.Elapsed.TotalSeconds;
                    continue;
                }
                Say(ask ? "move" : "only", new JsonObject
                {
                    ["step"] = Coach._step, ["serial"] = Coach._serial, ["kind"] = kind, ["verb"] = d.Actions[row].Verb.ToString(), ["row"] = row,
                    ["label"] = Coach._labels[row], ["floor"] = d.Episode?.Run?.TotalFloor, ["panel"] = _plan["panel"] != null ? Coach._hud.Dump() : null,
                });
                lastKind = d.Kind;
                if (serial != Coach._serial) same = 0;
                serial = Coach._serial;
                moved = now;
                long failed = Assist.Failed;
                Assist.Apply(d, row);
                await Until(() => !Assist.Running, 10);
                if (Assist.Failed != failed)
                {
                    Say("click failed", new JsonObject { ["label"] = Coach._labels[row], ["kind"] = kind });
                    await Wait(0.5);
                    if (++same < 6) serial = -1;
                }
            }
            RunState? state = RunManager.Instance.DebugOnlyGetState();
            Say("end", new JsonObject { ["floor"] = state?.TotalFloor, ["state"] = Coach._state.ToString(), ["note"] = Scan?.Note, ["over"] = Coach._runOver, ["agreement"] = $"{Coach._same}/{Coach._compared}" });
            if (full)
            {
                if (!Coach._runOver || state == null) throw new Exception("run ended before game over");
                Say("terminal", new JsonObject { ["hp"] = state.Players[0].Creature.CurrentHp, ["floor"] = state.TotalFloor });
                return;
            }
            await Wait(2.5);
            Shot("end");
            await NGame.Instance!.ReturnToMainMenu();
            await Wait(2);
        }

        private static async Task NewRun(Player player, CharacterModel character, List<ActModel> acts, string seed, bool dread)
        {
            await NGame.Instance!.Transition.FadeOut(0.3f, character.CharacterSelectTransitionPath);
            await NGame.Instance!.StartNewSingleplayerRun(player, true, acts, Array.Empty<ModifierModel>(), seed, dread ? GameMode.Dread : GameMode.Standard, false, 10);
        }

        private static async Task Press(Key key, string name)
        {
            foreach (bool down in new[] { true, false })
            {
                Input.ParseInputEvent(new InputEventKey { Keycode = key, PhysicalKeycode = key, Pressed = down });
                await Wait(0.15);
            }
            await Wait(0.4);
            Say("key", new JsonObject { ["key"] = key.ToString(), ["does"] = name, ["visible"] = Coach._hud.Visible, ["badges"] = Coach._marks.Enabled, ["think"] = Coach._cfg.ThinkFirst, ["panel"] = Coach._hud.Dump() });
            Shot("key-" + name);
        }

        private static void ChooseScope(string mode)
        {
            OptionButton menu = Assist.FindAll<OptionButton>(Coach._hud._panel).Single(b => b.Name == "Lookahead");
            int index = CombatSearch.Modes.IndexOf(mode);
            menu.Selected = index;
            menu.EmitSignal(OptionButton.SignalName.ItemSelected, index);
            if (Coach._cfg.Lookahead != mode || Sts2Coach.Config.Load(Coach._cfg._path).Lookahead != mode)
                throw new Exception($"lookahead setting {mode} was not saved");
            Say("mode", new JsonObject { ["mode"] = mode });
        }

        /// <summary>The coach's keys, lookahead menu, fold button and dragging.</summary>
        private static async Task Keys()
        {
            if (Coach._cfg.Lookahead == "all")
            {
                int step = Coach._step;
                foreach (string mode in new[] { "off", "all" })
                {
                    long serial = Coach._serial;
                    ChooseScope(mode);
                    if (!await Until(() => Coach._serial > serial && Coach._shown == Coach._serial && Coach._moves != null, 45)
                        || Coach._step != step || Coach._searching != (mode == "all"))
                        throw new Exception($"could not change lookahead to {mode} at step {step}");
                    await Wait(0.2);
                    Shot("lookahead-" + mode);
                }
            }
            await Press(Key.F7, "think-first");
            await Press(Key.F9, "reveal");
            await Press(Key.F7, "think-off");
            await Press(Key.F6, "badges-off");
            await Press(Key.F6, "badges-on");
            await Press(Key.F8, "hidden");
            await Press(Key.F8, "shown");
            PanelContainer panel = Coach._hud._panel;
            Button fold = Assist.FindAll<Button>(panel).First(b => b.Text == "–");
            fold.EmitSignal(BaseButton.SignalName.Pressed);
            await Wait(0.3);
            Shot("folded");
            Assist.FindAll<Button>(panel).First(b => b.Text == "+").EmitSignal(BaseButton.SignalName.Pressed);
            await Wait(0.3);
            Vector2 from = panel.Position, grip = from + new Vector2(60, 70);
            Viewport view = panel.GetViewport();
            view.PushInput(new InputEventMouseButton { ButtonIndex = MouseButton.Left, Pressed = true, Position = grip, GlobalPosition = grip });
            view.PushInput(new InputEventMouseMotion { Position = grip + new Vector2(-700, 60), GlobalPosition = grip + new Vector2(-700, 60), ButtonMask = MouseButtonMask.Left });
            view.PushInput(new InputEventMouseButton { ButtonIndex = MouseButton.Left, Pressed = false, Position = grip + new Vector2(-700, 60), GlobalPosition = grip + new Vector2(-700, 60) });
            await Wait(0.3);
            Say("dragged", new JsonObject { ["from"] = from.ToString(), ["to"] = panel.Position.ToString(), ["saved"] = $"{Coach._cfg.HudX}, {Coach._cfg.HudY}", ["events_in_game"] = InputLog.Events.Count });
            Shot("dragged");
        }

        private static void CloseMap()
        {
            NMapScreen? map = NMapScreen.Instance;
            if (map is { IsOpen: true }) map._backButton.ForceClick();
        }

        private static async Task Languages(JsonArray langs, string kind)
        {
            string before = Coach._cfg.Language;
            foreach (JsonNode? l in langs)
            {
                Coach._cfg.Language = (string)l!;
                Coach._rebuild = true;
                await Wait(0.2);
                await Until(() => Coach._shown == Coach._serial && Coach._moves != null && !Coach._again, 5);
                await Wait(0.7);
                Shot($"{kind}-{l}");
            }
            Coach._cfg.Language = before;
            Coach._rebuild = true;
            await Wait(0.2);
            await Until(() => Coach._shown == Coach._serial && Coach._moves != null && !Coach._again, 5);
        }
    }
}
