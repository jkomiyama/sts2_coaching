using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Diagnostics.CodeAnalysis;
using System.IO;
using System.Linq;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;
using Godot;
using MegaCrit.Sts2.Core.Events;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Nodes.CommonUi;
using MegaCrit.Sts2.Core.Nodes.Screens.Capstones;
using MegaCrit.Sts2.Core.Nodes.Screens.Map;
using SpireAdvisor;
using SpireAdvisor.Advisor;
using SpireAdvisor.Decisions;
using SpireAdvisor.Game;
using SpireAdvisor.Ui;
using SpireHost.Driver;
using SpireHost.Driver.Combat;

namespace Sts2Coach;

/// <summary>
/// Runs on every frame of the game: looks for a decision of the player, sends its public observation to the AI, shows the answer, and when
/// the player has moved, compares the move with it. It never waits for the network, and it only reads the game. (The scan and the way the
/// player's move is recognized are SpireAdvisor's.)
/// </summary>
public sealed class CoachLoop
{
    /// <summary>A move of the AI's list; identical copies of a card are one move with their probabilities added.</summary>
    private sealed record Move(string Label, double Prob, int First, HashSet<int> Rows);

    /// <summary>A decision the player is asked to make.</summary>
    private sealed class Asked
    {
        public required List<LegalAction> Actions;
        public required List<string> Labels;
        public required DecisionKind Kind;
        public required string Where;
        public required int Step;
        public CardSelectBuilder? Selection;
        public int[] Picked = Array.Empty<int>();
        public ulong Hash;
        public List<Move>? Moves;
        public JsonObject? Reply;
    }

    private sealed record Difference(string Where, string Mine, string Best, double BestProb, double MineProb);

    private readonly Config _cfg;
    private readonly FrameSource _frames;
    private readonly Node _root, _game;
    private readonly LocalServer? _server;
    private readonly string _gameVersion;
    private readonly Scanner _scanner;
    private readonly CoachClient _client;
    private readonly CombatSearch _search = new();
    private bool _searching;
    private string _searchStatus = "";
    private readonly Key _badgesKey, _thinkKey, _hideKey, _revealKey;
    private readonly HashSet<Key> _down = new();
    private readonly string _session = Guid.NewGuid().ToString("N")[..8];
    private readonly Stopwatch _clock = Stopwatch.StartNew();
    private Hud _hud;
    private Highlighter _marks;
    private double _nextScan, _lastFrame, _busySince = -1, _nextMarks;
    private int _generation = -1;
    private bool _rebuild;
    private string _lastError = "", _model = "";

    // the decision on the screen
    private ScanState _state = ScanState.NoRun;
    private ulong _hash;
    private long _serial, _shown = -1, _revealed = -1;
    private int _episode = -1, _step, _auto;
    private bool _again;            // the same decision is asked again: its step number stays
    private bool _peek;             // the open map, looked at during another decision
    private DecisionKind _kind;
    private CardSelectKind _selectKind;
    private CardSelectBuilder? _selection;
    private readonly List<LegalAction> _actions = new();
    private readonly List<CardModel> _picked = new();
    private List<string> _labels = new(), _faces = new();
    private List<Move>? _moves;
    private string _where = "", _serverError = "";
    private bool _marked, _covered;

    // the last decision the player was asked, until the move is known
    private Asked? _asked;
    private int _prevAction = -1, _prevStep = -1;
    private const int NoMove = -2;   // (see coach_engine.py)

    // this run so far
    private int _same, _compared;
    private readonly List<Difference> _differences = new();
    private bool _runOver;

    public CoachLoop(Config cfg, FrameSource frames, Node root, Node game, LocalServer? server, string gameVersion)
    {
        (_cfg, _frames, _root, _game, _server, _gameVersion) = (cfg, frames, root, game, server, gameVersion);
        _scanner = new Scanner(frames);
        _client = new CoachClient("127.0.0.1", server != null ? server.Port : cfg.Port);   // this PC only
        _badgesKey = KeyOf(cfg.BadgesKey, Key.F6);
        _thinkKey = KeyOf(cfg.ThinkKey, Key.F7);
        _hideKey = KeyOf(cfg.HideKey, Key.F8);
        _revealKey = KeyOf(cfg.RevealKey, Key.F9);
        Build(true);
    }

