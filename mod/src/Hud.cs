using System;
using System.Collections.Generic;
using System.Linq;
using Godot;

namespace Sts2Coach;

/// <summary>One line of the panel's list. Prob null: a line of text without a bar.</summary>
public readonly record struct HudRow(string Text, double? Prob, bool Best);

/// <summary>
/// The coach's panel: the AI's ranked moves, its winning chance, and how the player's last move compares. Plain engine nodes on a
/// CanvasLayer above the game (a mod assembly has no node classes of its own), built once per language; drag it anywhere, fold it with "–".
/// </summary>
public sealed class Hud : IDisposable
{
    /// <summary>A probability as a percentage with one decimal, rounded down, so that the shown values never add up to more than 100.</summary>
    public static string Percent(double p)
    {
        double v = Math.Floor(Math.Clamp(p, 0, 1) * 1000 + 1e-6) / 10;
        return v >= 100 ? "100" : v.ToString("0.0");
    }

    public static readonly Color Gold = new(0.86f, 0.70f, 0.38f);
    public static readonly Color Cream = new(0.95f, 0.91f, 0.82f);
    private static readonly Color Muted = new(0.68f, 0.66f, 0.62f);
    private static readonly Color Good = new(0.47f, 0.84f, 0.52f);
    private static readonly Color Mid = new(0.96f, 0.77f, 0.33f);
    private static readonly Color Bad = new(0.92f, 0.43f, 0.35f);
    private static readonly Color Bar = new(0.36f, 0.70f, 0.78f, 0.95f);

    public const int MaxRows = 10;
    private const float Width = 440, BarWidth = 84;

    private sealed class Row
    {
        public required PanelContainer Root;
        public required StyleBoxFlat Style;
        public required Label Rank, Text, Pct;
        public required Control BarBox;
        public required ColorRect Fill;
    }

    private readonly CanvasLayer _layer;
    private readonly PanelContainer _panel;
    private readonly VBoxContainer _full;
    private readonly HBoxContainer _mini;
    private readonly Label _win, _hp, _floors, _context, _status, _move, _verdict, _agreement, _keys, _model, _miniWin;
    private readonly Row[] _rows = new Row[MaxRows];
    private readonly float _scale;
    private Vector2? _drag;

    public Action<Vector2>? Moved;
    public Action<bool>? Folded;
    public Action<string>? LanguageChosen;
    public Action<string>? SearchChosen;

    public bool Visible { get => _layer.Visible; set => _layer.Visible = value; }

