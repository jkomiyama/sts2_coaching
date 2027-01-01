using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.Json;
using MegaCrit.Sts2.Core.Rooms;
using SpireHost.Driver;
using SpireHost.Obs;
using SpireHost.Obs.Encoding;
using SpireHost.Obs.Schema;

namespace SpireHost.Search;

/// <summary>Runs only in the isolated, headless SpireHost process. Python supplies the same network
/// at the root and leaves. No game object, RNG or save store is shared with the live game.</summary>
public sealed class CoachSearch : IPolicy
{
    private sealed record Request(string? save, int[] replay, string hash, int[] groups, double[] prior);
    private sealed record Evaluation(double value, double[] prior);

    private readonly HostSession _host;
    private readonly ObsEncoder _encoder = ObsRuntime.NewEncoder(ObsModule.Current);
    private readonly BinaryReader _input = new(Console.OpenStandardInput());
    private readonly BinaryWriter _output = new(Console.OpenStandardOutput());
    private readonly Stopwatch _clock = new();
    private readonly List<Edge> _path = new();
    private Request _request = null!;
    private ulong _seed, _expected;
    private int _replayed;
    private bool _started;
    private double? _leaf;
    private string? _failure;
    private double _hp;
    private int _elites, _bosses, _floor;

    private CoachSearch(HostSession host)
    {
        _host = host;
        // Public calc6r4 only, no privileged critic inputs. Never accept flags from a client.
        _encoder.Options = EncoderOptions.FromResetFlags(134216475, 0, -1);
    }

    private TMessage Read<TMessage>()
    {
        int length = _input.ReadInt32();
        if (length is <= 0 or > 8 * 1024 * 1024) throw new InvalidDataException("invalid search request");
        return JsonSerializer.Deserialize<TMessage>(_input.ReadBytes(length))!;
    }

    private void Send(ReadOnlySpan<byte> bytes)
    {
        _output.Write(bytes.Length);
        _output.Write(bytes);
        _output.Flush();
    }

    public static int Run(HostSession host)
    {
        CoachSearch worker = new(host);
        try
        {
            while (true)
            {
                worker._request = worker.Read<Request>();
                worker._clock.Restart();
                try
                {
                    var req = worker._request;
                    worker._expected = ulong.Parse(req.hash);
                    var root = new SearchTree(req.groups.Select(i => i.ToString()).ToArray(), req.prior, 0);
                    worker.Send(JsonSerializer.SerializeToUtf8Bytes(root.Search(worker.Simulate)));
                }
                catch (Exception e) when (e is not IOException)
                {
                    worker.Send(JsonSerializer.SerializeToUtf8Bytes(new { status = "fallback", reason = e.Message }));
                }
            }
        }
        catch (EndOfStreamException) { return 0; }
    }

    private void Simulate(Edge first, ulong seed)
    {
        if (string.IsNullOrEmpty(_request.save)) throw new InvalidOperationException("missing room save");
        if (_clock.Elapsed.TotalSeconds > 30) throw new TimeoutException("search timeout");
        _started = false;
        _replayed = 0;
        _seed = seed;
        _leaf = null;
        _failure = null;
        _path.Clear();
        _path.Add(first);
        var spec = new EpisodeSpec { Characters = Array.Empty<string>(), SavedRunJson = _request.save };
        var options = new EpisodeOptions { AutoSingle = true, AutoGold = true, OfferUndoEndTurn = false,
            MaxPolicyDecisions = _request.replay.Length + 40, MaxCombatTurns = 200, DecisionCap = 50000 };
        EpisodeResult result = _host.RunEpisode(spec, this, options);
        if (_failure != null) throw new InvalidOperationException(_failure);
        if (!_started || result.Outcome == EpisodeOutcome.Aborted)
            throw new InvalidOperationException(result.Abort?.Detail ?? "room replay failed");
        double value = result.Outcome switch
        {
            EpisodeOutcome.Win => 1 + Reward(result.Counters, result.TotalFloor, 0),
            EpisodeOutcome.Loss => -.1 + Reward(result.Counters, result.TotalFloor, 0),
            _ => _leaf ?? throw new InvalidOperationException("incomplete simulation"),
        };
        foreach (Edge move in _path) move.Update(value);
    }

    // Undiscounted path return, in this student's PPO reward units (including its HP potential).
    private double Reward(EpisodeCounters counters, int floor, double hp) =>
        .01 * (floor - _floor) + .02 * (counters.ElitesWon - _elites) + .1 * (counters.BossesWon - _bosses) + .1 * (hp - _hp);

    private int Stop(string reason)
    {
        _failure = reason;
        throw new PolicyStopException(reason);
    }

    // The live encoder reconciles changed card faces with the known positions
    // at every decision. Replay skips inference, but must still track these
    // changes before another copy of the same card is added or removed.
    internal static void ReconcileDrawKnowledge(Decision decision)
    {
        RunContext ctx = decision.Episode;
        var owner = ctx.LocalPlayer;
        if (owner.PlayerCombatState is { } pcs && ctx.DrawKnowledge.TryGet(owner) is { HasAnyConstraint: true } known)
            known.VerifyAgainstLive(pcs.DrawPile.Cards);
    }