    public RunContext? CurrentRunContext => _scanner.EnsureRunContext();

    public RunContext? CurrentRunContextFromHook => _scanner.EnsureRunContext(fromHook: true);

    private static Key KeyOf(string name, Key otherwise) => Enum.TryParse(name, true, out Key k) ? k : otherwise;

    [MemberNotNull(nameof(_hud), nameof(_marks))]
    private void Build(bool visible)
    {
        Texts.Use(_cfg.Language);
        Fonts.Load(_game);
        _hud = new Hud(_root, _cfg, visible)
        {
            Moved = p => { (_cfg.HudX, _cfg.HudY) = (p.X, p.Y); _cfg.Save(); },
            Folded = f => { _cfg.HudFolded = f; _cfg.Save(); },
            LanguageChosen = l => { _cfg.Language = l; _cfg.Save(); _rebuild = true; },   // (not inside the menu's own signal)
            SearchChosen = mode =>
            {
                _cfg.Lookahead = mode;
                _cfg.Save();
                // Keep map/reward navigation intact when changing the scope between fights.
                if (_state == ScanState.Ask && !_peek && _kind is DecisionKind.Combat or DecisionKind.CardSelect)
                    _rebuild = true;
            },
        };
        _hud.SetModel(_model);
        _marks = new Highlighter(_root, _cfg.HudScale) { Enabled = _cfg.Badges };
        _marked = false;
        Log.Info($"language {Texts.Language} (setting {_cfg.Language}, game {Texts.GameLanguage})");
    }

    // ---- every frame ---------------------------------------------------------------------------------------------------

    public void OnFrame()
    {
        double now = _clock.Elapsed.TotalMilliseconds;
        try
        {
            if (_rebuild) Rebuild();
            Keys();
            Connection();
            Poll();
            if (now >= _nextScan)
            {
                _nextScan = now + 50;
                Step(now);
                _lastError = "";
            }
            if (_marked && (now >= _nextMarks || Covered() != _covered))
            {
                _nextMarks = now + 400;   // (cards that were drawn or moved since get their badge)
                Mark();
            }
            _marks.Update((now - _lastFrame) / 1000);
        }
        catch (Exception e)
        {
            string s = e.GetType().Name + ": " + e.Message;
            if (s != _lastError)
            {
                _lastError = s;
                Log.Error("loop: " + e);
            }
            _hud.SetStatus(Texts.Get("internal", s), bad: true);
        }
        _lastFrame = now;
    }

    /// <summary>After a change of the language.</summary>
    private void Rebuild()
    {
        _rebuild = false;
        bool visible = _hud.Visible;
        _hud.Dispose();
        _marks.Dispose();
        Build(visible);
        if (_state is ScanState.NoRun or ScanState.Multiplayer) { ShowSummary(); return; }
        if (_compared > 0) _hud.SetAgreement(Texts.Get("agreement", 100 * _same / _compared, _same, _compared));
        _again = _state == ScanState.Ask && _step > 0 && !_peek;   // the decision on the screen is asked again, for its labels (not a look at the map)
        _asked = null;
        _hash = 0;
        _nextScan = 0;
    }

    private void Keys()
    {
        if (Pressed(_badgesKey))
        {
            _marks.Enabled = _cfg.Badges = !_cfg.Badges;
            _cfg.Save();
            Render();
        }
        if (Pressed(_thinkKey))
        {
            _cfg.ThinkFirst = !_cfg.ThinkFirst;
            _cfg.Save();
            _revealed = -1;
            Render();
            _hud.SetStatus(Texts.Get(_cfg.ThinkFirst ? "think_on" : "think_off"));
        }
        if (Pressed(_hideKey)) _hud.Visible = !_hud.Visible;
        if (Pressed(_revealKey))
        {
            _revealed = _serial;
            Render();
        }
    }

    private bool Pressed(Key k)
    {
        if (Input.IsKeyPressed(k)) return _down.Add(k);
        _down.Remove(k);
        return false;
    }

    // ---- the AI's server ----------------------------------------------------------------------------------------------