    public Hud(Node parent, Config cfg, bool visible)
    {
        _scale = cfg.HudScale;
        _layer = new CanvasLayer { Layer = 90, Name = "Sts2CoachHud", Visible = visible };
        parent.AddChild(_layer);
        _panel = new PanelContainer { MouseFilter = Control.MouseFilterEnum.Stop };
        StyleBoxFlat box = Box(new Color(0.055f, 0.067f, 0.086f, 0.88f), new Color(Gold, 0.85f), 10, 12, 10);
        box.ShadowColor = new Color(0, 0, 0, 0.45f);
        box.ShadowSize = (int)(10 * _scale);
        _panel.AddThemeStyleboxOverride("panel", box);
        _panel.GuiInput += OnInput;
        _layer.AddChild(_panel);
        VBoxContainer outer = new() { MouseFilter = Control.MouseFilterEnum.Ignore };
        _panel.AddChild(outer);

        _mini = Line(outer, 8);
        Text(_mini, Texts.Get("title"), 14, Gold, bold: true);
        _miniWin = Text(_mini, "", 14, Cream, bold: true);
        Press(_mini, "+", () => Fold(false));

        _full = new VBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        _full.AddThemeConstantOverride("separation", (int)(4 * _scale));
        outer.AddChild(_full);

        HBoxContainer head = Line(_full, 6);
        Text(head, Texts.Get("title"), 17, Gold, bold: true);
        head.AddChild(new Control { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill, MouseFilter = Control.MouseFilterEnum.Ignore });
        head.AddChild(LanguageMenu(cfg.Language));
        Press(head, "–", () => Fold(true));

        HBoxContainer search = Line(_full, 8);
        Text(search, Texts.Get("lookahead"), 13, Muted);
        OptionButton modes = Styled(new OptionButton { Name = "Lookahead", SizeFlagsHorizontal = Control.SizeFlags.ExpandFill }, 13);
        modes.GetPopup().AddThemeFontSizeOverride("font_size", Math.Max(10, (int)(14 * _scale)));
        foreach (string mode in CombatSearch.Modes) modes.AddItem(Texts.Get("search_" + mode));
        modes.Selected = CombatSearch.Modes.IndexOf(cfg.Lookahead);
        modes.ItemSelected += i => SearchChosen?.Invoke(CombatSearch.Modes[(int)i]);
        search.AddChild(modes);

        HFlowContainer numbers = new() { MouseFilter = Control.MouseFilterEnum.Ignore };
        numbers.AddThemeConstantOverride("h_separation", (int)(14 * _scale));
        _full.AddChild(numbers);
        _win = Text(numbers, "", 18, Cream, bold: true);
        _hp = Text(numbers, "", 14, Cream);
        _floors = Text(numbers, "", 14, Cream);

        _context = Text(_full, " ", 13, Muted);
        _context.ClipText = true;
        _context.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
        for (int i = 0; i < MaxRows; i++) _rows[i] = MakeRow(_full);
        _status = Wrapped(_full, 14, Mid);

        HSeparator sep = new() { MouseFilter = Control.MouseFilterEnum.Ignore };
        sep.AddThemeStyleboxOverride("separator", new StyleBoxLine { Color = new Color(Gold, 0.3f), Thickness = 1 });
        _full.AddChild(sep);
        _move = Wrapped(_full, 14, Cream);
        _verdict = Wrapped(_full, 14, Cream);
        _agreement = Wrapped(_full, 13, Muted);
        _keys = Wrapped(_full, 11, Muted);
        _keys.Text = Texts.Get("keys", cfg.BadgesKey, cfg.ThinkKey, cfg.HideKey);
        _keys.Visible = true;
        _model = Text(_full, "", 11, Muted);

        ShowFolded(cfg.HudFolded);
        Vector2 view = View();
        _panel.Position = new Vector2(cfg.HudX < 0 ? view.X - Width * _scale - 24 : cfg.HudX, cfg.HudY);
        Resize();
    }

    public void Dispose()
    {
        if (GodotObject.IsInstanceValid(_layer)) _layer.QueueFree();
    }

    // ---- what the loop shows -------------------------------------------------------------------------------------------

    public void SetNumbers(double? win, double? hp, double? floors)
    {
        string w = win.HasValue ? Texts.Get("win", (win.Value * 100).ToString("0.0")) : "";
        Color c = win >= 0.6 ? Good : win >= 0.3 ? Mid : win.HasValue ? Bad : Muted;
        Set(_win, w, c);
        Set(_miniWin, w, c);
        Set(_hp, hp.HasValue ? Texts.Get("hp_after", (hp.Value * 100).ToString("0")) : "");
        Set(_floors, floors.HasValue ? Texts.Get("floors_left", Math.Max(0, floors.Value).ToString("0")) : "");
    }

    /// <summary>One line, always there, so that the panel does not jump between decisions.</summary>
    public void SetContext(string text) => _context.Text = text.Length > 0 ? text : " ";

    public void SetStatus(string text, bool bad = false) => Set(_status, text, bad ? Bad : Mid);

    public void SetMove(string move, string verdict, bool same)
    {
        Set(_move, move);
        Set(_verdict, verdict, same ? Good : Mid);
    }

    public void SetAgreement(string text) => Set(_agreement, text);

    public void SetModel(string text) => Set(_model, text);

    public void SetRows(IReadOnlyList<HudRow> rows)
    {
        for (int i = 0; i < MaxRows; i++)
        {
            Row r = _rows[i];
            r.Root.Visible = i < rows.Count;
            if (i >= rows.Count) continue;
            HudRow h = rows[i];
            Color c = h.Best ? Gold : Cream;
            r.Rank.Text = h.Best ? "▶" : h.Prob.HasValue ? (i + 1).ToString() : "·";
            r.Rank.AddThemeColorOverride("font_color", c);
            r.Text.Text = h.Text;
            r.Text.AddThemeColorOverride("font_color", c);
            r.Style.BgColor = h.Best ? new Color(Gold, 0.13f) : new Color(0, 0, 0, 0);
            r.BarBox.Visible = r.Pct.Visible = h.Prob.HasValue;
            double p = h.Prob ?? 0;
            r.Fill.Size = new Vector2((float)Math.Max(p * BarWidth, p > 0 ? 2 : 0) * _scale, 10 * _scale);
            r.Fill.Color = h.Best ? Gold : Bar;
            r.Pct.Text = Percent(p) + "%";
            r.Pct.AddThemeColorOverride("font_color", c);
        }
        Resize();
    }

