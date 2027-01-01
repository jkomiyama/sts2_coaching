using System;
using System.Collections.Generic;
using System.Linq;

namespace SpireHost.Search;

/// <summary>AlphaDefect, Appendix A.2. A chance outcome is a child of an action, keyed by the
/// resulting public observation. Values use the same origin (reward since the root) everywhere.</summary>
internal sealed class Edge(string key, int row, double prior)
{
    public readonly string Key = key;
    public readonly int Row = row;
    public readonly double Prior = prior;
    public readonly Dictionary<string, SearchTree> Children = new();
    public int Visits;
    private double _total;
    public double Mean => _total / Visits;
    public double Score => Math.Log(Math.Max(Prior, 1e-6)) + Mean / .06;

    public void Update(double value)
    {
        if (!double.IsFinite(value)) throw new InvalidOperationException("non-finite leaf");
        _total += value;
        Visits++;
    }
}

internal sealed class SearchTree
{
    public readonly Edge[] Moves;
    public readonly double Value;

    public SearchTree(string[] keys, double[] policy, double value)
    {
        Value = value;
        Moves = Enumerable.Range(0, keys.Length).Where(i => policy[i] > 0).GroupBy(i => keys[i])
            .Select(g => new Edge(g.Key, g.MaxBy(i => policy[i]), g.Sum(i => policy[i])))
            .OrderByDescending(a => a.Prior).ToArray();
        if (Moves.Length == 0) throw new InvalidOperationException("no legal move");
    }

    // Gumbel MuZero's deterministic interior policy: complete unvisited Q with the mixed value,
    // normalize within the node, then follow the improved policy's largest visit deficit.
    public Edge Select()
    {
        var tried = Moves.Where(a => a.Visits > 0).ToArray();
        if (tried.Length == 0) return Moves[0];
        int n = tried.Sum(a => a.Visits);
        double mixed = (Value + n * tried.Sum(a => a.Mean * a.Prior) / tried.Sum(a => a.Prior)) / (1 + n);
        double Q(Edge a) => a.Visits == 0 ? mixed : a.Mean;
        double lo = Moves.Min(Q), range = Math.Max(1e-8, Moves.Max(Q) - lo);
        double scale = .1 * (50 + tried.Max(a => a.Visits));
        double Weight(Edge a) => Math.Max(1e-6, a.Prior) * Math.Exp(scale * (Q(a) - lo) / range);
        double sum = Moves.Sum(Weight);
        return Moves.MaxBy(a => Weight(a) / sum - a.Visits / (1.0 + n))!;
    }

    public object Search(Action<Edge, ulong> simulate)
    {
        Edge greedy = Moves[0];
        if (Moves.Length == 1 || greedy.Prior >= .9) return new { status = "skip", visits = 0 };
        Edge[] candidates = Moves.Take(4).ToArray();
        ulong world = (ulong)Random.Shared.NextInt64();
        void Round(Edge[] moves, int worlds)
        {
            for (int i = 0; i < worlds; i++, world++)
                foreach (Edge move in moves) simulate(move, world);
        }
        // Keep the greedy move as a control. As in the reference code, equal-sized rounds
        // use 31 simulations for three candidates, 32 for two or four.
        if (candidates.Length > 2)
        {
            Round(candidates, 16 / candidates.Length);
            Round(new[] { greedy, candidates.Skip(1).MaxBy(a => a.Mean)! }, 8);
        }
        else Round(candidates, 16);
        var best = candidates.Where(a => a.Visits >= 4).MaxBy(a => a.Score)!;
        return new { status = "ok", visits = candidates.Sum(a => a.Visits), best = best.Row, greedy = greedy.Row,
            candidates = candidates.Select(a => new { row = a.Row, visits = a.Visits, q = a.Mean, prior = a.Prior }) };
    }
}