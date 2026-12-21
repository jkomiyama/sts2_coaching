using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using MegaCrit.Sts2.Core.Entities.CardRewardAlternatives;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Entities.Merchant;
using MegaCrit.Sts2.Core.Entities.Players;
using MegaCrit.Sts2.Core.Events;
using MegaCrit.Sts2.Core.Events.Custom.CrystalSphereEvent;
using MegaCrit.Sts2.Core.Localization;
using MegaCrit.Sts2.Core.Map;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Rewards;
using SpireHost.Driver;

namespace Sts2Coach;

/// <summary>One readable line per move: the coach's words with the game's own names (after SpireAdvisor's Labels.cs).</summary>
public static class Labels
{
    private static string T(string key, params object[] args) => args.Length == 0 ? Texts.Get(key) : Texts.Get(key, args);

    public static string Kind(DecisionKind k) => k switch
    {
        DecisionKind.Map => T("kind_map"),
        DecisionKind.Combat => T("kind_combat"),
        DecisionKind.CardSelect => T("kind_card_select"),
        DecisionKind.Reward => T("kind_reward"),
        DecisionKind.CardReward => T("kind_card_reward"),
        DecisionKind.Event => T("kind_event"),
        DecisionKind.Shop => T("kind_shop"),
        DecisionKind.Rest => T("kind_rest"),
        DecisionKind.Treasure => T("kind_treasure"),
        DecisionKind.Confirm => T("kind_confirm"),
        DecisionKind.Bundle => T("kind_bundle"),
        DecisionKind.Crystal => T("kind_crystal"),
        _ => k.ToString(),
    };

    public static string Of(Decision d, int index)
    {
        LegalAction a = d.Actions[index];
        switch (a.Verb)
        {
            case Verb.EndTurn: return T("end_turn");
            case Verb.PlayCard: return Card(a.Source.Card) + Target(d, a);
            case Verb.UsePotion: return T("use", Potion(a)) + Target(d, a);
            case Verb.DiscardPotion: return T("throw_away", Potion(a));
            case Verb.Travel: return Node(a.Source.MapPoint.PointType) + " · " + Side(d, a.Source.MapPoint);
            case Verb.SelectCard: return Select(d, a);
            case Verb.ConfirmSelection: return T("confirm");
            case Verb.Cancel: return T("cancel");
            case Verb.Skip: return T("skip");
            case Verb.PickOfferCard: return T("take", Card(a.Source.Card));
            case Verb.Proceed:
                return d.Kind switch
                {
                    DecisionKind.Shop => T("leave_shop"),
                    DecisionKind.Rest => T("leave"),
                    // "Skip rewards" only while something is left to take
                    DecisionKind.Reward when d.Actions.Any(x => x.Verb == Verb.ChooseOption) => T("leave_rewards"),
                    _ => T("proceed"),
                };
            case Verb.OpenChest: return T("open_chest");
            case Verb.CrystalClick:
            {
                var cell = (CrystalSphereCell)a.Source.Object!;
                bool big = a.Aux == (int)CrystalSphereMinigame.CrystalSphereToolType.Big;
                return T("divine", cell.Y + 1, cell.X + 1) + " · " + T(big ? "big" : "small");
            }
            case Verb.ChooseOption: return Option(a);
            default: return a.Verb.ToString();
        }
    }

    private static string Select(Decision d, LegalAction a)
    {
        string card = Card(a.Source.Card);
        if (d.Context is not CardSelectContext sc) return T("pick", card);
        int i = a.Source.Index;
        if (sc.OptionCounts != null && i >= 0 && i < sc.OptionCounts.Count)
        {
            int left = sc.OptionCounts[i] - (sc.OptionPicked != null && i < sc.OptionPicked.Length ? sc.OptionPicked[i] : 0);
            if (left > 1) card += " ×" + left;
        }
        return T(sc.Kind switch
        {
            CardSelectKind.HandUpgrade or CardSelectKind.DeckUpgrade => "upgrade",
            CardSelectKind.DeckTransform => "transform_card",
            CardSelectKind.DeckEnchant => "enchant",
            CardSelectKind.DeckRemoval => "remove",
            CardSelectKind.HandDiscard => "discard",
            _ => "pick",
        }, card);
    }