    private void Connection()
    {
        if (!_client.Connected || _client.ConnectGeneration == _generation) return;
        _generation = _client.ConnectGeneration;
        JsonObject hello = _client.Hello!;
        Log.Info("connected: " + hello.ToJsonString());
        _frames.SetResetFlags((int)hello["reset_flags"]!);
        if (_frames.EffectiveResetFlags != _frames.CurrentResetFlags) Log.Warn("the known cards of the draw pile are not sent: not every patch was installed");
        _model = $"{(string?)hello["model"]} · {(int)hello["updates"]!:N0} · {(string?)hello["device"]}";
        _hud.SetModel(_model);
        _again |= _state == ScanState.Ask && _step > 0;   // ask the decision on the screen (again)
        _asked = null;
        _prevAction = _prevStep = -1;
        _hash = 0;
        _nextScan = 0;
    }

    /// <summary>What stands in the way of advice, or "".</summary>
    private string Trouble(out bool bad)
    {
        bad = _serverError.Length > 0;
        if (_client.Connected) return _serverError;
        if (_server?.Problem is { } p)
        {
            bad = true;
            return Texts.Get(p.Item1, p.Item2);
        }
        bad = _server == null && _client.Status.Length > 0;
        return bad ? Texts.Get("failed", _client.Status) : Texts.Get("starting");
    }

    private void Poll()
    {
        JsonObject? reply = _client.TakeReply(out long serial);
        if (reply == null || serial != _serial) return;
        if ((bool?)reply["ok"] != true)
        {
            string error = (string?)reply["error"] ?? "?";
            Log.Error($"decision {serial}: {error}");
            _serverError = Texts.Get("error", error);
            Render();
            return;
        }
        _shown = serial;
        List<Move> ranked = Merge((JsonArray)reply["actions"]!);
        if (reply["search"] is JsonObject details)
        {
            string status = (string)details["status"]!;
            Log.Info($"lookahead {serial}: {details.ToJsonString()}");
            if (status == "ok")
            {
                int best = (int)details["best"]!;
                ranked = ranked.OrderByDescending(m => m.Rows.Contains(best)).ToList();
                _searchStatus = Texts.Get("search_done", (int)details["visits"]!);
            }
            else if (status == "fallback") _searchStatus = Texts.Get("search_fallback");
        }
        else if (_searching) _searchStatus = Texts.Get("search_fallback");
        if (_state == ScanState.Ask && !_peek && _asked != null) (_asked.Moves, _asked.Reply) = (ranked, reply);
        _moves = ForDisplay(ranked, _actions);
        _hud.SetNumbers((double?)reply["pwin"], (double?)reply["hp"], (double?)reply["floors"]);
        Log.Info($"decision {serial}: {(double)reply["ms"]!:0} ms, win {(double)reply["pwin"]!:0.000}, {string.Join(", ", _moves.Take(3).Select(m => $"{m.Label} {m.Prob:0.000}"))}{((bool?)reply["forgot"] == true ? ", the last move is unknown to the AI" : "")}");
        Render();
    }

    // Trial.DoubleDown opens the abandon-run confirmation. Omit that button
    // from advice and feedback only. Keep the model reply and decision log intact.
    private static List<Move> ForDisplay(List<Move> ranked, List<LegalAction> actions)
    {
        int abandon = actions.FindIndex(a => a.Verb == Verb.ChooseOption &&
            a.Source.Object is EventOption { TextKey: "TRIAL.pages.REJECT.options.DOUBLE_DOWN" });
        return abandon < 0 ? ranked : ranked.FindAll(m => !m.Rows.Contains(abandon));
    }

    private List<Move> Merge(JsonArray actions)
    {
        Dictionary<string, Move> moves = new();
        foreach (JsonNode? a in actions)
        {
            if ((bool)a!["out"]!) continue;   // a move the AI does not rate
            int row = (int)a["row"]!;
            double p = (double)a["prob"]!;
            // The first of several copies is the one the AI likes best (the answer is sorted), so it gets the badge.
            moves[_faces[row]] = moves.TryGetValue(_faces[row], out Move? m) ? m with { Prob = m.Prob + p, Rows = new HashSet<int>(m.Rows) { row } }
                : new Move(_labels[row], p, row, new HashSet<int> { row });
        }
        return moves.Values.OrderByDescending(m => m.Prob).ToList();
    }

