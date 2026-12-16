using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;

namespace SimKitPanel
{
    public class SchedulesView : Grid
    {
        private readonly Window _owner;
        private readonly string _modDir;
        private readonly string _configPath;
        private readonly Action<string> _onToast;

        public Dictionary<string, object> Cfg { get; private set; }
        private Dictionary<string, object> _live = new Dictionary<string, object>();
        private int? _selectedSid;
        private int _activeSubTab;

        private StackPanel _schedListPanel;
        private TextBlock _bannerTitle;
        private TextBlock _bannerSub;
        private Button _masterBtn;
        private readonly Button[] _tabBtns = new Button[3];
        private readonly UIElement[] _tabPages = new UIElement[3];

        private Canvas _timelineCanvas;
        private StackPanel _blocksPanel;
        private StackPanel _membersPanel;
        private StackPanel _livePickerPanel;
        private WrapPanel _ageFilterBar;
        private string _selectedAgeFilter = "all";
        private readonly Dictionary<string, Button> _ageFilterBtns = new Dictionary<string, Button>();
        private StackPanel _activitySettingsPanel;

        private static readonly Tuple<string, string>[] AgeFilters = {
            Tuple.Create("all", "全部"),
            Tuple.Create("baby", "新生儿"),
            Tuple.Create("infant", "婴儿"),
            Tuple.Create("toddler", "幼儿"),
            Tuple.Create("child", "儿童"),
            Tuple.Create("teen", "青少年"),
            Tuple.Create("youngadult", "青年"),
            Tuple.Create("adult", "成年"),
            Tuple.Create("elder", "老年")
        };

        private static string FormatAgeCn(string rawAge)
        {
            string k = (rawAge ?? "").Trim().ToLowerInvariant().Replace("_", "").Replace(" ", "");
            foreach (var af in AgeFilters)
            {
                if (af.Item1 == k) return af.Item2;
            }
            return string.IsNullOrEmpty(k) ? "" : rawAge;
        }