    private static string Option(LegalAction a)
    {
        switch (a.Source.Kind)
        {
            case RefKind.Reward: return Reward(a.Source.Reward);
            case RefKind.CardRewardAlt:
            {
                CardRewardAlternative alt = a.Source.CardRewardAlt;
                return alt.OptionId == "Skip" ? T("skip") : alt.OptionId == "REROLL" ? T("reroll") : Text(alt.Title);
            }
            case RefKind.ShopEntry: return T("buy", Goods(a.Source.ShopEntry), a.Source.ShopEntry.Cost);
            case RefKind.RestOption:
                return a.Source.RestOption.OptionId switch { "HEAL" => T("heal"), "SMITH" => T("smith"), _ => Text(a.Source.RestOption.Title) };
            case RefKind.EventOption:
            {
                EventOption o = a.Source.EventOption;
                string title = Text(o.Title);
                return a.Source.Index + 1 + ". " + (title.Length > 0 ? title : o.TextKey);
            }
            case RefKind.TreasureRelic: return T("take", Text(a.Source.Relic.Title));
            case RefKind.Bundle:
                return a.Source.Index + 1 + ". " + string.Join(", ", ((IReadOnlyList<CardModel>)a.Source.Object!).Select(Card));
            case RefKind.ConfirmChoice: return T(a.Source.Index == 1 ? "yes" : "no");
            default: return a.Source.ToString() ?? "?";
        }
    }

    public static string Card(CardModel? c)
    {
        if (c == null) return "?";
        try { return string.IsNullOrEmpty(c.Title) ? c.Id.Entry : c.Title; }
        catch { return c.Id?.Entry ?? "?"; }   // (a modded card without a text)
    }

    private static string Potion(LegalAction a)
    {
        Player owner = a.Source.PotionOwner;
        PotionModel? p = a.Source.Index < owner.PotionSlots.Count ? owner.PotionSlots[a.Source.Index] : null;
        return p == null ? "?" : Text(p.Title);
    }

    private static string Target(Decision d, LegalAction a)
    {
        if (a.Target.IsNone) return "";
        Creature c = a.Target.Creature;
        if (c.IsPlayer) return " → " + T("self");
        int same = 0, mine = 0;   // two enemies of one name are numbered from the left
        if (d.Context is CombatContext cc)
        {
            for (int i = cc.AllyCount; i < cc.Creatures.Count; i++)
            {
                if (cc.Creatures[i].Name != c.Name) continue;
                same++;
                if (ReferenceEquals(cc.Creatures[i], c)) mine = same;
            }
        }
        return " → " + (same > 1 ? "#" + mine + " " : "") + c.Name;   // (the number first: a long name is cut at its end)
    }

    /// <summary>Where the node lies among this decision's paths, left to right as the map shows them.</summary>
    private static string Side(Decision d, MapPoint mp)
    {
        if (d.Context is not MapContext mc || mc.Travelable.Count <= 1) return T("only");
        int n = mc.Travelable.Count, k = mc.Travelable.Count(p => p.coord.col < mp.coord.col);
        if (n > 3) return T("nth", k + 1);
        return T(k == 0 ? "left" : k == n - 1 ? "right" : "middle");
    }

    private static string Node(MapPointType t) => t switch
    {
        MapPointType.Unknown => T("node_unknown"),
        MapPointType.Shop => T("node_shop"),
        MapPointType.Treasure => T("node_treasure"),
        MapPointType.RestSite => T("node_rest"),
        MapPointType.Monster => T("node_enemy"),
        MapPointType.Elite => T("node_elite"),
        MapPointType.Boss => T("node_boss"),
        MapPointType.Ancient => T("node_ancient"),
        _ => t.ToString(),
    };

    private static string Reward(Reward r) => r switch
    {
        GoldReward g => T("gold", g.Amount),
        PotionReward { Potion: not null } p => T("take", Text(p.Potion.Title)),
        RelicReward { Relic: not null } x => T("take", Text(x.Relic.Title)),
        CardReward => T("card_pack"),
        SpecialCardReward { _card: not null } s => T("take", Card(s._card)),
        CardRemovalReward => T("card_removal"),
        CardUpgradeReward => T("card_upgrade"),
        _ => r.GetType().Name,
    };

    private static string Goods(MerchantEntry e) => e switch
    {
        MerchantCardEntry { CreationResult: not null } c => Card(c.CreationResult.Card),
        MerchantRelicEntry { Model: not null } r => Text(r.Model.Title),
        MerchantPotionEntry { Model: not null } p => Text(p.Model.Title),
        MerchantCardRemovalEntry => T("removal_service"),
        _ => e.GetType().Name,
    };

    /// <summary>The game's text without its tags ([gold]...[/gold]).</summary>
    private static string Text(LocString? s)
    {
        if (s == null || s.IsEmpty) return "";
        string? t;
        try { t = s.GetFormattedText(); }
        catch { t = s.LocEntryKey; }   // (a text whose variables are not known yet)
        return Regex.Replace(t ?? "", @"\[/?[^\[\]]*\]", "").Trim();
    }
}