    /// <summary>Equal for moves that look the same to the player: copies of a card with everything on its face equal, on the same target.</summary>
    private static string Face(LegalAction a, string label, int row) =>
        a.Verb is Verb.PlayCard or Verb.SelectCard && a.Source.Object is CardModel c ? label + "|" + CardClassKey.Of(c) : label + "|" + row;

    // ---- the decision on the screen ------------------------------------------------------------------------------------

    private void Step(double now)
    {
        ScanResult r = _scanner.Scan();
        if (r.State is ScanState.NoRun or ScanState.Multiplayer)
        {
            if (_state is not (ScanState.NoRun or ScanState.Multiplayer)) EndRun(r);
            _state = r.State;
            string trouble = Trouble(out bool bad);
            if (r.State == ScanState.Multiplayer) _hud.SetStatus(Texts.Get("multiplayer"));
            else _hud.SetStatus(trouble.Length > 0 ? trouble : _runOver ? "" : Texts.Get("ready"), bad);
            return;
        }
        if (_scanner.Episode != _episode) NewRun();
        if (r.State == ScanState.Busy)
        {
            if (_marked) _marks.Clear();
            _marked = false;
            _again = false;   // the decision on the screen has been left: the next one is new, not the same asked again
            if (_state is ScanState.NoRun or ScanState.Multiplayer) _state = ScanState.Busy;
            if (_busySince < 0) _busySince = now;
            string trouble = Trouble(out bool bad);
            if (trouble.Length > 0) _hud.SetStatus(trouble, bad);
            else if (now - _busySince > 600) _hud.SetStatus(Texts.Get(r.Note == "EnemySide" ? "enemy_turn" : "waiting"));   // (not for every played card)
            return;
        }
        bool wasBusy = _busySince >= 0;
        _busySince = -1;
        Decision d = r.Decision;
        bool ask = r.State == ScanState.Ask;
        // At the start of a new act the old rewards may still be fading out underneath.
        bool peek = d.Kind == DecisionKind.Map && d.Episode.Run.VisitedMapCoords.Count != 0 &&
            !LeftRewards() && (r.MapPeek || (_asked != null && _asked.Kind != DecisionKind.Map && InputLog.Events.Count == 0));
        int step = _again && ask && !peek && _step > 0 ? _step : _step + 1;
        byte[] frame = _frames.Encode(d, _episode, step, _auto);
        ulong hash = FrameSource.ContentHash(frame);
        if (hash == _hash)
        {
            if (_asked != null && ask && !_peek && InputLog.Events.Count > 0) InputLog.PruneUnmatched(_asked.Actions);
            if (wasBusy || !_client.Connected) Render();
            return;
        }
        // Back at the decision that is still open (the map was only looked at): nothing new for the AI's memory.
        bool back = ask && !peek && _asked != null && hash == _asked.Hash && InputLog.Events.Count == 0;
        if (back && step != _asked!.Step) frame = _frames.Encode(d, _episode, _asked.Step, _auto);
        bool confirmOnly = r.State == ScanState.Auto && r.UiOnly;
        if (!back && !peek && !confirmOnly) Resolve(r);

        _hash = hash;
        _state = r.State;
        _peek = peek;
        _kind = d.Kind;
        _selection = d.Kind == DecisionKind.CardSelect ? r.Selection : null;
        _picked.Clear();
        _selectKind = CardSelectKind.Unknown;
        if (d.Context is CardSelectContext sc)
        {
            _selectKind = sc.Kind;
            _picked.AddRange(sc.Picked);
        }
        _actions.Clear();
        _actions.AddRange(d.Actions);
        _labels = Enumerable.Range(0, d.Actions.Count).Select(i => Labels.Of(d, i)).ToList();
        _faces = _labels.Select((l, i) => Face(d.Actions[i], l, i)).ToList();
        _where = Where(d);
        _moves = null;
        _serverError = "";
        _marked = false;
        _marks.Clear();

        Request req = new() { Serial = ++_serial, Frame = frame };
        req.Header["op"] = "infer";
        req.Header["id"] = _serial;
        req.Header["game"] = _session + "-" + _episode;
        bool next = ask && !peek && !back;
        if (next)
        {
            _step = step;
            _again = false;
            _auto = 0;
            req.Header["prev_action"] = _prevAction;
            if (_prevStep >= 0) req.Header["prev_step_id"] = _prevStep;
            _asked = new Asked
            {
                Actions = new List<LegalAction>(d.Actions), Labels = _labels, Kind = d.Kind, Where = _where, Step = _step, Hash = hash,
                Selection = r.Selection, Picked = r.Selection != null ? (int[])r.Selection.Context.OptionPicked.Clone() : Array.Empty<int>(),
            };
            _prevAction = _prevStep = -1;
        }
        else if (r.State == ScanState.Auto && !r.UiOnly && !peek) _auto++;
        req.Header["peek"] = !next;
        _searchStatus = "";
        _searching = ask && !peek && _search.Prepare(req.Header, d, _cfg.Lookahead, hash);
        if (_searching) req.Header["groups"] = JsonSerializer.SerializeToNode(_faces.Select(face => _faces.IndexOf(face)));
        if (_cfg.DumpFrames)
        {
            string dir = Path.Combine(Log.Dir, "frames", _session + "-" + _episode);
            Directory.CreateDirectory(dir);
            File.WriteAllBytes(Path.Combine(dir, $"{_serial:D5}-{d.Kind}{(next ? "" : ask ? "-peek" : "-auto")}.bin"), frame);
        }
        if (ask) _client.Post(req);   // (with one legal move the training does not ask the AI either)
        Log.Info($"decision {_serial} {r.State} {d.Kind}: {d.Actions.Count} moves, {frame.Length} bytes{(next ? $", step {_step}" : peek ? ", peek" : "")}");
        Render();
    }

