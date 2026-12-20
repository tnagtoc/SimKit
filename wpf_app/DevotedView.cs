using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace SimKitPanel
{
    /// <summary>Page of the 挚爱 module: pick devoted Sim / object of devotion pairs and show the devotion meter.</summary>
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
                SimKitMessage.Show(_owner, "保存失败：" + ex.Message, "挚爱", MessageBoxButton.OK, MessageBoxImage.Warning);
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
            var addBtn = UiFactory.MakeButton("＋ 添加挚爱", Theme.Primary, "#FFFFFF", true, 14, 5, null, null, 16, 14);
            addBtn.Click += (s, e) => AddPair();
            btns.Children.Add(_miniBtn);
            btns.Children.Add(addBtn);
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
            tInfo.Children.Add(Txt("挚爱", 15, Theme.InkPrimary, true));
            var sub = Txt("挚爱者只对挚爱对象动心 · 挚爱值只增不减 · 修改实时同步至游戏", 11.5, Theme.InkSecondary);
            sub.Margin = new Thickness(0, 2, 0, 0);
            tInfo.Children.Add(sub);
            titleStack.Children.Add(tInfo);
            bd.Children.Add(titleStack);
            banner.Child = bd;
            DockPanel.SetDock(banner, Dock.Top);
            Children.Add(banner);

            var note = new Border
            {
                Background = AppMeta.Brush(Theme.GlassWell), CornerRadius = new CornerRadius(14),
                Padding = new Thickness(14, 10, 14, 10), Margin = new Thickness(0, 0, 0, 11),
                Child = Txt("挚爱者会拒绝他人的浪漫与亲密互动，不会与他人结婚生子；设为挚爱时若已与他人恋爱或结婚，会分手/离婚，双方关系清零。" +
                            "挚爱对象的感情照常变化；若对象与他人恋爱、亲密或怀孕，挚爱者会吃醋并劝对象分手，对象可以拒绝。" +
                            "下方的「友谊 / 浪漫」是游戏里两人共享的关系值，代表挚爱对象的感情；「挚爱值」是挚爱者自己的感情。", 11.5, Theme.InkSecondary)
            };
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
            var d = SimPickerDialog.Pick(_owner, "选择挚爱者（只对挚爱对象动心的人）", s =>
            {
                long? id = JsonHelper.GetLongNullable(s, "id");
                return id.HasValue && !taken.Contains(id.Value);
            });
            if (d == null) return;
            long did = d.PickedId;
            var o = SimPickerDialog.Pick(_owner, "选择「" + d.PickedName + "」的挚爱对象", s =>
            {
                long? id = JsonHelper.GetLongNullable(s, "id");
                return id.HasValue && id.Value != did;
            });
            if (o == null) return;
            var ans = SimKitMessage.Show(_owner,
                "设定「" + d.PickedName + "」挚爱「" + o.PickedName + "」？\n\n若「" + d.PickedName + "」正与其他人恋爱或结婚，进入游戏后会立即分手/离婚，双方关系清零。",
                "挚爱", MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (ans != MessageBoxResult.Yes) return;
            JsonHelper.EnsureList(_cfg, "pairs").Add(new Dictionary<string, object>
            {
                { "devoted", new Dictionary<string, object> { { "id", d.PickedId }, { "name", d.PickedName } } },
                { "object", new Dictionary<string, object> { { "id", o.PickedId }, { "name", o.PickedName } } },
            });
            SaveConfig("已添加挚爱：" + d.PickedName + " → " + o.PickedName);
            RefreshAll();
        }

        private void RemovePair(Dictionary<string, object> pair)
        {
            var ans = SimKitMessage.Show(_owner, "取消「" + RefName(pair, "devoted") + "」对「" + RefName(pair, "object") + "」的挚爱？",
                "挚爱", MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (ans != MessageBoxResult.Yes) return;
            JsonHelper.EnsureList(_cfg, "pairs").Remove(pair);
            SaveConfig("已取消挚爱");
            RefreshAll();
        }

        public void RefreshAll()
        {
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
                    Child = Txt("还没有挚爱。点击右上角「＋ 添加挚爱」，先选挚爱者，再选挚爱对象（需要游戏正在运行，才能列出模拟人）。", 12.5, Theme.InkSecondary)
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
                var rm = UiFactory.MakeButton("取消挚爱", Theme.DangerBg, Theme.DangerFg, false, 11, 4, Theme.DangerBorder, null, 16, 12);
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
                    var w = Txt("尚未在游戏中生效（进入游戏后数秒内生效）", 11.5, Theme.InkMuted);
                    w.Margin = new Thickness(0, 4, 0, 0);
                    info.Children.Add(w);
                }
                else
                {
                    double dv = Math.Max(0, Math.Min(100, JsonHelper.GetDouble(st, "devotion", 0)));
                    var row = new DockPanel { Margin = new Thickness(0, 6, 0, 0) };
                    var val = Txt("挚爱值 " + Math.Round(dv) + " / 100", 12, Theme.PrimaryDark, true);
                    val.Margin = new Thickness(10, 0, 0, 0);
                    DockPanel.SetDock(val, Dock.Right);
                    row.Children.Add(val);
                    row.Children.Add(Txt(dn + " → " + on, 12, Theme.InkSecondary));
                    info.Children.Add(row);
                    var bar = new Grid { Height = 7, Margin = new Thickness(0, 4, 0, 4) };
                    bar.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(dv, GridUnitType.Star) });
                    bar.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(100 - dv, GridUnitType.Star) });
                    var bg = new Border { CornerRadius = new CornerRadius(4), Background = AppMeta.Brush("#66E8B8CE") };
                    Grid.SetColumnSpan(bg, 2);
                    bar.Children.Add(bg);
                    bar.Children.Add(new Border { CornerRadius = new CornerRadius(4), Background = AppMeta.Brush(Theme.Primary) });
                    info.Children.Add(bar);
                    var row2 = new DockPanel { Margin = new Thickness(0, 2, 0, 0) };
                    var val2 = Txt("友谊 " + Math.Round(JsonHelper.GetDouble(st, "fri", 0)) + " · 浪漫 " + Math.Round(JsonHelper.GetDouble(st, "rom", 0)), 12, Theme.InkPrimary, true);
                    val2.Margin = new Thickness(10, 0, 0, 0);
                    DockPanel.SetDock(val2, Dock.Right);
                    row2.Children.Add(val2);
                    row2.Children.Add(Txt(on + " → " + dn, 12, Theme.InkSecondary));
                    info.Children.Add(row2);
                }
                dock.Children.Add(info);
                card.Child = dock;
                _list.Children.Add(card);
            }
        }
    }
}
