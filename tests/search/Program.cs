using System.Text.Json;
using SpireHost.Search;

static void Check(bool condition, string message)
{
    if (!condition) throw new Exception(message);
}

static void Skip(SearchTree tree)
{
    var result = tree.Search((_, _) => throw new Exception("unexpected simulation"));
    Check(JsonSerializer.SerializeToElement(result).GetProperty("status").GetString() == "skip", "skip");
}

Skip(new SearchTree(["strike", "strike"], [.6, .4], 0));
Skip(new SearchTree(["strike", "defend"], [.9, .1], 0));
Skip(new SearchTree(["strike", "strike", "end"], [.6, .31, .09], 0));

foreach (int n in new[] { 2, 3, 4, 5 })
{
    var keys = Enumerable.Range(0, n).Select(i => i.ToString()).ToArray();
    var tree = new SearchTree(keys, Enumerable.Repeat(1.0 / n, n).ToArray(), 0);
    Dictionary<ulong, List<int>> worlds = new();
    var result = tree.Search((edge, world) =>
    {
        if (!worlds.ContainsKey(world)) worlds.Add(world, new());
        worlds[world].Add(edge.Row);
        edge.Update(edge.Row == 1 ? .8 : .3);
    });
    var json = JsonSerializer.SerializeToElement(result);
    Check(json.GetProperty("visits").GetInt32() == (n == 3 ? 31 : 32), "budget");
    Check(json.GetProperty("best").GetInt32() == 1, "improved move");
    Check(worlds.Values.All(moves => moves.SequenceEqual(Enumerable.Range(0, Math.Min(n, 4))) ||
        moves.SequenceEqual(new[] { 0, 1 })), "shared worlds and sequential halving");
    Check(tree.Moves.Skip(4).All(a => a.Visits == 0), "top four");
}

foreach (double delta in new[] { .05, .10 })
{
    var tree = new SearchTree(["a", "b"], [.8, .2], 0);
    var result = tree.Search((edge, _) => edge.Update(edge.Row == 0 ? .4 : .4 + delta));
    int best = JsonSerializer.SerializeToElement(result).GetProperty("best").GetInt32();
    Check(best == (delta > .06 * Math.Log(4) ? 1 : 0), "beta threshold");
}

var child = new SearchTree(["strike", "block", "block"], [.4, .25, .35], .3);
Check(child.Select().Row == 2, "merged prior");
child.Select().Update(.1);
Check(child.Select().Row == 0, "completed Q");
Console.WriteLine("PASS");