    /// <summary>The player has left the reward screen with something on it: the map on top of it is the next decision, not a look.</summary>
    private bool LeftRewards() => _asked is { Kind: DecisionKind.Reward } a && InputLog.Match(a.Actions, InputLog.Events) is >= 0 and int k && a.Actions[k].Verb == Verb.Proceed;

    private static string Where(Decision d)
    {
        List<string> parts = new() { Labels.Kind(d.Kind) };
        if (d.Episode?.Run is { } run)
        {
            parts.Add(Texts.Get("act", run.CurrentActIndex + 1));
            parts.Add(Texts.Get("floor", run.TotalFloor));
            if (d.Context is CombatContext { State: { } combat })
            {
                parts.Add(Texts.Get("turn", combat.RoundNumber));
                if (run.Players[0].PlayerCombatState is { } p) parts.Add(Texts.Get("energy") + " " + p.Energy);
            }
        }
        if (d.Context is CardSelectContext sc) parts.Add(Texts.Get("picked", sc.Picked.Count, sc.MaxSelect));
        return string.Join(" · ", parts);
    }

    private void Render()
    {
        if (_state is not (ScanState.Ask or ScanState.Auto)) return;
        _hud.SetContext(_where);
        string trouble = Trouble(out bool bad);
        if (_state == ScanState.Auto)
        {
            _hud.SetRows(_labels.Take(1).Select(l => new HudRow(l, null, false)).ToList());
            _hud.SetStatus(trouble.Length > 0 ? trouble : Texts.Get("only_move"), bad);
            return;
        }
        List<Move>? moves = _shown == _serial ? _moves : null;
        if (moves == null)
        {
            _hud.SetStatus(trouble.Length > 0 ? trouble : Texts.Get(_searching ? "searching" : "thinking"), bad);
            if (_searching || trouble.Length > 0) _hud.SetRows(Array.Empty<HudRow>());
            return;
        }
        _marks.Clear();
        _marked = false;
        if (_cfg.ThinkFirst && _revealed != _serial)
        {
            _hud.SetRows(Array.Empty<HudRow>());
            _hud.SetStatus(Texts.Get("think_hidden", _cfg.RevealKey));
            return;
        }
        _hud.SetRows(moves.Take(_cfg.RowCount).Select((m, i) => new HudRow(m.Label + (m.Rows.Count > 1 ? " ×" + m.Rows.Count : ""), m.Prob, i == 0)).ToList());
        _hud.SetStatus(trouble.Length > 0 ? trouble : _frames.VersionWarning.Length > 0 ? Texts.Get("version", _frames.Vocab.GameVersion, _gameVersion) : _searchStatus, bad);
        _marked = true;
        Mark();
    }

