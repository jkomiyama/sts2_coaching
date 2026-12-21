using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Godot;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Entities.Merchant;
using MegaCrit.Sts2.Core.Entities.Players;
using MegaCrit.Sts2.Core.Events;
using MegaCrit.Sts2.Core.Events.Custom.CrystalSphereEvent;
using MegaCrit.Sts2.Core.GameActions;
using MegaCrit.Sts2.Core.Helpers;
using MegaCrit.Sts2.Core.Map;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Models.Potions;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Nodes.Cards;
using MegaCrit.Sts2.Core.Nodes.Cards.Holders;
using MegaCrit.Sts2.Core.Nodes.CommonUi;
using MegaCrit.Sts2.Core.Nodes.Combat;
using MegaCrit.Sts2.Core.Nodes.Events;
using MegaCrit.Sts2.Core.Nodes.Events.Custom;
using MegaCrit.Sts2.Core.Nodes.Events.Custom.CrystalSphere;
using MegaCrit.Sts2.Core.Nodes.Ftue;
using MegaCrit.Sts2.Core.Nodes.GodotExtensions;
using MegaCrit.Sts2.Core.Nodes.HoverTips;
using MegaCrit.Sts2.Core.Nodes.Rewards;
using MegaCrit.Sts2.Core.Nodes.Rooms;
using MegaCrit.Sts2.Core.Nodes.Screens;
using MegaCrit.Sts2.Core.Nodes.Screens.CardSelection;
using MegaCrit.Sts2.Core.Nodes.Screens.Map;
using MegaCrit.Sts2.Core.Nodes.Screens.Overlays;
using MegaCrit.Sts2.Core.Nodes.Screens.Shops;
using MegaCrit.Sts2.Core.Nodes.RestSite;
using MegaCrit.Sts2.Core.Rewards;
using MegaCrit.Sts2.Core.Runs;
using SpireAdvisor.Decisions;
using SpireHost.Driver;

namespace SpireAdvisor.Game;

/// <summary>Lookups of the game's UI nodes (the read-only part of SpireAdvisor's Assist.cs; what clicks is left out).</summary>
public static class Assist
{
    public static List<T> FindAll<T>(Node start) where T : Node
    {
        List<T> found = new List<T>();
        Rec(start, found);
        return found;
    }

    private static void Rec<T>(Node n, List<T> found) where T : Node
    {
        if (!GodotObject.IsInstanceValid(n))
        {
            return;
        }
        if (n is T t)
        {
            found.Add(t);
        }
        foreach (Node c in n.GetChildren())
        {
            Rec(c, found);
        }
    }

    internal static bool Clickable(Control? c) => c != null && GodotObject.IsInstanceValid(c) && c.IsVisibleInTree() && !c.IsQueuedForDeletion() && (c is not NClickableControl cc || cc.IsEnabled);

