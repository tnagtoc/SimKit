using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace SimKitPanel
{
    /// <summary>
    /// Page of the "devoted" module: pairs of Sims and the meter. Every module-specific text on this page comes from the
    /// module's own module.json (name, description and "ui_text"), so renaming or rewording needs only a module update.
    /// </summary>
    public class DevotedView : DockPanel
    {
        private readonly Window _owner;
        private readonly string _cfgPath;
        private readonly string _statePath;
        private readonly Action<string> _onToast;
        private readonly Action _toggleMini;
        private readonly Func<bool> _miniOn;
        private Dictionary<string, object> _cfg;
        private readonly StackPanel _list = new StackPanel();
        private Button _miniBtn;
        private Button _addBtn;
        private TextBlock _titleTb, _subTb, _noteTb;
        private Border _noteBox;
        private Dictionary<string, object> _meta = new Dictionary<string, object>();

        /// <summary>The module's module.json (from the installed modules list).</summary>
        public void SetMeta(Dictionary<string, object> meta)
        {
            _meta = meta ?? new Dictionary<string, object>();
        }

        private string ModName { get { return JsonHelper.GetStr(_meta, "name", JsonHelper.GetStr(_meta, "id", "")); } }

        /// <summary>Text from module.json "ui_text", with {d} {o} {f} {r} filled in.</summary>
        private string T(string key, string d = "", string o = "", string f = "", string r = "")
        {
            var ui = _meta.ContainsKey("ui_text") ? _meta["ui_text"] as Dictionary<string, object> : null;
            string t = ui != null ? JsonHelper.GetStr(ui, key, key) : key;
            return t.Replace("{d}", d).Replace("{o}", o).Replace("{f}", f).Replace("{r}", r);
        }

        public DevotedView(Window owner, string modDir, Action<string> onToast, Action toggleMini, Func<bool> miniOn)
        {
            _owner = owner;
            _onToast = onToast;
            _toggleMini = toggleMini;
            _miniOn = miniOn;
            _cfgPath = Path.Combine(modDir, "SimKit_devoted_config.json");
            _statePath = Path.Combine(modDir, "SimKit_devoted_state.json");
            LoadConfig();
            BuildUi();
            RefreshAll();
        }

        private void LoadConfig()
        {
            _cfg = null;
            if (File.Exists(_cfgPath)) { try { _cfg = JsonHelper.LoadDict(_cfgPath); } catch { } }
            if (_cfg == null) _cfg = new Dictionary<string, object>();
            JsonHelper.EnsureList(_cfg, "pairs");
        }

        private void SaveConfig(string toast)
        {
            try
            {
                JsonHelper.SaveAtomic(_cfgPath, _cfg);
                if (_onToast != null) _onToast(toast);
            }
            catch (Exception ex)
            {
                SimKitMessage.Show(_owner, "保存失败：" + ex.Message, ModName, MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        }

        private List<Dictionary<string, object>> Pairs()
        {
            return JsonHelper.EnsureList(_cfg, "pairs").OfType<Dictionary<string, object>>().ToList();
        }

        private static TextBlock Txt(string t, double size, string color, bool bold = false)
        {
            return new TextBlock
            {
                Text = t, FontFamily = UiFactory.MainFont, FontSize = size, Foreground = AppMeta.Brush(color),
                FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal, TextWrapping = TextWrapping.Wrap
            };
        }

        private void BuildUi()
        {
            var banner = new Border
            {
                Background = AppMeta.Brush(Theme.GlassCard), CornerRadius = new CornerRadius(18),
                Padding = new Thickness(18, 12, 18, 12), Margin = new Thickness(0, 0, 0, 11)
            };
            var bd = new DockPanel();
            var btns = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _miniBtn = UiFactory.MakeButton("迷你面板", Theme.GlassGhostBtn, Theme.InkSecondary, false, 12, 5, Theme.BorderSoft, null, 16, 14);
            _miniBtn.Margin = new Thickness(0, 0, 8, 0);
            _miniBtn.Click += (s, e) => { if (_toggleMini != null) _toggleMini(); RefreshMiniBtn(); };
            _addBtn = UiFactory.MakeButton("", Theme.Primary, "#FFFFFF", true, 14, 5, null, null, 16, 14);
            _addBtn.Click += (s, e) => AddPair();
            btns.Children.Add(_miniBtn);
            btns.Children.Add(_addBtn);
            DockPanel.SetDock(btns, Dock.Right);
            bd.Children.Add(btns);

            var titleStack = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            var ic = IconStore.Get("devoted.png");
            if (ic != null)
            {
                var img = new Image { Source = ic, Width = 28, Height = 28, Margin = new Thickness(0, 0, 10, 0) };
                RenderOptions.SetBitmapScalingMode(img, BitmapScalingMode.HighQuality);
                titleStack.Children.Add(img);
            }
            var tInfo = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            _titleTb = Txt("", 15, Theme.InkPrimary, true);
            tInfo.Children.Add(_titleTb);
            _subTb = Txt("", 11.5, Theme.InkSecondary);
            _subTb.Margin = new Thickness(0, 2, 0, 0);
            tInfo.Children.Add(_subTb);
            titleStack.Children.Add(tInfo);
            bd.Children.Add(titleStack);
            banner.Child = bd;
            DockPanel.SetDock(banner, Dock.Top);
            Children.Add(banner);

            _noteTb = Txt("", 11.5, Theme.InkSecondary);
            var note = new Border
            {
                Background = AppMeta.Brush(Theme.GlassWell), CornerRadius = new CornerRadius(14),
                Padding = new Thickness(14, 10, 14, 10), Margin = new Thickness(0, 0, 0, 11),
                Child = _noteTb
            };
            _noteBox = note;
            DockPanel.SetDock(note, Dock.Top);
            Children.Add(note);

            var scroll = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _list };
            Children.Add(scroll);
        }

        private void RefreshMiniBtn()
        {
            bool on = _miniOn != null && _miniOn();
            _miniBtn.Background = AppMeta.Brush(on ? Theme.TonalBg : Theme.GlassGhostBtn);
            _miniBtn.Foreground = AppMeta.Brush(on ? Theme.TonalFg : Theme.InkSecondary);
            _miniBtn.Content = on ? "迷你面板：开" : "迷你面板";
        }

        private static long? RefId(Dictionary<string, object> pair, string key)
        {
            var r = pair.ContainsKey(key) ? pair[key] as Dictionary<string, object> : null;
            return r == null ? null : JsonHelper.GetLongNullable(r, "id");
        }

        private static string RefName(Dictionary<string, object> pair, string key)
        {
            var r = pair.ContainsKey(key) ? pair[key] as Dictionary<string, object> : null;
            return r == null ? "?" : JsonHelper.GetStr(r, "name", "?");
        }

        private void AddPair()
        {
            var taken = new HashSet<long>(Pairs().Select(p => RefId(p, "devoted")).Where(x => x.HasValue).Select(x => x.Value));
            var d = SimPickerDialog.Pick(_owner, T("pick_devoted"), s =>
            {
                long? id = JsonHelper.GetLongNullable(s, "id");
                return id.HasValue && !taken.Contains(id.Value);
            });
            if (d == null) return;
            long did = d.PickedId;
            var o = SimPickerDialog.Pick(_owner, T("pick_object", d.PickedName), s =>
            {
                long? id = JsonHelper.GetLongNullable(s, "id");
                return id.HasValue && id.Value != did;
            });
            if (o == null) return;
            var ans = SimKitMessage.Show(_owner,
                T("confirm_add", d.PickedName, o.PickedName), ModName, MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (ans != MessageBoxResult.Yes) return;
            JsonHelper.EnsureList(_cfg, "pairs").Add(new Dictionary<string, object>
            {
                { "devoted", new Dictionary<string, object> { { "id", d.PickedId }, { "name", d.PickedName } } },
                { "object", new Dictionary<string, object> { { "id", o.PickedId }, { "name", o.PickedName } } },
            });
            SaveConfig(T("added", d.PickedName, o.PickedName));
            RefreshAll();
        }

        private void RemovePair(Dictionary<string, object> pair)
        {
            var ans = SimKitMessage.Show(_owner, T("confirm_remove", RefName(pair, "devoted"), RefName(pair, "object")),
                ModName, MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (ans != MessageBoxResult.Yes) return;
            JsonHelper.EnsureList(_cfg, "pairs").Remove(pair);
            SaveConfig(T("removed", RefName(pair, "devoted"), RefName(pair, "object")));
            RefreshAll();
        }

        public void RefreshAll()
        {
            _titleTb.Text = ModName;
            _subTb.Text = JsonHelper.GetStr(_meta, "description");
            _addBtn.Content = T("add_button");
            string note = T("note");
            _noteTb.Text = note == "note" ? "" : note;
            _noteBox.Visibility = _noteTb.Text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
            RefreshMiniBtn();
            Dictionary<string, object> statePairs = new Dictionary<string, object>();
            if (File.Exists(_statePath))
            {
                try { statePairs = JsonHelper.EnsureDict(JsonHelper.LoadDict(_statePath), "pairs"); } catch { }
            }
            _list.Children.Clear();
            var pairs = Pairs();
            if (pairs.Count == 0)
            {
                _list.Children.Add(new Border
                {
                    Background = AppMeta.Brush(Theme.GlassCard), CornerRadius = new CornerRadius(16), Padding = new Thickness(18, 16, 18, 16),
                    Child = Txt(T("empty"), 12.5, Theme.InkSecondary)
                });
                return;
            }
            foreach (var pair in pairs)
            {
                long? did = RefId(pair, "devoted");
                long? oid = RefId(pair, "object");
                string dn = RefName(pair, "devoted");
                string on = RefName(pair, "object");
                Dictionary<string, object> st = null;
                if (did.HasValue && oid.HasValue)
                {
                    string key = did.Value + ":" + oid.Value;
                    if (statePairs.ContainsKey(key)) st = statePairs[key] as Dictionary<string, object>;
                }

                var card = new Border
                {
                    Background = AppMeta.Brush(Theme.GlassCard), CornerRadius = new CornerRadius(16),
                    Padding = new Thickness(18, 12, 14, 12), Margin = new Thickness(0, 0, 0, 9)
                };
                var dock = new DockPanel();
                var rm = UiFactory.MakeButton(T("remove_button"), Theme.DangerBg, Theme.DangerFg, false, 11, 4, Theme.DangerBorder, null, 16, 12);
                rm.FontSize = 11.5;
                rm.VerticalAlignment = VerticalAlignment.Top;
                var captured = pair;
                rm.Click += (s, e) => RemovePair(captured);
                DockPanel.SetDock(rm, Dock.Right);
                dock.Children.Add(rm);

                var info = new StackPanel();
                info.Children.Add(Txt(dn + "  ♥  " + on, 14, Theme.InkPrimary, true));
                if (st == null)
                {
                    var w = Txt(T("not_active"), 11.5, Theme.InkMuted);
                    w.Margin = new Thickness(0, 4, 0, 0);
                    info.Children.Add(w);
                }
                else
                {
                    double dv = Math.Max(0, Math.Min(100, JsonHelper.GetDouble(st, "devotion", 0)));
                    var lbl = Txt(T("meter_label", dn, on), 12, Theme.InkSecondary);
                    lbl.Margin = new Thickness(0, 6, 0, 3);
                    info.Children.Add(lbl);
                    info.Children.Add(MiniPanelWindow.MakeBar(dv, Math.Round(dv) + " / 100"));
                    var row2 = new DockPanel { Margin = new Thickness(0, 6, 0, 0) };
                    var val2 = Txt(T("relation_value", dn, on, Math.Round(JsonHelper.GetDouble(st, "fri", 0)) + "", Math.Round(JsonHelper.GetDouble(st, "rom", 0)) + ""), 12, Theme.InkPrimary, true);
                    val2.Margin = new Thickness(10, 0, 0, 0);
                    DockPanel.SetDock(val2, Dock.Right);
                    row2.Children.Add(val2);
                    row2.Children.Add(Txt(T("relation_label", dn, on), 12, Theme.InkSecondary));
                    info.Children.Add(row2);
                }
                dock.Children.Add(info);
                card.Child = dock;
                _list.Children.Add(card);
            }
        }
    }
}