    /// <summary>Another screen (the map, the deck, a menu) lies over the cards and buttons of this decision.</summary>
    private bool Covered() => (_kind != DecisionKind.Map && NMapScreen.Instance is { IsOpen: true }) || NCapstoneContainer.Instance is { InUse: true }
        || (_kind != DecisionKind.Confirm && NModalContainer.Instance?.OpenModal != null);

    private void Mark()
    {
        _covered = Covered();
        if (_covered) _marks.Clear();
        else if (_moves != null) _marks.Set(_kind, _actions, _selectKind, _picked, _selection, _moves.Take(_cfg.BadgeCount).Select(m => (m.First, m.Prob)).ToList());
    }

    // ---- the player's move ---------------------------------------------------------------------------------------------

    /// <summary>The asked decision is over: finds the player's move in its list and compares it with the AI's opinion.</summary>
    private void Resolve(ScanResult now)
    {
        Asked? a = _asked;
        _asked = null;
        if (a == null) { InputLog.Events.Clear(); return; }   // (after a decision with one legal move: the move before it stays known)
        bool sameScreen = a.Selection == null && now.State is (ScanState.Ask or ScanState.Auto) && now.Decision.Kind == a.Kind
            && (a.Kind == DecisionKind.Combat || now.Decision.Actions.Count == a.Actions.Count);
        if (InputLog.Events.Count == 0 && (a.Kind == DecisionKind.Map || sameScreen))
        {
            // The map was closed again, or an effect that was still running has changed the screen.
            Log.Info($"step {a.Step} {a.Kind}: no move");
            (_prevAction, _prevStep) = (NoMove, a.Step);
            return;
        }
        int move = a.Selection != null ? SelectionStep(a, now) : InputLog.Match(a.Actions, InputLog.Events);
        string inputs = string.Join("; ", InputLog.Events);
        InputLog.Events.Clear();
        (_prevAction, _prevStep) = (move, move >= 0 ? a.Step : -1);
        if (move >= 0) _search.Record(move);
        Log.Info(move >= 0 ? $"step {a.Step}: the player's move is {a.Labels[move]}" : $"step {a.Step} {a.Kind}: the player's move was not recognized ({inputs})");
        if (move >= 0) Judge(a, move);
        if (_cfg.LogDecisions) Record(a, move);
    }

    private void Judge(Asked a, int move)
    {
        string mine = Texts.Get("your_move", a.Labels[move]);
        if (a.Moves is null) { _hud.SetMove("", "", true); return; }
        List<Move> moves = ForDisplay(a.Moves, a.Actions);
        if (moves.Count == 0) { _hud.SetMove("", "", true); return; }
        int k = moves.FindIndex(m => m.Rows.Contains(move));
        if (k < 0) { _hud.SetMove(mine, Texts.Get("not_ranked"), false); return; }
        if (k > 0 && a.Kind == DecisionKind.Reward && a.Actions[move].Verb == Verb.ChooseOption && a.Actions[moves[0].First].Verb == Verb.ChooseOption)
        {
            _hud.SetMove(mine, "", true);   // both take a reward: only the order differs
            return;
        }
        if (moves.Count > 1)
        {
            _compared++;
            if (k == 0) _same++;
            else _differences.Add(new Difference(a.Where, moves[k].Label, moves[0].Label, moves[0].Prob, moves[k].Prob));
        }
        _hud.SetMove(mine, k == 0 ? Texts.Get("same") : Texts.Get("rank", k + 1, Percent(moves[k].Prob), moves[0].Label, Percent(moves[0].Prob)), k == 0);
        if (_compared > 0) _hud.SetAgreement(Texts.Get("agreement", 100 * _same / _compared, _same, _compared));
    }

    private static string Percent(double p) => Hud.Percent(p);