    public int Decide(Decision d)
    {
        if (_replayed < _request.replay.Length)
        {
            ReconcileDrawKnowledge(d);
            int row = _request.replay[_replayed++];
            return (uint)row < d.Actions.Count ? row : Stop("room replay diverged");
        }
        RunContext ctx = d.Episode;
        var player = ctx.LocalPlayer.Creature;
        double hp = player.CurrentHp / (double)Math.Max(1, player.MaxHp);
        _encoder.EncodeDecision(d, 1, 1, 0);
        var frame = _encoder.Payload;
        if (!_started)
        {
            if (ctx.Run.CurrentRoom is not CombatRoom || !ctx.CombatManager.IsInProgress ||
                d.Kind is not (DecisionKind.Combat or DecisionKind.CardSelect) ||
                d.Actions.Count != _request.prior.Length || ShadowServe.ContentHash(frame) != _expected)
                return Stop("room replay mismatch");
            (_hp, _floor, _elites, _bosses) = (hp, ctx.Run.TotalFloor, ctx.Counters.ElitesWon, ctx.Counters.BossesWon);
            byte[] before = frame.ToArray();
            Resampler.Rerandomise(ctx, _encoder, _seed, PileOrder.Canonical, resampleMacroState: true);
            _encoder.EncodeDecision(d, 1, 1, 0);
            if (!SearchExtension.SameFrame(before, _encoder.Payload)) return Stop("resampling changed public state");
            _started = true;
            return _path[0].Row;
        }

        Edge parent = _path[^1];
        bool combat = ctx.CombatManager.IsInProgress && ctx.Run.CurrentRoom is CombatRoom &&
            d.Kind is DecisionKind.Combat or DecisionKind.CardSelect;
        string[] keys = combat ? ActionKeys(frame) : Array.Empty<string>();
        string state = combat ? PublicState(frame, keys) : "";
        if (combat && parent.Children.TryGetValue(state, out var child))
        {
            Edge next = child.Select();
            _path.Add(next);
            return Array.IndexOf(keys, next.Key);
        }
        // Evaluate exactly once at a new node. Stop at the first decision after a fight as well.
        Send(frame);
        Evaluation eval = Read<Evaluation>();
        double value = eval.value + Reward(ctx.Counters, ctx.Run.TotalFloor, hp);
        if (combat) parent.Children[state] = new SearchTree(keys, eval.prior, value);
        _leaf = value;
        throw new PolicyStopException("leaf");
    }

    private static ReadOnlySpan<int> Table(ReadOnlySpan<int> words, int table)
    {
        int dir = SchemaV1.DirOffsetWords + table * SchemaV1.DirStride;
        return words.Slice(words[dir + 3] / 4, words[dir + 1] * SchemaV1.NCols[table]);
    }

    private static string Card(ReadOnlySpan<int> row) =>
        string.Join(',', row[CardC.CardId..CardC.VarOff].ToArray());

    // Match by card face / potion identity and public target, independent of hand or action ordinal.
    private static string[] ActionKeys(ReadOnlySpan<byte> frame)
    {
        var words = MemoryMarshal.Cast<byte, int>(frame);
        var actions = Table(words, T.Actions);
        string[] keys = new string[words[Hd.NActions]];
        for (int i = 0; i < keys.Length; i++)
        {
            var a = actions[(i * SchemaV1.NCols[T.Actions])..];
            int t = a[ActionC.SrcTable], r = a[ActionC.SrcRow];
            string source = t switch
            {
                T.Cards => Card(Table(words, t)[(r * SchemaV1.NCols[t])..]),
                T.Potions => Table(words, t)[r * SchemaV1.NCols[t] + PotionC.PotionId].ToString(),
                _ => r.ToString(),
            };
            keys[i] = $"{a[ActionC.Verb]}:{source}:{a[ActionC.TgtRow]}:{a[ActionC.Aux]}";
        }
        return keys;
    }

    private static string PublicState(ReadOnlySpan<byte> frame, string[] keys)
    {
        var words = MemoryMarshal.Cast<byte, int>(frame);
        var hand = new List<string>();
        var cards = Table(words, T.Cards);
        for (int i = 0; i < cards.Length; i += SchemaV1.NCols[T.Cards])
            if (cards[i + CardC.Zone] == Zone.Hand) hand.Add(Card(cards[i..]));
        hand.Sort(StringComparer.Ordinal);
        var seat = Table(words, T.Seats);
        var global = words[SchemaV1.GlobalOffsetWords..];
        return $"{global[Gl.Kind]}/{global[Gl.KindSub]}/{seat[SeatC.Hp]}/{seat[SeatC.Block]}/{seat[SeatC.Energy]}/{seat[SeatC.Stars]}/"
            + string.Join('|', hand) + "/" + string.Join(',', Table(words, T.Creatures).ToArray()) + "/"
            + string.Join(',', Table(words, T.Intents).ToArray()) + "/" + string.Join('|', keys.Order(StringComparer.Ordinal));
    }
}
