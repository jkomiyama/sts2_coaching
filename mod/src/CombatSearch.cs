using System;
using System.Collections.Generic;
using System.Text.Json;
using System.Text.Json.Nodes;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Rooms;
using MegaCrit.Sts2.Core.Saves;
using SpireAdvisor;
using SpireHost.Driver;

namespace Sts2Coach;

/// <summary>Reproduce the room in a separate process using the game's last autosave and the player's choices.
/// Keep the history even when disabled so switching the menu mid-fight works. Never write to the save store.</summary>
internal sealed class CombatSearch
{
    public static readonly List<string> Modes = new() { "off", "boss", "elite", "all" };
    private readonly List<int> _actions = new();
    private int _floor = -1;
    private string? _save;

    public void Reset(int floor = -1)
    {
        _floor = floor;
        _save = null;
        _actions.Clear();
    }

    public void Record(int row) => _actions.Add(row);

    public bool Prepare(JsonObject header, Decision d, string mode, ulong hash)
    {
        var run = d.Episode.Run;
        if (_floor != run.TotalFloor) Reset(run.TotalFloor);
        if (d.Kind is not (DecisionKind.Combat or DecisionKind.CardSelect) ||
            !CombatManager.Instance.IsInProgress || run.CurrentRoom is not CombatRoom room) return false;
        bool enabled = mode switch
        {
            "boss" => room.RoomType == RoomType.Boss,
            "elite" => room.RoomType is RoomType.Elite or RoomType.Boss,
            "all" => true,
            _ => false,
        };
        if (!enabled) return false;
        try
        {
            var saves = SaveManager.Instance._runSaveManager;
            _save ??= saves._saveStore.ReadFile(saves.CurrentRunSavePath);
        }
        catch (Exception e) { Log.Info("lookahead: cannot read room save: " + e.Message); }
        header["search"] = new JsonObject
        {
            ["save"] = _save, ["replay"] = JsonSerializer.SerializeToNode(_actions), ["hash"] = hash.ToString(),
        };
        return true;
    }
}