    /// <summary>In a card prompt: the card that was picked since, or how the prompt ended.</summary>
    private static int SelectionStep(Asked a, ScanResult now)
    {
        CardSelectBuilder sel = a.Selection!;
        if (now.Selection != null && ReferenceEquals(now.Selection.Prompt, sel.Prompt))
        {
            int[] picked = now.Selection.Context.OptionPicked;
            List<int> changed = Enumerable.Range(0, picked.Length).Where(i => picked[i] != a.Picked[i]).ToList();
            return changed.Count == 1 && picked[changed[0]] == a.Picked[changed[0]] + 1 ? Find(a, Verb.SelectCard, changed[0]) : -1;
        }
        if (sel.Prompt.Task is not { IsCompletedSuccessfully: true } task) return -1;
        List<CardModel> final = task.GetType().GetProperty("Result")!.GetValue(task) switch
        {
            CardModel one => new List<CardModel> { one },
            IEnumerable<CardModel> many => many.ToList(),
            _ => new List<CardModel>(),
        };
        int before = a.Picked.Sum();
        if (final.Count == 0)
        {
            int skip = Find(a, Verb.Skip);
            return skip >= 0 ? skip : Find(a, Verb.Cancel);
        }
        if (final.Count == before) return Find(a, Verb.ConfirmSelection);
        if (final.Count != before + 1) return -1;
        foreach (CardModel c in final)
        {
            int o = sel.OrdinalOf(c);
            if (o >= 0 && a.Picked[o] < final.Count(x => sel.OrdinalOf(x) == o)) return Find(a, Verb.SelectCard, o);
        }
        return -1;
    }

    private static int Find(Asked a, Verb verb, int source = -1) => a.Actions.FindIndex(x => x.Verb == verb && (source < 0 || x.Source.Index == source));

    private static readonly JsonSerializerOptions Plain = new() { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

    private void Record(Asked a, int move)
    {
        JsonArray top = new();
        foreach (Move m in a.Moves?.Take(5) ?? Array.Empty<Move>()) top.Add(new JsonObject { ["move"] = m.Label, ["prob"] = Math.Round(m.Prob, 4) });
        JsonObject line = new()
        {
            ["time"] = DateTime.Now.ToString("s"), ["run"] = _session + "-" + _episode, ["step"] = a.Step, ["where"] = a.Where,
            ["you"] = move >= 0 ? a.Labels[move] : null, ["ai"] = top,
            ["same"] = move >= 0 && a.Moves is { Count: > 0 } ? a.Moves[0].Rows.Contains(move) : null, ["win"] = a.Reply?["pwin"]?.DeepClone(),
        };
        if (a.Reply?["search"] is JsonObject search) line["search"] = search.DeepClone();
        try { File.AppendAllText(Path.Combine(Log.Dir, $"decisions-{DateTime.Now:yyyyMMdd}.jsonl"), line.ToJsonString(Plain) + "\n"); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { Log.Warn("the decision log was not written: " + e.Message); }
    }

    // ---- runs ----------------------------------------------------------------------------------------------------------

    private void NewRun()
    {
        _episode = _scanner.Episode;
        _search.Reset();
        _hash = 0;
        _step = _auto = _same = _compared = 0;
        _again = _runOver = false;
        _asked = null;
        _prevAction = _prevStep = -1;
        _differences.Clear();
        InputLog.Events.Clear();
        _hud.SetMove("", "", true);
        _hud.SetAgreement("");
        _hud.SetContext("");
        _hud.SetRows(Array.Empty<HudRow>());
        _hud.SetNumbers(null, null, null);
    }

    private void EndRun(ScanResult r)
    {
        if (_asked != null) Resolve(r);
        _hash = 0;
        _runOver = r.Note == "game over";   // (else the player went back to the menu)
        _marks.Clear();
        _marked = false;
        ShowSummary();
        if (_runOver) Log.Info($"run over: {_same} of {_compared} moves as the AI's first choice");
    }

    /// <summary>After a run: the decisions where the player and the AI were furthest apart.</summary>
    private void ShowSummary()
    {
        _hud.SetNumbers(null, null, null);
        _hud.SetMove("", "", true);
        _hud.SetAgreement(_runOver && _compared > 0 ? Texts.Get("run_over", 100 * _same / _compared, _compared) : "");
        List<HudRow> rows = _runOver
            ? _differences.OrderByDescending(d => d.BestProb - d.MineProb).Take(5)
                .Select(d => new HudRow($"{d.Where}\n{Texts.Get("your_move", d.Mine)}  {Percent(d.MineProb)}%\nAI: {d.Best}  {Percent(d.BestProb)}%", null, false)).ToList()
            : new();
        _hud.SetContext(rows.Count > 0 ? Texts.Get("biggest") : "");
        _hud.SetRows(rows);
    }
}