        public SchedulesView(Window owner, string modDir, Action<string> onToast)
        {
            _owner = owner;
            _modDir = modDir;
            _onToast = onToast;
            _configPath = System.IO.Path.Combine(_modDir, "SimKit_Schedules_config.json");

            // Auto-migrate legacy SimSchedules_config.json if present
            string legacy = System.IO.Path.Combine(_modDir, "SimSchedules_config.json");
            if (!File.Exists(_configPath) && File.Exists(legacy))
            {
                try { File.Copy(legacy, _configPath, false); } catch { }
            }

            Cfg = LoadConfig();
            var scheds = JsonHelper.EnsureList(Cfg, "schedules");
            if (scheds.Count > 0 && scheds[0] is Dictionary<string, object>)
                _selectedSid = JsonHelper.GetInt((Dictionary<string, object>)scheds[0], "id", 1);

            ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(228) });
            ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(12) });
            ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var sb = BuildSidebar();
            Grid.SetColumn(sb, 0);
            Children.Add(sb);

            var right = BuildRight();
            Grid.SetColumn(right, 2);
            Children.Add(right);

            SwitchTab(0);
            RefreshAll();
        }

        private Dictionary<string, object> LoadConfig()
        {
            if (File.Exists(_configPath))
            {
                try
                {
                    var d = JsonHelper.LoadDict(_configPath);
                    JsonHelper.EnsureDict(d, "settings");
                    JsonHelper.EnsureList(d, "schedules");
                    return d;
                }
                catch { }
            }
            return new Dictionary<string, object>
            {
                { "config_version", 4 },
                { "settings", new Dictionary<string, object> {
                    { "schedules_enabled", true },
                    { "check_every_sim_minutes", 1 },
                    { "give_up_after_failed_attempts", 6 },
                    { "menu_hotkey", "ctrl+shift+m" },
                    { "language", "zh_cn" },
                    { "eat_at_table", true },
                    { "sleep_in_bed", false }
                }},
                { "schedules", new List<object>() }
            };
        }

        public void SaveConfig(string toast = "已自动保存并同步至游戏")
        {
            JsonHelper.SaveAtomic(_configPath, Cfg);
            _onToast(toast);
        }

        public void UpdateLive(Dictionary<string, object> live)
        {
            _live = live ?? new Dictionary<string, object>();
            if (_activeSubTab == 0) DrawTimeline();
            else if (_activeSubTab == 1)
            {
                var sch = SelectedSchedule();
                if (sch != null) RenderLivePicker(sch);
            }
        }

        private Dictionary<string, object> SelectedSchedule()
        {
            var list = JsonHelper.EnsureList(Cfg, "schedules");
            foreach (var item in list)
            {
                var d = item as Dictionary<string, object>;
                if (d != null && _selectedSid.HasValue && JsonHelper.GetInt(d, "id", -1) == _selectedSid.Value)
                    return d;
            }
            return null;
        }

        private UIElement BuildSidebar()
        {
            var card = new Border
            {
                Background = AppMeta.Brush(Theme.GlassCard), CornerRadius = new CornerRadius(18),
                BorderBrush = AppMeta.Brush(Theme.BorderCard), BorderThickness = new Thickness(1), Padding = new Thickness(13)
            };
            var dock = new DockPanel();

            var top = new StackPanel();
            var hdr = new DockPanel { Margin = new Thickness(3, 0, 0, 10) };
            _masterBtn = UiFactory.MakeButton("", Theme.SuccessBg, Theme.SuccessFg, true, 10, 3.5, null, null, 16, 12);
            _masterBtn.FontSize = 11;
            _masterBtn.Click += (s, e) => ToggleMaster();
            DockPanel.SetDock(_masterBtn, Dock.Right);
            hdr.Children.Add(_masterBtn);
            hdr.Children.Add(new TextBlock { Text = "日程表", FontFamily = UiFactory.MainFont, FontSize = 14, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center });
            top.Children.Add(hdr);

            var addBtn = UiFactory.MakeButton("新建日程表", Theme.Primary, "#FFFFFF", true, 12, 8, null, "create.png", 17, 16);
            addBtn.HorizontalAlignment = HorizontalAlignment.Stretch;
            addBtn.Margin = new Thickness(0, 0, 0, 12);
            addBtn.Click += (s, e) => CreateSchedule();
            top.Children.Add(addBtn);
            DockPanel.SetDock(top, Dock.Top);
            dock.Children.Add(top);

            var bottom = new Grid { Margin = new Thickness(0, 10, 0, 0) };
            bottom.ColumnDefinitions.Add(new ColumnDefinition());
            bottom.ColumnDefinitions.Add(new ColumnDefinition());
            bottom.ColumnDefinitions.Add(new ColumnDefinition());
            var bRen = UiFactory.MakeButton("重命名", Theme.GlassSubCard, Theme.InkSecondary, false, 6, 5.5, Theme.BorderSubCard, null, 16, 11);
            bRen.FontSize = 11.5; bRen.Margin = new Thickness(0, 0, 4, 0); bRen.Click += (s, e) => RenameSchedule();
            var bTog = UiFactory.MakeButton("启/停", Theme.GlassSubCard, Theme.InkSecondary, false, 6, 5.5, Theme.BorderSubCard, null, 16, 11);
            bTog.FontSize = 11.5; bTog.Margin = new Thickness(2, 0, 2, 0); bTog.Click += (s, e) => ToggleSchedule();
            var bDel = UiFactory.MakeButton("删除", Theme.DangerBg, Theme.DangerFg, false, 6, 5.5, Theme.DangerBorder, null, 16, 11);
            bDel.FontSize = 11.5; bDel.Margin = new Thickness(4, 0, 0, 0); bDel.Click += (s, e) => DeleteSchedule();
            Grid.SetColumn(bRen, 0); Grid.SetColumn(bTog, 1); Grid.SetColumn(bDel, 2);
            bottom.Children.Add(bRen); bottom.Children.Add(bTog); bottom.Children.Add(bDel);
            DockPanel.SetDock(bottom, Dock.Bottom);
            dock.Children.Add(bottom);

            _schedListPanel = new StackPanel();
            dock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _schedListPanel });
            card.Child = dock;
            return card;
        }

        private UIElement BuildRight()
        {
            var dock = new DockPanel();

            var banner = new Border
            {
                Background = AppMeta.Brush(Theme.GlassCard), CornerRadius = new CornerRadius(18),
                BorderBrush = AppMeta.Brush(Theme.BorderCard), BorderThickness = new Thickness(1),
                Padding = new Thickness(18, 12, 18, 12), Margin = new Thickness(0, 0, 0, 11)
            };
            var bd = new DockPanel();
            _bannerSub = new TextBlock { FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary), VerticalAlignment = VerticalAlignment.Center };
            DockPanel.SetDock(_bannerSub, Dock.Right);
            bd.Children.Add(_bannerSub);
            _bannerTitle = new TextBlock { FontFamily = UiFactory.MainFont, FontSize = 15, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center };
            bd.Children.Add(_bannerTitle);
            banner.Child = bd;
            DockPanel.SetDock(banner, Dock.Top);
            dock.Children.Add(banner);

            var tabPillHost = new Border
            {
                Background = AppMeta.Brush(Theme.GlassPillBar),
                BorderBrush = AppMeta.Brush(Theme.BorderCard),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(20),
                Padding = new Thickness(4),
                HorizontalAlignment = HorizontalAlignment.Left,
                Margin = new Thickness(0, 0, 0, 11)
            };
            var tabBar = new StackPanel { Orientation = Orientation.Horizontal };
            string[] names = { "日程时间表", "成员管理", "活动设置" };
            for (int i = 0; i < 3; i++)
            {
                int idx = i;
                var tb = UiFactory.MakeButton(names[i], "#00FFFFFF", Theme.InkSecondary, true, 17, 6.5, null, null, 16, 16);
                if (i < 2) tb.Margin = new Thickness(0, 0, 4, 0);
                tb.Click += (s, e) => SwitchTab(idx);
                _tabBtns[i] = tb;
                tabBar.Children.Add(tb);
            }
            tabPillHost.Child = tabBar;
            DockPanel.SetDock(tabPillHost, Dock.Top);
            dock.Children.Add(tabPillHost);

            var host = new Border
            {
                Background = AppMeta.Brush(Theme.GlassCard), CornerRadius = new CornerRadius(18),
                BorderBrush = AppMeta.Brush(Theme.BorderCard), BorderThickness = new Thickness(1), Padding = new Thickness(18, 15, 18, 15)
            };
            var g = new Grid();
            _tabPages[0] = BuildBlocksPage();
            _tabPages[1] = BuildMembersPage();
            _tabPages[2] = BuildActivitySettingsPage();
            for (int i = 0; i < 3; i++) g.Children.Add(_tabPages[i]);
            host.Child = g;
            dock.Children.Add(host);
            return dock;
        }

        private UIElement BuildBlocksPage()
        {
            var dock = new DockPanel();
            var top = new StackPanel { Margin = new Thickness(0, 0, 0, 12) };
            var hdr = new DockPanel { Margin = new Thickness(0, 0, 0, 9) };
            var addBtn = UiFactory.MakeButton("＋ 添加活动时段", Theme.Primary, "#FFFFFF", true, 15, 6.5, null, null, 16, 16);
            addBtn.Click += (s, e) => AddBlock();
            DockPanel.SetDock(addBtn, Dock.Right);
            hdr.Children.Add(addBtn);
            hdr.Children.Add(new TextBlock { Text = "24 小时日程时间轴（点击色块可直接编辑时间与自主性）", FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center });
            top.Children.Add(hdr);

            var tlBorder = new Border
            {
                Background = AppMeta.Brush(Theme.GlassWell), BorderBrush = AppMeta.Brush(Theme.BorderSubCard), BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(14), Height = 82, ClipToBounds = true
            };
            _timelineCanvas = new Canvas { Background = Brushes.Transparent };
            _timelineCanvas.SizeChanged += (s, e) => DrawTimeline();
            tlBorder.Child = _timelineCanvas;
            top.Children.Add(tlBorder);

            DockPanel.SetDock(top, Dock.Top);
            dock.Children.Add(top);

            _blocksPanel = new StackPanel();
            dock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _blocksPanel });
            return dock;
        }

        private UIElement BuildMembersPage()
        {
            var g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition());
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(16) });
            g.ColumnDefinitions.Add(new ColumnDefinition());

            var ld = new DockPanel();
            var lh = new DockPanel { Margin = new Thickness(0, 0, 0, 9) };
            var man = UiFactory.MakeButton("＋ 手动添加", Theme.TonalBg, Theme.TonalFg, true, 11, 4.5, Theme.TonalBorder, null, 16, 13);
            man.Click += (s, e) => AddMemberManual();
            DockPanel.SetDock(man, Dock.Right);
            lh.Children.Add(man);
            lh.Children.Add(new TextBlock { Text = "当前成员", FontFamily = UiFactory.MainFont, FontSize = 13.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center });
            DockPanel.SetDock(lh, Dock.Top);
            ld.Children.Add(lh);
            _membersPanel = new StackPanel { Margin = new Thickness(8) };
            ld.Children.Add(new Border { Background = AppMeta.Brush(Theme.GlassWell), BorderBrush = AppMeta.Brush(Theme.BorderSoft), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(14), Child = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _membersPanel } });
            Grid.SetColumn(ld, 0);
            g.Children.Add(ld);

            var rd = new DockPanel();
            var rTop = new StackPanel { Margin = new Thickness(0, 2, 0, 9) };
            rTop.Children.Add(new TextBlock { Text = "游戏内小人（一键加入/移出）", FontFamily = UiFactory.MainFont, FontSize = 13.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary), Margin = new Thickness(0, 0, 0, 7) });
            _ageFilterBar = new WrapPanel();
            _ageFilterBtns.Clear();
            foreach (var af in AgeFilters)
            {
                string capKey = af.Item1;
                var fb = UiFactory.MakeButton(af.Item2, Theme.GlassSubCard, Theme.InkSecondary, true, 9.5, 3, Theme.BorderSubCard, null, 16, 12);
                fb.FontSize = 11;
                fb.Margin = new Thickness(0, 0, 5, 5);
                fb.Click += (s, e) =>
                {
                    _selectedAgeFilter = capKey;
                    UpdateAgeFilterVisuals();
                    var sch = SelectedSchedule();
                    if (sch != null) RenderLivePicker(sch);
                };
                _ageFilterBtns[capKey] = fb;
                _ageFilterBar.Children.Add(fb);
            }
            UpdateAgeFilterVisuals();
            rTop.Children.Add(_ageFilterBar);
            DockPanel.SetDock(rTop, Dock.Top);
            rd.Children.Add(rTop);
            _livePickerPanel = new StackPanel { Margin = new Thickness(8) };
            rd.Children.Add(new Border { Background = AppMeta.Brush(Theme.GlassWell), BorderBrush = AppMeta.Brush(Theme.BorderSoft), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(14), Child = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _livePickerPanel } });
            Grid.SetColumn(rd, 2);
            g.Children.Add(rd);
            return g;
        }

        private void UpdateAgeFilterVisuals()
        {
            foreach (var kv in _ageFilterBtns)
            {
                bool active = kv.Key == _selectedAgeFilter;
                kv.Value.Background = AppMeta.Brush(active ? Theme.Primary : Theme.GlassSubCard);
                kv.Value.Foreground = AppMeta.Brush(active ? "#FFFFFF" : Theme.InkSecondary);
                kv.Value.BorderBrush = AppMeta.Brush(active ? Theme.Primary : Theme.BorderSubCard);
            }
        }

        private UIElement BuildActivitySettingsPage()
        {
            var dock = new DockPanel();
            var tip = new Border
            {
                Background = AppMeta.Brush(Theme.TonalBg), BorderBrush = AppMeta.Brush(Theme.TonalBorder), BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(13), Padding = new Thickness(14, 10, 14, 10), Margin = new Thickness(0, 0, 0, 13),
                Child = new TextBlock
                {
                    Text = "这里管理当前日程的做饭/速食开关，以及全局活动行为偏好（餐桌就餐、优先睡床等），修改后会立即热同步至游戏。",
                    FontFamily = UiFactory.MainFont, FontSize = 12, Foreground = AppMeta.Brush(Theme.TonalFg), TextWrapping = TextWrapping.Wrap
                }
            };
            DockPanel.SetDock(tip, Dock.Top);
            dock.Children.Add(tip);
            _activitySettingsPanel = new StackPanel();
            dock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _activitySettingsPanel });
            return dock;
        }

        private void SwitchTab(int idx)
        {
            _activeSubTab = idx;
            for (int i = 0; i < 3; i++)
            {
                bool a = i == idx;
                _tabPages[i].Visibility = a ? Visibility.Visible : Visibility.Collapsed;
                _tabBtns[i].Background = AppMeta.Brush(a ? Theme.Primary : "#00FFFFFF");
                _tabBtns[i].Foreground = AppMeta.Brush(a ? "#FFFFFF" : Theme.InkSecondary);
            }
            if (idx == 0) DrawTimeline();
        }

        public void RefreshAll()
        {
            var settings = JsonHelper.EnsureDict(Cfg, "settings");
            bool en = JsonHelper.GetBool(settings, "schedules_enabled", true);
            _masterBtn.Content = en ? "▶ 运行中" : "⏸ 已暂停";
            _masterBtn.Background = AppMeta.Brush(en ? Theme.SuccessBg : Theme.ForcedBg);
            _masterBtn.Foreground = AppMeta.Brush(en ? Theme.SuccessFg : Theme.ForcedFg);
            RenderSidebar();
            RenderSelectedSchedule();
            RenderActivitySettings();
        }

        private void RenderSidebar()
        {
            _schedListPanel.Children.Clear();
            var list = JsonHelper.EnsureList(Cfg, "schedules");
            if (list.Count == 0)
            {
                _schedListPanel.Children.Add(new TextBlock { Text = "暂无日程表\n点击上方新建", TextAlignment = TextAlignment.Center, FontFamily = UiFactory.MainFont, FontSize = 12, Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(0, 24, 0, 0) });
                return;
            }
            foreach (var obj in list)
            {
                var s = obj as Dictionary<string, object>;
                if (s == null) continue;
                int sid = JsonHelper.GetInt(s, "id", 0);
                bool sel = _selectedSid.HasValue && sid == _selectedSid.Value;
                bool on = JsonHelper.GetBool(s, "enabled", true);
                var card = new Border
                {
                    Background = AppMeta.Brush(sel ? Theme.TonalBg : Theme.GlassSubCard),
                    BorderBrush = AppMeta.Brush(sel ? Theme.Primary : Theme.BorderSubCard),
                    BorderThickness = new Thickness(sel ? 1.6 : 1), CornerRadius = new CornerRadius(13),
                    Padding = new Thickness(12, 9, 12, 9), Margin = new Thickness(0, 0, 0, 7), Cursor = Cursors.Hand
                };
                var sp = new StackPanel();
                sp.Children.Add(new TextBlock { Text = JsonHelper.GetStr(s, "name", "未命名") + (on ? "" : " [停用]"), FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(sel ? Theme.PrimaryDark : (on ? Theme.InkPrimary : Theme.InkMuted)), TextTrimming = TextTrimming.CharacterEllipsis });
                sp.Children.Add(new TextBlock { Text = string.Format("{0} 人 · {1} 个时段", JsonHelper.EnsureList(s, "members").Count, JsonHelper.EnsureList(s, "blocks").Count), FontFamily = UiFactory.MainFont, FontSize = 11, Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 2, 0, 0) });
                card.Child = sp;
                int cap = sid;
                card.MouseLeftButtonUp += (se, e) => { _selectedSid = cap; RenderSidebar(); RenderSelectedSchedule(); };
                _schedListPanel.Children.Add(card);
            }
        }

        private void RenderSelectedSchedule()
        {
            var sch = SelectedSchedule();
            if (sch == null)
            {
                _bannerTitle.Text = "请选择或新建日程表"; _bannerSub.Text = "";
                _blocksPanel.Children.Clear(); _membersPanel.Children.Clear();
                DrawTimeline(); RenderActivitySettings(); return;
            }
            bool on = JsonHelper.GetBool(sch, "enabled", true);
            var auto = JsonHelper.EnsureDict(sch, "autonomy");
            bool cookOn = JsonHelper.GetBool(auto, "cooking", true);
            _bannerTitle.Text = JsonHelper.GetStr(sch, "name", "未命名") + (on ? "" : "（已停用）");
            _bannerSub.Text = string.Format("{0} 人 · {1} 时段 · {2}", JsonHelper.EnsureList(sch, "members").Count, JsonHelper.EnsureList(sch, "blocks").Count, cookOn ? "允许做饭/速食" : "已禁止做饭与优格等速食");
            DrawTimeline();
            RenderBlocks(sch);
            RenderMembers(sch);
            RenderActivitySettings();
        }

        private void DrawTimeline()
        {
            if (_timelineCanvas == null) return;
            _timelineCanvas.Children.Clear();
            double w = _timelineCanvas.ActualWidth; if (w < 100) w = 660;
            double h = _timelineCanvas.ActualHeight; if (h < 40) h = 80;
            double padL = 22, padR = 24, usable = Math.Max(100, w - padL - padR);

            for (int hr = 0; hr <= 24; hr += 2)
            {
                double x = padL + (hr / 24.0) * usable;
                _timelineCanvas.Children.Add(new Line { X1 = x, Y1 = 22, X2 = x, Y2 = h - 7, Stroke = AppMeta.Brush("#EED2DF"), StrokeThickness = 1, StrokeDashArray = new DoubleCollection { 2, 2 } });
                var lbl = new TextBlock { Text = string.Format("{0:D2}:00", hr), FontFamily = UiFactory.MonoFont, FontSize = 9, Foreground = AppMeta.Brush(Theme.InkMuted) };
                Canvas.SetLeft(lbl, x - 14); Canvas.SetTop(lbl, 4);
                _timelineCanvas.Children.Add(lbl);
            }

            var sch = SelectedSchedule();
            if (sch != null)
            {
                var blocks = JsonHelper.EnsureList(sch, "blocks");
                var auto = JsonHelper.EnsureDict(sch, "autonomy");
                for (int idx = 0; idx < blocks.Count; idx++)
                {
                    var rb = blocks[idx] as Dictionary<string, object>;
                    if (rb == null) continue;
                    var meta = AppMeta.GetTask(JsonHelper.GetStr(rb, "task", "eat"));
                    string bmode = JsonHelper.GetStr(rb, "mode", "");
                    bool isReq = bmode == "require" ? true : (bmode == "suggest" ? false : !JsonHelper.GetBool(auto, meta.Kind, true));
                    int sMin, eMin;
                    try { sMin = TimeDaysHelper.ParseTime(JsonHelper.GetStr(rb, "start", "00:00")); eMin = TimeDaysHelper.ParseTime(JsonHelper.GetStr(rb, "end", "01:00")); }
                    catch { continue; }
                    var segs = sMin < eMin ? new[] { Tuple.Create(sMin, eMin) } : new[] { Tuple.Create(sMin, 1440), Tuple.Create(0, eMin) };
                    int cap = idx;
                    foreach (var seg in segs)
                    {
                        if (seg.Item2 <= seg.Item1) continue;
                        double x1 = padL + (seg.Item1 / 1440.0) * usable, x2 = padL + (seg.Item2 / 1440.0) * usable;
                        var bar = new Border
                        {
                            Width = Math.Max(6, x2 - x1), Height = h - 38, Background = AppMeta.Brush(meta.Bg),
                            BorderBrush = AppMeta.Brush(meta.Accent), BorderThickness = new Thickness(1.5), CornerRadius = new CornerRadius(9), Cursor = Cursors.Hand,
                            ToolTip = string.Format("{0} [{1}] {2}-{3} ({4})", meta.Label, isReq ? "强制" : "建议", JsonHelper.GetStr(rb, "start"), JsonHelper.GetStr(rb, "end"), TimeDaysHelper.FmtDaysCn(rb.ContainsKey("days") ? rb["days"] : null))
                        };
                        if (x2 - x1 >= 22)
                            bar.Child = new TextBlock { Text = meta.Label, FontFamily = UiFactory.MainFont, FontSize = (x2 - x1 < 34 ? 9.5 : 10.5), FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(meta.Accent), HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
                        bar.MouseLeftButtonUp += (s, e) => EditBlock(cap);
                        Canvas.SetLeft(bar, x1); Canvas.SetTop(bar, 26);
                        _timelineCanvas.Children.Add(bar);
                    }
                }
            }

            string simTime = JsonHelper.GetStr(_live, "sim_time", "");
            if (simTime.Contains(":") && !simTime.Contains("--"))
            {
                try
                {
                    var p = simTime.Split(':');
                    double xm = padL + ((int.Parse(p[0]) * 60 + int.Parse(p[1])) / 1440.0) * usable;
                    _timelineCanvas.Children.Add(new Line { X1 = xm, Y1 = 18, X2 = xm, Y2 = h - 4, Stroke = AppMeta.Brush(Theme.Primary), StrokeThickness = 2 });
                    var dot = new Ellipse { Width = 8, Height = 8, Fill = AppMeta.Brush(Theme.Primary) };
                    Canvas.SetLeft(dot, xm - 4); Canvas.SetTop(dot, 15);
                    _timelineCanvas.Children.Add(dot);
                }
                catch { }
            }
        }

        private void RenderBlocks(Dictionary<string, object> sch)
        {
            _blocksPanel.Children.Clear();
            var blocks = JsonHelper.EnsureList(sch, "blocks");
            var auto = JsonHelper.EnsureDict(sch, "autonomy");
            if (blocks.Count == 0)
            {
                _blocksPanel.Children.Add(new TextBlock { Text = "还没有活动时段，点击右上角「＋ 添加活动时段」。", FontFamily = UiFactory.MainFont, FontSize = 12, Foreground = AppMeta.Brush(Theme.InkMuted), HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 26, 0, 0) });
                return;
            }
            for (int i = 0; i < blocks.Count; i++)
            {
                var rb = blocks[i] as Dictionary<string, object>;
                if (rb == null) continue;
                int idx = i;
                var meta = AppMeta.GetTask(JsonHelper.GetStr(rb, "task", "eat"));
                string bmode = JsonHelper.GetStr(rb, "mode", "");
                bool isReq = bmode == "require" ? true : (bmode == "suggest" ? false : !JsonHelper.GetBool(auto, meta.Kind, true));
                var card = new Border { Background = AppMeta.Brush(Theme.GlassSubCard), BorderBrush = AppMeta.Brush(Theme.BorderSubCard), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(14), Padding = new Thickness(13, 10, 13, 10), Margin = new Thickness(0, 0, 0, 8) };
                var dock = new DockPanel();
                var btns = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                if (i > 0) { var up = UiFactory.MakeButton("↑", Theme.GlassGhostBtn, Theme.InkSecondary, false, 8, 4.5, Theme.BorderSubCard, null, 16, 10); up.Margin = new Thickness(0, 0, 5, 0); up.Click += (s, e) => MoveBlock(idx, -1); btns.Children.Add(up); }
                if (i < blocks.Count - 1) { var dn = UiFactory.MakeButton("↓", Theme.GlassGhostBtn, Theme.InkSecondary, false, 8, 4.5, Theme.BorderSubCard, null, 16, 10); dn.Margin = new Thickness(0, 0, 5, 0); dn.Click += (s, e) => MoveBlock(idx, 1); btns.Children.Add(dn); }
                var ed = UiFactory.MakeButton("编辑", Theme.TonalBg, Theme.TonalFg, true, 11, 4.5, Theme.TonalBorder, null, 16, 11); ed.Margin = new Thickness(0, 0, 5, 0); ed.Click += (s, e) => EditBlock(idx);
                var del = UiFactory.MakeButton("删除", Theme.DangerBg, Theme.DangerFg, false, 10, 4.5, Theme.DangerBorder, null, 16, 11); del.Click += (s, e) => RemoveBlock(idx);
                btns.Children.Add(ed); btns.Children.Add(del);
                DockPanel.SetDock(btns, Dock.Right);
                dock.Children.Add(btns);

                var left = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                var ic = IconStore.Get(meta.IconName);
                if (ic != null)
                {
                    var imgEl = new Image { Source = ic, Width = 22, Height = 22 };
                    RenderOptions.SetBitmapScalingMode(imgEl, BitmapScalingMode.HighQuality);
                    left.Children.Add(new Border { Width = 38, Height = 38, CornerRadius = new CornerRadius(11), Background = AppMeta.Brush(meta.Bg), Margin = new Thickness(0, 0, 12, 0), Child = imgEl });
                }
                var info = new StackPanel();
                var r1 = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                r1.Children.Add(new TextBlock { Text = meta.Label, FontFamily = UiFactory.MainFont, FontSize = 13.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(meta.Accent) });
                r1.Children.Add(new TextBlock { Text = string.Format("  {0} — {1}", JsonHelper.GetStr(rb, "start"), JsonHelper.GetStr(rb, "end")), FontFamily = UiFactory.MonoFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary) });
                bool isCarry = rb.ContainsKey("carry_over")
                    ? JsonHelper.GetBool(rb, "carry_over", false)
                    : (isReq ? JsonHelper.GetBool(auto, "required_carry", false) : JsonHelper.GetBool(auto, "carry_over", true));
                var modeBtn = UiFactory.MakeButton(isReq ? "强制执行" : "建议执行", isReq ? Theme.ForcedBg : Theme.SuccessBg, isReq ? Theme.ForcedFg : Theme.SuccessFg, true, 9, 2, null, null, 16, 10);
                modeBtn.FontSize = 10.5;
                modeBtn.Margin = new Thickness(9, 0, 0, 0);
                modeBtn.ToolTip = "点击切换此活动时段的自主性（强制 / 建议，仅对本时段独立生效）";
                var capRb = rb;
                bool capReq = isReq;
                bool capCarry = isCarry;
                modeBtn.Click += (s, e) => { capRb["mode"] = capReq ? "suggest" : "require"; if (!capRb.ContainsKey("carry_over")) capRb["carry_over"] = capCarry; SaveConfig("本时段自主性已切换"); RenderSelectedSchedule(); };
                r1.Children.Add(modeBtn);

                var carryBtn = UiFactory.MakeButton(isCarry ? "可延续" : "仅时段内", isCarry ? Theme.CarryBg : Theme.GlassWell, isCarry ? Theme.CarryFg : Theme.InkSecondary, true, 9, 2, null, null, 16, 10);
                carryBtn.FontSize = 10.5;
                carryBtn.Margin = new Thickness(6, 0, 0, 0);
                carryBtn.ToolTip = "点击切换此活动是否允许延续到时段外（仅对本时段独立生效）";
                carryBtn.Click += (s, e) => { capRb["carry_over"] = !capCarry; SaveConfig("本时段延续规则已切换"); RenderSelectedSchedule(); };
                r1.Children.Add(carryBtn);
                info.Children.Add(r1);
                info.Children.Add(new TextBlock { Text = TimeDaysHelper.FmtDaysCn(rb.ContainsKey("days") ? rb["days"] : null), FontFamily = UiFactory.MainFont, FontSize = 11, Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 3, 0, 0) });
                left.Children.Add(info);
                dock.Children.Add(left);
                card.Child = dock;
                _blocksPanel.Children.Add(card);
            }
        }

        private void RenderMembers(Dictionary<string, object> sch)
        {
            _membersPanel.Children.Clear();
            var members = JsonHelper.EnsureList(sch, "members");
            if (members.Count == 0)
                _membersPanel.Children.Add(new TextBlock { Text = "暂无成员", TextAlignment = TextAlignment.Center, FontFamily = UiFactory.MainFont, FontSize = 12, Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(0, 22, 0, 0) });
            else
            {
                foreach (var obj in members)
                {
                    var m = obj as Dictionary<string, object>;
                    long? mid = m != null ? JsonHelper.GetLongNullable(m, "id") : null;
                    string mname = m != null ? JsonHelper.GetStr(m, "name", "?") : (obj != null ? obj.ToString() : "?");
                    var row = new Border { Background = AppMeta.Brush(Theme.GlassSubCard), BorderBrush = AppMeta.Brush(Theme.BorderSubCard), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(11), Padding = new Thickness(11, 8, 11, 8), Margin = new Thickness(0, 0, 0, 6) };
                    var d = new DockPanel();
                    var rm = UiFactory.MakeButton("移出", Theme.DangerBg, Theme.DangerFg, false, 10, 3.5, Theme.DangerBorder, null, 16, 11);
                    rm.Click += (s, e) => RemoveMember(mid, mname);
                    DockPanel.SetDock(rm, Dock.Right);
                    d.Children.Add(rm);
                    d.Children.Add(new TextBlock { Text = mname, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center });
                    row.Child = d;
                    _membersPanel.Children.Add(row);
                }
            }
            RenderLivePicker(sch);
        }

        private void RenderLivePicker(Dictionary<string, object> sch)
        {
            _livePickerPanel.Children.Clear();
            var sims = JsonHelper.EnsureList(_live, "sims");
            if (sims.Count == 0)
            {
                _livePickerPanel.Children.Add(new TextBlock { Text = "进入游戏生活模式后，\n家庭小人会自动出现在这里。", TextAlignment = TextAlignment.Center, FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(0, 22, 0, 0) });
                return;
            }
            var mIds = new HashSet<long>();
            var mNames = new HashSet<string>();
            foreach (var o in JsonHelper.EnsureList(sch, "members"))
            {
                var d = o as Dictionary<string, object>;
                if (d == null) continue;
                var lid = JsonHelper.GetLongNullable(d, "id");
                if (lid.HasValue) mIds.Add(lid.Value);
                mNames.Add(TimeDaysHelper.NormName(JsonHelper.GetStr(d, "name")));
            }
            int shown = 0;
            foreach (var o in sims)
            {
                var s = o as Dictionary<string, object>;
                if (s == null) continue;
                string rawAge = JsonHelper.GetStr(s, "age", "").Trim().ToLowerInvariant().Replace("_", "").Replace(" ", "");
                if (_selectedAgeFilter != "all" && rawAge != _selectedAgeFilter)
                    continue;
                shown++;
                long? sid = JsonHelper.GetLongNullable(s, "id");
                string sname = JsonHelper.GetStr(s, "name", "?");
                string ageCn = FormatAgeCn(rawAge);
                bool joined = (sid.HasValue && mIds.Contains(sid.Value)) || mNames.Contains(TimeDaysHelper.NormName(sname));
                var row = new Border { Background = AppMeta.Brush(Theme.GlassSubCard), BorderBrush = AppMeta.Brush(Theme.BorderSubCard), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(11), Padding = new Thickness(11, 8, 11, 8), Margin = new Thickness(0, 0, 0, 6) };
                var d = new DockPanel();
                var btn = joined
                    ? UiFactory.MakeButton("✓ 已加入", Theme.SuccessBg, Theme.SuccessFg, true, 10, 3.5, null, null, 16, 11)
                    : UiFactory.MakeButton("＋ 加入", Theme.Primary, "#FFFFFF", true, 11, 3.5, null, null, 16, 11);
                btn.Click += (se, e) => { if (joined) RemoveMember(sid, sname); else AddMember(sid, sname); };
                DockPanel.SetDock(btn, Dock.Right);
                d.Children.Add(btn);
                var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                sp.Children.Add(new TextBlock { Text = sname, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary) });
                string tag = string.IsNullOrEmpty(ageCn)
                    ? string.Format(" [{0}]", JsonHelper.GetBool(s, "in_household") ? "本户" : "访客")
                    : string.Format(" [{0} · {1}]", JsonHelper.GetBool(s, "in_household") ? "本户" : "访客", ageCn);
                sp.Children.Add(new TextBlock { Text = tag, FontFamily = UiFactory.MainFont, FontSize = 10.5, Foreground = AppMeta.Brush(Theme.InkSecondary), VerticalAlignment = VerticalAlignment.Center });
                d.Children.Add(sp);
                row.Child = d;
                _livePickerPanel.Children.Add(row);
            }
            if (shown == 0)
            {
                _livePickerPanel.Children.Add(new TextBlock
                {
                    Text = string.Format("当前没有「{0}」年龄段的小人。", FormatAgeCn(_selectedAgeFilter)),
                    TextAlignment = TextAlignment.Center, FontFamily = UiFactory.MainFont, FontSize = 11.5,
                    Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(0, 22, 0, 0)
                });
            }
        }

        private void RenderActivitySettings()
        {
            if (_activitySettingsPanel == null) return;
            _activitySettingsPanel.Children.Clear();
            var settings = JsonHelper.EnsureDict(Cfg, "settings");
            var sch = SelectedSchedule();

            if (sch != null)
            {
                var auto = JsonHelper.EnsureDict(sch, "autonomy");
                _activitySettingsPanel.Children.Add(new TextBlock
                {
                    Text = string.Format("当前日程规则（{0}）", JsonHelper.GetStr(sch, "name", "未命名")),
                    FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                    Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(3, 0, 0, 8)
                });

                var schedItems = new[]
                {
                    Tuple.Create("cooking", "做饭与速食 · 自主做饭与吃优格等速食", "cook.png", true,
                        "当前允许：模拟人可以自主做饭或吃优格/麦片等速食。",
                        "当前已禁止：彻底禁止自主做饭，以及吃优格、麦片、微波炉等一切速食（强制吃饭仅吃现成餐盘或冰箱剩菜）。")
                };

                foreach (var it in schedItems)
                {
                    string key = it.Item1;
                    bool val = JsonHelper.GetBool(auto, key, it.Item4);
                    string btnText = key == "cooking" ? (val ? "允许自主" : "已禁止做饭/速食") : (val ? "已开启" : "已关闭");
                    string btnBg = key == "cooking" ? (val ? Theme.SuccessBg : Theme.ForcedBg) : (val ? Theme.SuccessBg : Theme.GlassWell);
                    string btnFg = key == "cooking" ? (val ? Theme.SuccessFg : Theme.ForcedFg) : (val ? Theme.SuccessFg : Theme.InkSecondary);
                    AddActivitySettingCard(it.Item2, val ? it.Item5 : it.Item6, it.Item3, btnText, btnBg, btnFg, () =>
                    {
                        auto[key] = !val;
                        SaveConfig("日程规则已保存并同步");
                        RenderSelectedSchedule();
                    });
                }
            }

            _activitySettingsPanel.Children.Add(new TextBlock
            {
                Text = "全局活动行为偏好（对所有日程生效）",
                FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(3, sch != null ? 10 : 0, 0, 8)
            });

            var items = new[]
            {
                Tuple.Create("eat_at_table", "吃饭活动 · 优先坐餐桌吃饭", "eat.png", true,
                    "已开启：模拟人吃饭时会强烈优先选择餐桌与餐椅就坐。",
                    "已关闭：模拟人按游戏默认行为随意找地方吃饭。"),
                Tuple.Create("sleep_in_bed", "睡觉活动 · 优先选床睡觉", "sleep.png", false,
                    "已开启：有空床时（含配偶双人床空位）优先选床，不乱睡沙发；若家里没有空床，仍会自动允许睡沙发/躺椅。",
                    "已关闭：按距离就近选择，不特别优先床铺。"),
            };

            foreach (var it in items)
            {
                string key = it.Item1;
                bool val = JsonHelper.GetBool(settings, key, it.Item4);
                AddActivitySettingCard(it.Item2, val ? it.Item5 : it.Item6, it.Item3,
                    val ? "已开启" : "已关闭",
                    val ? Theme.SuccessBg : Theme.GlassWell,
                    val ? Theme.SuccessFg : Theme.InkSecondary,
                    () =>
                    {
                        settings[key] = !val;
                        SaveConfig("活动设置已保存并同步");
                        RenderActivitySettings();
                    });
            }
        }

        private void AddActivitySettingCard(string title, string desc, string iconName, string btnText, string btnBg, string btnFg, Action onClick)
        {
            var card = new Border
            {
                Background = AppMeta.Brush(Theme.GlassSubCard), BorderBrush = AppMeta.Brush(Theme.BorderSubCard), BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(14), Padding = new Thickness(15, 13, 15, 13), Margin = new Thickness(0, 0, 0, 9)
            };
            var dock = new DockPanel();
            var btn = UiFactory.MakeButton(btnText, btnBg, btnFg, true, 15, 6.5, null, null, 16, 14);
            btn.VerticalAlignment = VerticalAlignment.Center;
            btn.Margin = new Thickness(12, 0, 0, 0);
            btn.Click += (s, e) => onClick();
            DockPanel.SetDock(btn, Dock.Right);
            dock.Children.Add(btn);

            var left = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            var ic = IconStore.Get(iconName);
            if (ic != null)
            {
                var imgEl = new Image { Source = ic, Width = 24, Height = 24 };
                RenderOptions.SetBitmapScalingMode(imgEl, BitmapScalingMode.HighQuality);
                left.Children.Add(new Border { Width = 40, Height = 40, CornerRadius = new CornerRadius(11), Background = AppMeta.Brush(Theme.TonalBg), Margin = new Thickness(0, 0, 12, 0), Child = imgEl });
            }
            var txt = new StackPanel();
            txt.Children.Add(new TextBlock { Text = title, FontFamily = UiFactory.MainFont, FontSize = 13.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary) });
            txt.Children.Add(new TextBlock { Text = desc, FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary), TextWrapping = TextWrapping.Wrap, MaxWidth = 460, Margin = new Thickness(0, 3, 0, 0) });
            left.Children.Add(txt);
            dock.Children.Add(left);
            card.Child = dock;
            _activitySettingsPanel.Children.Add(card);
        }

        private void ToggleMaster() { var s = JsonHelper.EnsureDict(Cfg, "settings"); s["schedules_enabled"] = !JsonHelper.GetBool(s, "schedules_enabled", true); SaveConfig("已切换日程总开关"); RefreshAll(); }
        private void CreateSchedule()
        {
            var list = JsonHelper.EnsureList(Cfg, "schedules");
            int nextId = 1;
            foreach (var o in list) { var d = o as Dictionary<string, object>; if (d != null) nextId = Math.Max(nextId, JsonHelper.GetInt(d, "id", 0) + 1); }
            var dlg = new PromptDialog(_owner, "新建日程表", "请输入新日程表名称：", "日程表 " + nextId);
            if (dlg.ShowDialog() != true || string.IsNullOrEmpty(dlg.ResultText)) return;
            list.Add(new Dictionary<string, object> {
                { "id", nextId }, { "name", dlg.ResultText }, { "enabled", true }, { "members", new List<object>() },
                { "autonomy", new Dictionary<string, object> { { "eating", true }, { "sleeping", true }, { "showering", true }, { "cooking", false }, { "working", true }, { "homework", true }, { "carry_over", true }, { "required_carry", false } } },
                { "blocks", new List<object>() }
            });
            _selectedSid = nextId; SaveConfig("已新建日程表"); RefreshAll();
        }
        private void RenameSchedule() { var sch = SelectedSchedule(); if (sch == null) return; var dlg = new PromptDialog(_owner, "重命名", "新名称：", JsonHelper.GetStr(sch, "name")); if (dlg.ShowDialog() == true && !string.IsNullOrEmpty(dlg.ResultText)) { sch["name"] = dlg.ResultText; SaveConfig("已重命名"); RefreshAll(); } }
        private void ToggleSchedule() { var sch = SelectedSchedule(); if (sch == null) return; sch["enabled"] = !JsonHelper.GetBool(sch, "enabled", true); SaveConfig("已更新启用状态"); RefreshAll(); }
        private void DeleteSchedule()
        {
            var sch = SelectedSchedule(); if (sch == null) return;
            if (MessageBox.Show(_owner, "确定删除「" + JsonHelper.GetStr(sch, "name") + "」？", "确认删除", MessageBoxButton.YesNo) != MessageBoxResult.Yes) return;
            var list = JsonHelper.EnsureList(Cfg, "schedules"); list.Remove(sch);
            _selectedSid = list.Count > 0 && list[0] is Dictionary<string, object> ? (int?)JsonHelper.GetInt((Dictionary<string, object>)list[0], "id", 1) : null;
            SaveConfig("已删除"); RefreshAll();
        }
        private void AddBlock()
        {
            var sch = SelectedSchedule(); if (sch == null) return;
            var auto = JsonHelper.EnsureDict(sch, "autonomy");
            var dlg = new BlockEditorWindow(_owner, auto);
            if (dlg.ShowDialog() == true && dlg.ResultBlock != null)
            {
                JsonHelper.EnsureList(sch, "blocks").Add(dlg.ResultBlock);
                if (dlg.ResultCookingOn.HasValue)
                    auto["cooking"] = dlg.ResultCookingOn.Value;
                SaveConfig("已添加时段与独立自主性设置");
                RenderSelectedSchedule();
                RenderSidebar();
            }
        }
        private void EditBlock(int idx)
        {
            var sch = SelectedSchedule(); if (sch == null) return;
            var blocks = JsonHelper.EnsureList(sch, "blocks"); if (idx < 0 || idx >= blocks.Count) return;
            var auto = JsonHelper.EnsureDict(sch, "autonomy");
            var dlg = new BlockEditorWindow(_owner, auto, blocks[idx] as Dictionary<string, object>);
            if (dlg.ShowDialog() == true && dlg.ResultBlock != null)
            {
                blocks[idx] = dlg.ResultBlock;
                if (dlg.ResultCookingOn.HasValue)
                    auto["cooking"] = dlg.ResultCookingOn.Value;
                SaveConfig("已更新时段与独立自主性设置");
                RenderSelectedSchedule();
            }
        }
        private void RemoveBlock(int idx) { var sch = SelectedSchedule(); if (sch == null) return; var blocks = JsonHelper.EnsureList(sch, "blocks"); if (idx >= 0 && idx < blocks.Count) { blocks.RemoveAt(idx); SaveConfig("已删除时段"); RenderSelectedSchedule(); RenderSidebar(); } }
        private void MoveBlock(int idx, int delta) { var sch = SelectedSchedule(); if (sch == null) return; var b = JsonHelper.EnsureList(sch, "blocks"); int j = idx + delta; if (j >= 0 && j < b.Count) { var t = b[idx]; b[idx] = b[j]; b[j] = t; SaveConfig("已调整顺序"); RenderBlocks(sch); DrawTimeline(); } }
        private void AddMember(long? id, string name) { var sch = SelectedSchedule(); if (sch == null) return; var e = new Dictionary<string, object> { { "name", name } }; if (id.HasValue) e["id"] = id.Value; JsonHelper.EnsureList(sch, "members").Add(e); SaveConfig("已加入 " + name); RenderSelectedSchedule(); RenderSidebar(); }
        private void AddMemberManual() { var sch = SelectedSchedule(); if (sch == null) return; var dlg = new PromptDialog(_owner, "手动添加成员", "请输入模拟人完整姓名："); if (dlg.ShowDialog() == true && !string.IsNullOrEmpty(dlg.ResultText)) AddMember(null, dlg.ResultText); }
        private void RemoveMember(long? id, string name)
        {
            var sch = SelectedSchedule(); if (sch == null) return;
            string norm = TimeDaysHelper.NormName(name);
            JsonHelper.EnsureList(sch, "members").RemoveAll(o => { var d = o as Dictionary<string, object>; if (d == null) return TimeDaysHelper.NormName(o != null ? o.ToString() : "") == norm; var mid = JsonHelper.GetLongNullable(d, "id"); if (id.HasValue && mid.HasValue) return id.Value == mid.Value; return TimeDaysHelper.NormName(JsonHelper.GetStr(d, "name")) == norm; });
            SaveConfig("已移出 " + name); RenderSelectedSchedule(); RenderSidebar();
        }
    }
}