    /// <summary>For the test (tests/play_in_game.py): everything the panel says now.</summary>
    public string Dump() => string.Join(" / ", new[] { _win, _hp, _floors, _context, _status, _move, _verdict, _agreement, _model }.Where(l => l.Visible).Select(l => l.Text)
        .Concat(_rows.Where(r => r.Root.Visible).Select(r => r.Rank.Text + " " + r.Text.Text + (r.Pct.Visible ? " " + r.Pct.Text : ""))));

    // ---- the parts -----------------------------------------------------------------------------------------------------

    private void Set(Label l, string text, Color? color = null)
    {
        if (color.HasValue) l.AddThemeColorOverride("font_color", color.Value);
        if (l.Text == text && l.Visible == text.Length > 0) return;
        l.Text = text;
        l.Visible = text.Length > 0;
        Resize();
    }

    private Label Text(Control parent, string text, int size, Color color, bool bold = false)
    {
        Label l = new() { Text = text, MouseFilter = Control.MouseFilterEnum.Ignore, VerticalAlignment = VerticalAlignment.Center };
        if ((bold ? Fonts.Bold : Fonts.Regular) is { } font) l.AddThemeFontOverride("font", font);
        l.AddThemeFontSizeOverride("font_size", Math.Max(9, (int)(size * _scale)));
        l.AddThemeColorOverride("font_color", color);
        l.AddThemeColorOverride("font_outline_color", new Color(0, 0, 0, 0.85f));
        l.AddThemeConstantOverride("outline_size", Math.Max(1, (int)(3 * _scale)));
        parent.AddChild(l);
        return l;
    }

    private Label Wrapped(Control parent, int size, Color color)
    {
        Label l = Text(parent, "", size, color);
        l.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        l.CustomMinimumSize = new Vector2((Width - 26) * _scale, 0);   // (a wrapping label needs its width to know its height)
        l.Visible = false;
        return l;
    }

    private HBoxContainer Line(Control parent, int gap)
    {
        HBoxContainer h = new() { MouseFilter = Control.MouseFilterEnum.Ignore };
        h.AddThemeConstantOverride("separation", (int)(gap * _scale));
        parent.AddChild(h);
        return h;
    }

    private Row MakeRow(Control parent)
    {
        StyleBoxFlat style = Box(new Color(0, 0, 0, 0), null, 5, 6, 1);
        PanelContainer root = new() { MouseFilter = Control.MouseFilterEnum.Ignore, Visible = false };
        root.AddThemeStyleboxOverride("panel", style);
        parent.AddChild(root);
        HBoxContainer h = Line(root, 8);
        Label rank = Text(h, "", 14, Muted);
        rank.CustomMinimumSize = new Vector2(20 * _scale, 0);
        Label text = Text(h, "", 15, Cream);
        text.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        text.ClipText = true;
        text.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
        Vector2 size = new(BarWidth * _scale, 10 * _scale);
        Control bar = new() { CustomMinimumSize = size, MouseFilter = Control.MouseFilterEnum.Ignore, SizeFlagsVertical = Control.SizeFlags.ShrinkCenter };
        bar.AddChild(new ColorRect { Color = new Color(1, 1, 1, 0.08f), Size = size, MouseFilter = Control.MouseFilterEnum.Ignore });
        ColorRect fill = new() { Color = Bar, MouseFilter = Control.MouseFilterEnum.Ignore };
        bar.AddChild(fill);
        h.AddChild(bar);
        Label pct = Text(h, "", 15, Cream);
        pct.CustomMinimumSize = new Vector2(58 * _scale, 0);
        pct.HorizontalAlignment = HorizontalAlignment.Right;
        return new Row { Root = root, Style = style, Rank = rank, Text = text, BarBox = bar, Fill = fill, Pct = pct };
    }

