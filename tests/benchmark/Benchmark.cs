using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Rooms;
using SpireHost.Boot;
using SpireHost.Driver;
using SpireHost.Driver.Combat;
using SpireHost.Obs;
using SpireHost.Obs.Encoding;
using SpireHost.Search;

// Runs in a test-only build of SpireHost. Each real episode and its hypothetical
// continuations run in different processes, exactly as in the coach.
internal sealed class Benchmark : IPolicy, IEpisodeObserver
{
    private sealed record Job(string character, string seed, bool dread, string scope);

    private readonly BinaryReader _in = new(Console.OpenStandardInput());
    private readonly BinaryWriter _out = new(Console.OpenStandardOutput());
    private readonly ObsEncoder _enc = ObsRuntime.NewEncoder(ObsModule.Current);
    private readonly List<int> _actions = new();
    private string? _save;
    private bool _sent;
    private string _scope = "";
    private int _step;
    private long _lastAuto;

    public static int Run(HostSession session)
    {
        var b = new Benchmark();
        b._enc.Options = EncoderOptions.FromResetFlags(134216475, 0, -1);
        try
        {
            while (true)
            {
                int n = b._in.ReadInt32();
                if (n < 1 || n > 4096) throw new InvalidDataException();
                var job = JsonSerializer.Deserialize<Job>(b._in.ReadBytes(n))!;
                b._scope = job.scope;
                b._save = null;
                b._actions.Clear();
                b._step = 0;
                b._lastAuto = 0;
                var spec = new EpisodeSpec { Seed = job.seed, Characters = new[] { job.character },
                    Dread = job.dread, Ascension = 10 };
                var options = new EpisodeOptions { AutoSingle = true, AutoGold = true,
                    DeferAutoGoldOnGoldRelic = b._enc.Options.UseBowlerHatOrderFix,
                    OfferUndoEndTurn = false, MaxPolicyDecisions = 6000, MaxCombatTurns = 6001,
                    DecisionCap = 400000, AllowAbandon = false };
                var r = session.RunEpisode(spec, b, options, b);
                b.Send(new { outcome = r.Outcome.ToString(), error = r.Abort?.Signature,
                    reason = r.TruncatedBy, seed = r.Seed, character = r.Character, dread = r.Dread,
                    ascension = r.Ascension, floor = r.TotalFloor, decisions = b._step,
                    elites = r.Counters.ElitesWon, bosses = r.Counters.BossesWon, killer = r.Killer }, default);
            }
        }
        catch (EndOfStreamException) { return 0; }
    }

    private void Send(object header, ReadOnlySpan<byte> frame)
    {
        byte[] bytes = JsonSerializer.SerializeToUtf8Bytes(header);
        _out.Write(4 + bytes.Length + frame.Length);
        _out.Write(bytes.Length);
        _out.Write(bytes);
        _out.Write(frame);
        _out.Flush();
    }

    // Same identity as CoachLoop.Face. Distinct targets must never be merged.
    private static int[] Groups(Decision d)
    {
        var rows = new int[d.Actions.Count];
        var seen = new Dictionary<(Verb, string, object?), int>();
        for (int i = 0; i < rows.Length; ++i)
        {
            var a = d.Actions[i];
            rows[i] = i;
            if (a.Verb is Verb.PlayCard or Verb.SelectCard && a.Source.Object is CardModel c)
            {
                var key = (a.Verb, CardClassKey.Of(c), a.Target.Object);
                if (seen.TryGetValue(key, out int first)) rows[i] = first;
                else seen[key] = i;
            }
        }
        return rows;
    }

    public int Decide(Decision d)
    {
        var ctx = d.Episode;
        long auto = ctx.Counters.AutoSingleTotal + ctx.Counters.AutoGold;
        _enc.EncodeDecision(d, 1, _step++, (int)(auto - _lastAuto));
        _lastAuto = auto;
        var frame = _enc.Payload;
        bool combat = d.Kind is DecisionKind.Combat or DecisionKind.CardSelect &&
                      ctx.CombatManager.IsInProgress && ctx.Run.CurrentRoom is CombatRoom;
        string room = combat ? ctx.Run.CurrentRoom!.RoomType.ToString() : "";
        bool search = combat && (_scope == "all" || _scope == "elite" && room == "Elite" ||
                                   _scope != "off" && room == "Boss");
        if (_scope != "off")
        {
            var store = SaveBootstrap.Store!;
            var text = store.ReadFile("saves/current_run.save") ?? store.ReadFile("profile1/saves/current_run.save");
            if (search && string.IsNullOrEmpty(text)) throw new InvalidDataException("no room save");
            if (text != _save)
            {
                _save = text;
                _actions.Clear();
                _sent = false;
            }
        }
        Send(new { room, groups = Groups(d), search, save = search && !_sent ? _save : null,
            prefix = search && !_sent ? _actions : null,
            hash = search ? ShadowServe.ContentHash(frame).ToString() : null }, frame);
        if (search) _sent = true;
        int move = _in.ReadInt32();
        if ((uint)move >= d.Actions.Count) throw new InvalidDataException("bad row");
        return move;
    }

    public void OnEpisodeStart(RunContext ctx) =>
        ctx.RunManager.GetType().GetProperty("ShouldSave")!.SetValue(ctx.RunManager, true);
    public void OnDecision(RunContext ctx, Decision d, int chosen, bool auto)
    {
        if (!auto && _save != null) _actions.Add(chosen);
    }
    public void OnTerminalState(RunContext ctx, EpisodeResult r) { }
    public void OnEpisodeEnd(EpisodeResult r) { }
}