    /// <summary>
    /// Typed helper locating the confirm button on concrete card selection screens (preferring preview confirm when open).
    /// Shared by Assist (ConfirmSelection / Skip) and Highlighter so both agree on the exact target node.
    /// </summary>
    internal static NConfirmButton? FindDeckConfirmButton(Node screen, bool preferPreview)
    {
        if (!GodotObject.IsInstanceValid(screen))
        {
            return null;
        }
        NConfirmButton? preview = null;
        NConfirmButton? main = null;
        switch (screen)
        {
            case NDeckCardSelectScreen dc:
                if (dc._previewContainer != null && GodotObject.IsInstanceValid(dc._previewContainer) && dc._previewContainer.Visible)
                {
                    preview = dc._previewConfirmButton;
                }
                main = dc._confirmButton;
                break;
            case NDeckTransformSelectScreen dt:
                if (dt._previewContainer != null && GodotObject.IsInstanceValid(dt._previewContainer) && dt._previewContainer.Visible)
                {
                    preview = dt._previewConfirmButton;
                }
                main = dt._confirmButton;
                break;
            case NDeckUpgradeSelectScreen du:
                if (du._upgradeSinglePreviewContainer != null && GodotObject.IsInstanceValid(du._upgradeSinglePreviewContainer) && du._upgradeSinglePreviewContainer.Visible)
                {
                    preview = du._singlePreviewConfirmButton;
                }
                else if (du._upgradeMultiPreviewContainer != null && GodotObject.IsInstanceValid(du._upgradeMultiPreviewContainer) && du._upgradeMultiPreviewContainer.Visible)
                {
                    preview = du._multiPreviewConfirmButton;
                }
                break;
            case NDeckEnchantSelectScreen de:
                if (de._enchantSinglePreviewContainer != null && GodotObject.IsInstanceValid(de._enchantSinglePreviewContainer) && de._enchantSinglePreviewContainer.Visible)
                {
                    preview = de._singlePreviewConfirmButton;
                }
                else if (de._enchantMultiPreviewContainer != null && GodotObject.IsInstanceValid(de._enchantMultiPreviewContainer) && de._enchantMultiPreviewContainer.Visible)
                {
                    preview = de._multiPreviewConfirmButton;
                }
                main = de._confirmButton;
                break;
            case NSimpleCardSelectScreen sc:
                main = sc._confirmButton;
                break;
            case NCombatPileCardSelectScreen cp:
                main = cp._confirmButton;
                break;
            default:
                return FindAll<NConfirmButton>(screen).FirstOrDefault(Clickable);
        }
        if (preferPreview)
        {
            if (Clickable(preview))
            {
                return preview;
            }
            if (Clickable(main))
            {
                return main;
            }
        }
        else
        {
            if (Clickable(main))
            {
                return main;
            }
            if (Clickable(preview))
            {
                return preview;
            }
        }
        return null;
    }

    internal static void FindDeckCancelButtons(Node screen, out NBackButton? previewCancel, out NBackButton? closeBtn)
    {
        previewCancel = null;
        closeBtn = null;
        if (!GodotObject.IsInstanceValid(screen))
        {
            return;
        }
        switch (screen)
        {
            case NDeckCardSelectScreen dc:
                if (dc._previewContainer != null && GodotObject.IsInstanceValid(dc._previewContainer) && dc._previewContainer.Visible)
                {
                    previewCancel = dc._previewCancelButton;
                }
                closeBtn = dc._closeButton;
                break;
            case NDeckTransformSelectScreen dt:
                if (dt._previewContainer != null && GodotObject.IsInstanceValid(dt._previewContainer) && dt._previewContainer.Visible)
                {
                    previewCancel = dt._previewCancelButton;
                }
                closeBtn = dt._closeButton;
                break;
            case NDeckUpgradeSelectScreen du:
                if (du._upgradeSinglePreviewContainer != null && GodotObject.IsInstanceValid(du._upgradeSinglePreviewContainer) && du._upgradeSinglePreviewContainer.Visible)
                {
                    previewCancel = du._singlePreviewCancelButton;
                }
                else if (du._upgradeMultiPreviewContainer != null && GodotObject.IsInstanceValid(du._upgradeMultiPreviewContainer) && du._upgradeMultiPreviewContainer.Visible)
                {
                    previewCancel = du._multiPreviewCancelButton;
                }
                closeBtn = du._closeButton;
                break;
            case NDeckEnchantSelectScreen de:
                if (de._enchantSinglePreviewContainer != null && GodotObject.IsInstanceValid(de._enchantSinglePreviewContainer) && de._enchantSinglePreviewContainer.Visible)
                {
                    previewCancel = de._singlePreviewCancelButton;
                }
                else if (de._enchantMultiPreviewContainer != null && GodotObject.IsInstanceValid(de._enchantMultiPreviewContainer) && de._enchantMultiPreviewContainer.Visible)
                {
                    previewCancel = de._multiPreviewCancelButton;
                }
                closeBtn = de._closeButton;
                break;
        }
    }
}