    private StyleBoxFlat Box(Color fill, Color? border, int radius, int marginX, int marginY)
    {
        StyleBoxFlat b = new() { BgColor = fill };
        if (border.HasValue)
        {
            b.BorderColor = border.Value;
            b.SetBorderWidthAll(Math.Max(1, (int)(1.5f * _scale)));
        }
        b.SetCornerRadiusAll((int)(radius * _scale));
        b.ContentMarginLeft = b.ContentMarginRight = marginX * _scale;
        b.ContentMarginTop = b.ContentMarginBottom = marginY * _scale;
        return b;
    }

    private T Styled<T>(T b, int size) where T : Button
    {
        b.FocusMode = Control.FocusModeEnum.None;   // (the game's controller focus must never land on the coach)
        b.MouseDefaultCursorShape = Control.CursorShape.PointingHand;
        b.AddThemeFontSizeOverride("font_size", Math.Max(9, (int)(size * _scale)));
        foreach (string c in new[] { "font_color", "font_hover_color", "font_pressed_color", "font_hover_pressed_color" }) b.AddThemeColorOverride(c, Cream);
        foreach ((string state, float a) in new[] { ("normal", 0.10f), ("hover", 0.25f), ("pressed", 0.35f), ("hover_pressed", 0.35f) })
            b.AddThemeStyleboxOverride(state, Box(new Color(Gold, a), new Color(Gold, 0.5f), 5, 8, 2));
        return b;
    }

    private void Press(Control parent, string text, Action act)
    {
        Button b = Styled(new Button { Text = text }, 13);
        b.Pressed += act;
        parent.AddChild(b);
    }

    private OptionButton LanguageMenu(string setting)
    {
        // Names in every script: the system's fonts have them all.
        SystemFont font = new() { FontNames = new[] { "Segoe UI", "Noto Sans", "sans-serif" }, AllowSystemFallback = true };
        OptionButton menu = Styled(new OptionButton { FitToLongestItem = false }, 12);
        menu.AddThemeFontOverride("font", font);
        PopupMenu list = menu.GetPopup();
        list.AddThemeFontOverride("font", font);
        list.AddThemeFontSizeOverride("font_size", Math.Max(10, (int)(14 * _scale)));
        List<string> codes = new() { "auto" };
        menu.AddItem("Auto");
        foreach ((string code, string name) in Texts.Languages)
        {
            menu.AddItem(name);
            codes.Add(code);
        }
        menu.Selected = Math.Max(0, codes.IndexOf(setting.Trim().ToLowerInvariant()));
        menu.ItemSelected += i => LanguageChosen?.Invoke(codes[(int)i]);
        return menu;
    }

    private void Fold(bool fold)
    {
        ShowFolded(fold);
        Resize();
        Folded?.Invoke(fold);
    }

    private void ShowFolded(bool fold)
    {
        _mini.Visible = fold;
        _full.Visible = !fold;
        _panel.CustomMinimumSize = new Vector2(fold ? 0 : Width * _scale, 0);
    }

    private Vector2 View()
    {
        Vector2 v = _panel.GetViewport()?.GetVisibleRect().Size ?? Vector2.Zero;
        return v.X > 0 && v.Y > 0 ? v : new Vector2(1920, 1080);
    }

    private void Resize()
    {
        _panel.ResetSize();
        Vector2 view = View(), p = _panel.Position, s = _panel.Size;
        _panel.Position = new Vector2(Math.Clamp(p.X, 0, Math.Max(0, view.X - s.X)), Math.Clamp(p.Y, 0, Math.Max(0, view.Y - s.Y)));
    }

    private void OnInput(InputEvent e)
    {
        if (e is InputEventMouseButton { ButtonIndex: MouseButton.Left } b)
        {
            if (b.Pressed) _drag = b.GlobalPosition - _panel.Position;
            else if (_drag.HasValue)
            {
                _drag = null;
                Moved?.Invoke(_panel.Position);
            }
            _panel.AcceptEvent();
        }
        else if (e is InputEventMouseMotion m && _drag.HasValue)
        {
            _panel.Position = m.GlobalPosition - _drag.Value;
            Resize();
            _panel.AcceptEvent();
        }
    }
}
