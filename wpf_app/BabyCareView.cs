using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace SimKitPanel
{
    public class BabyCareView : DockPanel
    {
        private readonly Window _owner;
        private readonly string _cfgPath;
        private readonly Action<string> _onToast;

        private Dictionary<string, object> _cfg;
        private Dictionary<string, object> _live = new Dictionary<string, object>();
        private int _activeTab;
        private string _selectedBabyKey;

        private readonly Button[] _tabBtns = new Button[2];
        private readonly UIElement[] _tabPages = new UIElement[2];
        private Button _masterBtn;

        // Tab 1 controls
        private StackPanel _thresholdsPanel;
        private bool _updatingSliders;

        // Tab 2 controls
        private StackPanel _babyListPanel;
        private TextBlock _selBabyHeader;
        private TextBlock _selBabyHint;
        private Button _resetPrioBtn;
        private StackPanel _priorityListPanel;
        private StackPanel _caregiverPickerPanel;

        private static readonly Tuple<string, string, string>[] NeedMeta =
        {
            Tuple.Create("hunger",  "饥饿",      "饥饿度低于此阈值时自动派人喂食（有可用餐椅时 50% 概率尝试宝宝食物）"),
            Tuple.Create("hygiene", "卫生",      "卫生度低于此阈值时自动派人清洁或洗澡"),
            Tuple.Create("bladder", "如厕 / 尿布", "膀胱低于此阈值或拉臭臭时优先换尿布（换完卫生仍低于洗澡阈值则自动改洗澡）"),
            Tuple.Create("energy",  "精力",      "精力低于此阈值时自动派人哄睡 / 抱去婴儿床或幼儿床"),
            Tuple.Create("social",  "社交",      "社交低于此阈值时自动派人抱抱、安抚或互动"),
            Tuple.Create("fun",     "娱乐",      "娱乐低于此阈值时自动派人陪玩、逗笑或讲故事"),
        };

        public BabyCareView(Window owner, string modDir, Action<string> onToast)
        {
            _owner = owner;
            _onToast = onToast;
            _cfgPath = Path.Combine(modDir, "SimKit_baby_care_config.json");
            _cfg = LoadConfig();

            BuildUi();
            SwitchTab(0);
            RefreshAll();
        }

        private Dictionary<string, object> LoadConfig()
        {
            Dictionary<string, object> d = null;
            if (File.Exists(_cfgPath))
            {
                try { d = JsonHelper.LoadDict(_cfgPath); } catch { }
            }
            if (d == null) d = new Dictionary<string, object>();

            if (!d.ContainsKey("enabled")) d["enabled"] = true;
            int defThresh = Clamp(JsonHelper.GetInt(d, "need_threshold", 20), 5, 80);
            d["need_threshold"] = defThresh;

            var nt = JsonHelper.EnsureDict(d, "need_thresholds");
            foreach (var nm in NeedMeta)
            {
                int v = nt.ContainsKey(nm.Item1) ? Clamp(JsonHelper.GetInt(nt, nm.Item1, defThresh), 5, 80) : defThresh;
                nt[nm.Item1] = v;
            }
            d["bath_after_diaper_threshold"] = Clamp(JsonHelper.GetInt(d, "bath_after_diaper_threshold", 50), 10, 95);
            d["baby_food_chance"] = Clamp(JsonHelper.GetInt(d, "baby_food_chance", 50), 0, 100);
            d["check_every_sim_minutes"] = Clamp(JsonHelper.GetInt(d, "check_every_sim_minutes", 2), 1, 30);
            JsonHelper.EnsureDict(d, "baby_caregivers");
            return d;
        }

        private static int Clamp(int v, int lo, int hi)
        {
            return v < lo ? lo : (v > hi ? hi : v);
        }

        private void SaveConfig(string toast = "婴幼儿照顾设置已保存并同步")
        {
            JsonHelper.SaveAtomic(_cfgPath, _cfg);
            if (_onToast != null) _onToast(toast);
        }

        public void UpdateLive(Dictionary<string, object> live)
        {
            _live = live ?? new Dictionary<string, object>();
            if (_activeTab == 1)
                RenderBabyCaregiverPage();
        }

        public void RefreshAll()
        {
            bool en = JsonHelper.GetBool(_cfg, "enabled", true);
            if (_masterBtn != null)
            {
                _masterBtn.Content = en ? "▶ 运行中" : "⏸ 已暂停";
                _masterBtn.Background = AppMeta.Brush(en ? Theme.SuccessBg : Theme.ForcedBg);
                _masterBtn.Foreground = AppMeta.Brush(en ? Theme.SuccessFg : Theme.ForcedFg);
            }
            RenderThresholdsPage();
            RenderBabyCaregiverPage();
        }

        private void BuildUi()
        {
            // Top Banner
            var banner = new Border
            {
                Background = AppMeta.Brush(Theme.GlassCard),
                CornerRadius = new CornerRadius(18),
                Padding = new Thickness(18, 12, 18, 12),
                Margin = new Thickness(0, 0, 0, 11)
            };
            var bd = new DockPanel();
            _masterBtn = UiFactory.MakeButton("▶ 运行中", Theme.SuccessBg, Theme.SuccessFg, true, 12, 5, null, null, 16, 14);
            _masterBtn.Click += (s, e) =>
            {
                _cfg["enabled"] = !JsonHelper.GetBool(_cfg, "enabled", true);
                SaveConfig("已切换更好的婴幼儿照顾开关");
                RefreshAll();
            };
            DockPanel.SetDock(_masterBtn, Dock.Right);
            bd.Children.Add(_masterBtn);

            var titleStack = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            var ic = IconStore.Get("baby_care.png");
            if (ic != null)
            {
                var img = new Image { Source = ic, Width = 28, Height = 28, Margin = new Thickness(0, 0, 10, 0) };
                RenderOptions.SetBitmapScalingMode(img, BitmapScalingMode.HighQuality);
                titleStack.Children.Add(img);
            }
            var tInfo = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            tInfo.Children.Add(new TextBlock
            {
                Text = "更好的婴幼儿照顾", FontFamily = UiFactory.MainFont, FontSize = 15, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary)
            });
            tInfo.Children.Add(new TextBlock
            {
                Text = "从婴幼儿自身需求出发自动派人照顾 · 优先级高于日程表 · 修改实时热同步至游戏",
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 2, 0, 0)
            });
            titleStack.Children.Add(tInfo);
            bd.Children.Add(titleStack);
            banner.Child = bd;
            DockPanel.SetDock(banner, Dock.Top);
            Children.Add(banner);

            // Segmented Pill Tabs
            var tabPillHost = new Border
            {
                Background = AppMeta.Brush(Theme.GlassPillBar),
                CornerRadius = new CornerRadius(20),
                Padding = new Thickness(4),
                HorizontalAlignment = HorizontalAlignment.Left,
                Margin = new Thickness(0, 0, 0, 11)
            };
            var tabBar = new StackPanel { Orientation = Orientation.Horizontal };
            string[] tabNames = { "需求阈值与照顾规则", "婴幼儿照顾者优先级" };
            for (int i = 0; i < 2; i++)
            {
                int idx = i;
                var tb = UiFactory.MakeButton(tabNames[i], "#00FFFFFF", Theme.InkSecondary, true, 18, 6.5, null, null, 16, 16);
                if (i == 0) tb.Margin = new Thickness(0, 0, 4, 0);
                tb.Click += (s, e) => SwitchTab(idx);
                _tabBtns[i] = tb;
                tabBar.Children.Add(tb);
            }
            tabPillHost.Child = tabBar;
            DockPanel.SetDock(tabPillHost, Dock.Top);
            Children.Add(tabPillHost);

            // Main Frosted Host
            var host = new Border
            {
                Background = AppMeta.Brush(Theme.GlassCard),
                CornerRadius = new CornerRadius(18),
                Padding = new Thickness(18, 16, 18, 16)
            };
            var g = new Grid();
            _tabPages[0] = BuildThresholdsPage();
            _tabPages[1] = BuildBabyCaregiverPage();
            g.Children.Add(_tabPages[0]);
            g.Children.Add(_tabPages[1]);
            host.Child = g;
            Children.Add(host);
        }

        private void SwitchTab(int idx)
        {
            _activeTab = idx;
            for (int i = 0; i < 2; i++)
            {
                bool a = i == idx;
                _tabPages[i].Visibility = a ? Visibility.Visible : Visibility.Collapsed;
                _tabBtns[i].Background = AppMeta.Brush(a ? Theme.Primary : "#00FFFFFF");
                _tabBtns[i].Foreground = AppMeta.Brush(a ? "#FFFFFF" : Theme.InkSecondary);
            }
            if (idx == 0) RenderThresholdsPage();
            else RenderBabyCaregiverPage();
        }

        private UIElement BuildThresholdsPage()
        {
            _thresholdsPanel = new StackPanel();
            return new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _thresholdsPanel };
        }

        private void RenderThresholdsPage()
        {
            if (_thresholdsPanel == null) return;
            _updatingSliders = true;
            _thresholdsPanel.Children.Clear();

            var nt = JsonHelper.EnsureDict(_cfg, "need_thresholds");
            int baseThresh = Clamp(JsonHelper.GetInt(_cfg, "need_threshold", 20), 5, 80);

            // 1. Quick master threshold card
            var masterCard = new Border
            {
                Background = AppMeta.Brush(Theme.TonalBg),
                CornerRadius = new CornerRadius(14),
                Padding = new Thickness(15, 12, 15, 12),
                Margin = new Thickness(0, 0, 0, 12)
            };
            var mcStack = new StackPanel();
            var mcTop = new DockPanel();
            var quickPanel = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            foreach (int preset in new[] { 15, 20, 30, 40 })
            {
                int cap = preset;
                var pb = UiFactory.MakeButton(preset + "%", baseThresh == preset ? Theme.Primary : Theme.GlassSubCard, baseThresh == preset ? "#FFFFFF" : Theme.TonalFg, true, 10, 3.5, null, null, 16, 11);
                pb.FontSize = 11.5;
                pb.Margin = new Thickness(6, 0, 0, 0);
                pb.Click += (s, e) =>
                {
                    _cfg["need_threshold"] = cap;
                    foreach (var nm in NeedMeta) nt[nm.Item1] = cap;
                    SaveConfig("已将全部需求触发阈值统一设为 " + cap + "%");
                    RenderThresholdsPage();
                };
                quickPanel.Children.Add(pb);
            }
            DockPanel.SetDock(quickPanel, Dock.Right);
            mcTop.Children.Add(quickPanel);
            mcTop.Children.Add(new TextBlock
            {
                Text = "快捷统一设置全部需求触发阈值（默认 20%，下方也可为每项需求单独微调）",
                FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.TonalFg), VerticalAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap
            });
            mcStack.Children.Add(mcTop);
            masterCard.Child = mcStack;
            _thresholdsPanel.Children.Add(masterCard);

            // 2. Per-need threshold sliders (2-column grid for clean airy layout)
            _thresholdsPanel.Children.Add(SectionTitle("各项需求自动触发照顾阈值（低于设定百分比即派人照顾）"));
            var needGrid = new Grid { Margin = new Thickness(0, 0, 0, 10) };
            needGrid.ColumnDefinitions.Add(new ColumnDefinition());
            needGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(10) });
            needGrid.ColumnDefinitions.Add(new ColumnDefinition());
            for (int r = 0; r < 3; r++) needGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            for (int i = 0; i < NeedMeta.Length; i++)
            {
                var nm = NeedMeta[i];
                string capKey = nm.Item1;
                int curVal = Clamp(JsonHelper.GetInt(nt, capKey, baseThresh), 5, 80);
                var card = MakeSliderCard(nm.Item2, nm.Item3, 5, 80, 5, curVal, "%", val =>
                {
                    nt[capKey] = val;
                    SaveConfig(nm.Item2 + " 触发阈值已调整为 " + val + "%");
                });
                Grid.SetRow(card, i / 2);
                Grid.SetColumn(card, (i % 2) * 2);
                needGrid.Children.Add(card);
            }
            _thresholdsPanel.Children.Add(needGrid);

            // 3. Special care rules (bath after diaper + 50% baby food + check interval)
            _thresholdsPanel.Children.Add(SectionTitle("进阶照顾规则"));

            int bathVal = Clamp(JsonHelper.GetInt(_cfg, "bath_after_diaper_threshold", 50), 10, 95);
            _thresholdsPanel.Children.Add(MakeSliderCard(
                "拉臭臭换尿布后改洗澡的卫生阈值",
                "婴幼儿拉了先换尿布；换完尿布后若卫生度仍低于此值，立即自动改为抱去洗澡（默认 50%）。",
                10, 95, 5, bathVal, "%", val =>
                {
                    _cfg["bath_after_diaper_threshold"] = val;
                    SaveConfig("换尿布后改洗澡阈值已调整为 " + val + "%");
                }));

            int foodChance = Clamp(JsonHelper.GetInt(_cfg, "baby_food_chance", 50), 0, 100);
            _thresholdsPanel.Children.Add(MakeSliderCard(
                "婴儿餐椅尝试宝宝食物概率",
                "当婴幼儿可吃宝宝食物且场内找到空闲可用的宝宝吃饭桌（婴儿餐椅）时，每次喂食引导尝试宝宝食物的概率（默认 50%）。",
                0, 100, 5, foodChance, "%", val =>
                {
                    _cfg["baby_food_chance"] = val;
                    SaveConfig("宝宝食物尝试概率已调整为 " + val + "%");
                }));

            int interval = Clamp(JsonHelper.GetInt(_cfg, "check_every_sim_minutes", 2), 1, 30);
            _thresholdsPanel.Children.Add(MakeSliderCard(
                "需求检查间隔",
                "每隔多少模拟分钟检查一次家庭婴幼儿的需求状态（默认 2 分钟）。",
                1, 30, 1, interval, " 分钟", val =>
                {
                    _cfg["check_every_sim_minutes"] = val;
                    SaveConfig("检查间隔已调整为 " + val + " 模拟分钟");
                }));

            _updatingSliders = false;
        }

        private Border MakeSliderCard(string title, string desc, int min, int max, int step, int cur, string suffix, Action<int> onChanged)
        {
            var card = new Border
            {
                Background = AppMeta.Brush(Theme.GlassSubCard),
                CornerRadius = new CornerRadius(14),
                Padding = new Thickness(14, 11, 14, 11),
                Margin = new Thickness(0, 0, 0, 9)
            };
            var sp = new StackPanel();
            var top = new DockPanel();
            var valPill = new Border
            {
                Background = AppMeta.Brush(Theme.TonalBg),
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(10, 2.5, 10, 2.5),
                VerticalAlignment = VerticalAlignment.Center
            };
            var valText = new TextBlock
            {
                Text = cur + suffix, FontFamily = UiFactory.MonoFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.PrimaryDark)
            };
            valPill.Child = valText;
            DockPanel.SetDock(valPill, Dock.Right);
            top.Children.Add(valPill);
            top.Children.Add(new TextBlock
            {
                Text = title, FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center
            });
            sp.Children.Add(top);

            sp.Children.Add(new TextBlock
            {
                Text = desc, FontFamily = UiFactory.MainFont, FontSize = 11, Foreground = AppMeta.Brush(Theme.InkSecondary),
                TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 3, 0, 6)
            });

            var slider = new Slider
            {
                Minimum = min, Maximum = max, Value = cur,
                TickFrequency = step, SmallChange = step, LargeChange = step * 2,
                IsSnapToTickEnabled = true
            };
            slider.ValueChanged += (s, e) =>
            {
                int v = (int)Math.Round(slider.Value);
                valText.Text = v + suffix;
            };
            slider.PreviewMouseLeftButtonUp += (s, e) =>
            {
                if (_updatingSliders) return;
                onChanged((int)Math.Round(slider.Value));
            };
            slider.LostMouseCapture += (s, e) =>
            {
                if (_updatingSliders) return;
                onChanged((int)Math.Round(slider.Value));
            };
            slider.KeyUp += (s, e) =>
            {
                if (_updatingSliders) return;
                onChanged((int)Math.Round(slider.Value));
            };
            sp.Children.Add(slider);
            card.Child = sp;
            return card;
        }

        private UIElement BuildBabyCaregiverPage()
        {
            var g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(250) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(14) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            // Left column: Household babies/toddlers list
            var leftDock = new DockPanel();
            var lh = new DockPanel { Margin = new Thickness(0, 0, 0, 9) };
            var addBabyBtn = UiFactory.MakeButton("＋ 手动添加", Theme.TonalBg, Theme.TonalFg, true, 10, 4, null, null, 16, 12);
            addBabyBtn.FontSize = 11.5;
            addBabyBtn.Click += (s, e) => AddManualBaby();
            DockPanel.SetDock(addBabyBtn, Dock.Right);
            lh.Children.Add(addBabyBtn);
            lh.Children.Add(new TextBlock
            {
                Text = "家庭婴幼儿", FontFamily = UiFactory.MainFont, FontSize = 13.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center
            });
            DockPanel.SetDock(lh, Dock.Top);
            leftDock.Children.Add(lh);

            _babyListPanel = new StackPanel { Margin = new Thickness(8) };
            leftDock.Children.Add(new Border
            {
                Background = AppMeta.Brush(Theme.GlassWell),
                CornerRadius = new CornerRadius(14),
                Child = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _babyListPanel }
            });
            Grid.SetColumn(leftDock, 0);
            g.Children.Add(leftDock);

            // Right column: Selected baby's priority order + available caregivers picker
            var rightGrid = new Grid();
            rightGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            rightGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            rightGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(12) });
            rightGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });

            var rHdr = new DockPanel { Margin = new Thickness(0, 0, 0, 9) };
            var rightBtns = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            var addCgBtn = UiFactory.MakeButton("＋ 手动添加照顾者", Theme.TonalBg, Theme.TonalFg, true, 10, 4, null, null, 16, 12);
            addCgBtn.FontSize = 11.5;
            addCgBtn.Margin = new Thickness(0, 0, 6, 0);
            addCgBtn.Click += (s, e) => AddManualCaregiver();
            _resetPrioBtn = UiFactory.MakeButton("恢复默认", Theme.GlassGhostBtn, Theme.InkSecondary, false, 10, 4, null, null, 16, 12);
            _resetPrioBtn.FontSize = 11.5;
            _resetPrioBtn.Click += (s, e) => ResetSelectedBabyPriority();
            rightBtns.Children.Add(addCgBtn);
            rightBtns.Children.Add(_resetPrioBtn);
            DockPanel.SetDock(rightBtns, Dock.Right);
            rHdr.Children.Add(rightBtns);

            var rTitleSp = new StackPanel();
            _selBabyHeader = new TextBlock
            {
                Text = "请在左侧选择一位婴幼儿", FontFamily = UiFactory.MainFont, FontSize = 13.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary)
            };
            _selBabyHint = new TextBlock
            {
                Text = "未自定义优先级时，默认按「父母 > 亲属/照护者 > 其他家庭成员」自动指派。",
                FontFamily = UiFactory.MainFont, FontSize = 11, Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 2, 0, 0)
            };
            rTitleSp.Children.Add(_selBabyHeader);
            rTitleSp.Children.Add(_selBabyHint);
            rHdr.Children.Add(rTitleSp);
            Grid.SetRow(rHdr, 0);
            rightGrid.Children.Add(rHdr);

            // Priority list well
            var prioDock = new DockPanel();
            var prioLbl = new TextBlock
            {
                Text = "专属优先照顾者顺序（排在越前越优先指派，可用 ↑ ↓ 调整顺序）",
                FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(2, 0, 0, 5)
            };
            DockPanel.SetDock(prioLbl, Dock.Top);
            prioDock.Children.Add(prioLbl);
            _priorityListPanel = new StackPanel { Margin = new Thickness(8) };
            prioDock.Children.Add(new Border
            {
                Background = AppMeta.Brush(Theme.GlassWell),
                CornerRadius = new CornerRadius(14),
                Child = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _priorityListPanel }
            });
            Grid.SetRow(prioDock, 1);
            rightGrid.Children.Add(prioDock);

            // Live caregivers picker well
            var pickDock = new DockPanel();
            var pickLbl = new TextBlock
            {
                Text = "游戏内可指派的家庭成员（青少年及以上，一键加入/移出优先列表）",
                FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(2, 0, 0, 5)
            };
            DockPanel.SetDock(pickLbl, Dock.Top);
            pickDock.Children.Add(pickLbl);
            _caregiverPickerPanel = new StackPanel { Margin = new Thickness(8) };
            pickDock.Children.Add(new Border
            {
                Background = AppMeta.Brush(Theme.GlassWell),
                CornerRadius = new CornerRadius(14),
                Child = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _caregiverPickerPanel }
            });
            Grid.SetRow(pickDock, 3);
            rightGrid.Children.Add(pickDock);

            Grid.SetColumn(rightGrid, 2);
            g.Children.Add(rightGrid);
            return g;
        }

        private class BabyEntry
        {
            public string Key;
            public long? Id;
            public string Name;
            public string AgeCn;
        }

        private List<BabyEntry> GatherBabies()
        {
            var outList = new List<BabyEntry>();
            var seenKeys = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var seenNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            foreach (var o in JsonHelper.EnsureList(_live, "sims"))
            {
                var s = o as Dictionary<string, object>;
                if (s == null) continue;
                string rawAge = JsonHelper.GetStr(s, "age", "").Trim().ToLowerInvariant().Replace("_", "").Replace(" ", "");
                if (rawAge != "infant" && rawAge != "toddler") continue;
                if (!JsonHelper.GetBool(s, "in_household", true)) continue;
                long? sid = JsonHelper.GetLongNullable(s, "id");
                string name = JsonHelper.GetStr(s, "name", "?");
                string key = sid.HasValue ? sid.Value.ToString() : TimeDaysHelper.NormName(name);
                if (seenKeys.Add(key))
                {
                    seenNames.Add(TimeDaysHelper.NormName(name));
                    outList.Add(new BabyEntry
                    {
                        Key = key,
                        Id = sid,
                        Name = name,
                        AgeCn = rawAge == "infant" ? "婴儿" : "幼儿"
                    });
                }
            }

            var savedMap = JsonHelper.EnsureDict(_cfg, "baby_caregivers");
            foreach (var kv in savedMap)
            {
                var d = kv.Value as Dictionary<string, object>;
                if (d == null) continue;
                string bname = JsonHelper.GetStr(d, "baby_name", kv.Key);
                if (seenKeys.Contains(kv.Key) || seenNames.Contains(TimeDaysHelper.NormName(bname)))
                    continue;
                seenKeys.Add(kv.Key);
                long parsedId;
                outList.Add(new BabyEntry
                {
                    Key = kv.Key,
                    Id = long.TryParse(kv.Key, out parsedId) ? (long?)parsedId : null,
                    Name = bname,
                    AgeCn = "已保存"
                });
            }
            return outList;
        }

        private Dictionary<string, object> EnsureBabyEntry(BabyEntry baby)
        {
            var map = JsonHelper.EnsureDict(_cfg, "baby_caregivers");
            Dictionary<string, object> entry = null;
            if (map.ContainsKey(baby.Key))
                entry = map[baby.Key] as Dictionary<string, object>;
            if (entry == null)
            {
                // Migrate name-keyed entry to ID key if live Sim appeared
                string norm = TimeDaysHelper.NormName(baby.Name);
                string matchKey = null;
                foreach (var kv in map)
                {
                    var d = kv.Value as Dictionary<string, object>;
                    if (d != null && TimeDaysHelper.NormName(JsonHelper.GetStr(d, "baby_name", kv.Key)) == norm)
                    {
                        matchKey = kv.Key;
                        entry = d;
                        break;
                    }
                }
                if (entry != null && matchKey != null && matchKey != baby.Key)
                {
                    map.Remove(matchKey);
                    map[baby.Key] = entry;
                }
            }
            if (entry == null)
            {
                entry = new Dictionary<string, object>
                {
                    { "baby_name", baby.Name },
                    { "caregivers", new List<object>() }
                };
                map[baby.Key] = entry;
            }
            else
            {
                entry["baby_name"] = baby.Name;
                JsonHelper.EnsureList(entry, "caregivers");
            }
            return entry;
        }

        private List<object> GetCaregiversFor(BabyEntry baby)
        {
            var map = JsonHelper.EnsureDict(_cfg, "baby_caregivers");
            Dictionary<string, object> entry = map.ContainsKey(baby.Key) ? map[baby.Key] as Dictionary<string, object> : null;
            if (entry == null)
            {
                string norm = TimeDaysHelper.NormName(baby.Name);
                foreach (var kv in map)
                {
                    var d = kv.Value as Dictionary<string, object>;
                    if (d != null && TimeDaysHelper.NormName(JsonHelper.GetStr(d, "baby_name", kv.Key)) == norm)
                    {
                        entry = d;
                        break;
                    }
                }
            }
            return entry != null ? JsonHelper.EnsureList(entry, "caregivers") : new List<object>();
        }

        private void RenderBabyCaregiverPage()
        {
            if (_babyListPanel == null) return;
            _babyListPanel.Children.Clear();
            _priorityListPanel.Children.Clear();
            _caregiverPickerPanel.Children.Clear();

            var babies = GatherBabies();
            if (babies.Count == 0)
            {
                _selectedBabyKey = null;
                _babyListPanel.Children.Add(new TextBlock
                {
                    Text = "当前家庭暂无婴儿或幼儿。\n进入游戏生活模式后会自动显示，\n也可点上方「＋ 手动添加」。",
                    TextAlignment = TextAlignment.Center, FontFamily = UiFactory.MainFont, FontSize = 11.5,
                    Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(0, 26, 0, 0), TextWrapping = TextWrapping.Wrap
                });
                _selBabyHeader.Text = "暂无选中的婴幼儿";
                _resetPrioBtn.IsEnabled = false;
                return;
            }

            BabyEntry selected = babies.FirstOrDefault(b => b.Key == _selectedBabyKey) ?? babies[0];
            _selectedBabyKey = selected.Key;
            _resetPrioBtn.IsEnabled = true;

            foreach (var b in babies)
            {
                bool isSel = b.Key == selected.Key;
                int cgCount = GetCaregiversFor(b).Count;
                var card = new Border
                {
                    Background = AppMeta.Brush(isSel ? Theme.NavActiveBg : Theme.GlassSubCard),
                    CornerRadius = new CornerRadius(13),
                    Padding = new Thickness(12, 9, 12, 9),
                    Margin = new Thickness(0, 0, 0, 7),
                    Cursor = Cursors.Hand
                };
                var sp = new StackPanel();
                var topRow = new DockPanel();
                var agePill = new Border
                {
                    Background = AppMeta.Brush(Theme.TonalBg),
                    CornerRadius = new CornerRadius(9),
                    Padding = new Thickness(7, 1.5, 7, 1.5),
                    Child = new TextBlock { Text = b.AgeCn, FontFamily = UiFactory.MainFont, FontSize = 10, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.TonalFg) }
                };
                DockPanel.SetDock(agePill, Dock.Right);
                topRow.Children.Add(agePill);
                topRow.Children.Add(new TextBlock
                {
                    Text = b.Name, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold,
                    Foreground = AppMeta.Brush(isSel ? Theme.PrimaryDark : Theme.InkPrimary), TextTrimming = TextTrimming.CharacterEllipsis
                });
                sp.Children.Add(topRow);
                sp.Children.Add(new TextBlock
                {
                    Text = cgCount > 0 ? string.Format("已设 {0} 位优先照顾者", cgCount) : "默认（父母 > 亲属 > 其他）",
                    FontFamily = UiFactory.MainFont, FontSize = 10.5, Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 3, 0, 0)
                });
                card.Child = sp;
                string capKey = b.Key;
                card.MouseLeftButtonUp += (s, e) => { _selectedBabyKey = capKey; RenderBabyCaregiverPage(); };
                _babyListPanel.Children.Add(card);
            }

            _selBabyHeader.Text = string.Format("「{0}」({1}) 的照顾者优先级", selected.Name, selected.AgeCn);
            var curCgs = GetCaregiversFor(selected);

            if (curCgs.Count == 0)
            {
                _priorityListPanel.Children.Add(new TextBlock
                {
                    Text = "尚未自定义照顾者顺序。\n当前自动按「父母 > 亲属/照护者 > 其他家庭成员」指派；\n点击下方家庭成员即可指定专属优先照顾者。",
                    TextAlignment = TextAlignment.Center, FontFamily = UiFactory.MainFont, FontSize = 11.5,
                    Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(0, 18, 0, 0), TextWrapping = TextWrapping.Wrap
                });
            }
            else
            {
                for (int i = 0; i < curCgs.Count; i++)
                {
                    var d = curCgs[i] as Dictionary<string, object>;
                    string cname = d != null ? JsonHelper.GetStr(d, "name", "?") : (curCgs[i] != null ? curCgs[i].ToString() : "?");
                    int idx = i;
                    var row = new Border
                    {
                        Background = AppMeta.Brush(Theme.GlassSubCard),
                        CornerRadius = new CornerRadius(11),
                        Padding = new Thickness(11, 8, 11, 8),
                        Margin = new Thickness(0, 0, 0, 6)
                    };
                    var dock = new DockPanel();
                    var btns = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                    if (i > 0)
                    {
                        var up = UiFactory.MakeButton("↑", Theme.GlassGhostBtn, Theme.InkSecondary, false, 8, 3.5, null, null, 16, 10);
                        up.Margin = new Thickness(0, 0, 4, 0);
                        up.Click += (s, e) => MoveCaregiver(selected, idx, -1);
                        btns.Children.Add(up);
                    }
                    if (i < curCgs.Count - 1)
                    {
                        var dn = UiFactory.MakeButton("↓", Theme.GlassGhostBtn, Theme.InkSecondary, false, 8, 3.5, null, null, 16, 10);
                        dn.Margin = new Thickness(0, 0, 4, 0);
                        dn.Click += (s, e) => MoveCaregiver(selected, idx, 1);
                        btns.Children.Add(dn);
                    }
                    var rm = UiFactory.MakeButton("移出", Theme.DangerBg, Theme.DangerFg, false, 9, 3.5, null, null, 16, 10);
                    rm.Click += (s, e) => RemoveCaregiverAt(selected, idx);
                    btns.Children.Add(rm);
                    DockPanel.SetDock(btns, Dock.Right);
                    dock.Children.Add(btns);

                    var left = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                    left.Children.Add(new Border
                    {
                        Background = AppMeta.Brush(i == 0 ? Theme.Primary : Theme.TonalBg),
                        CornerRadius = new CornerRadius(9),
                        Padding = new Thickness(8, 2, 8, 2),
                        Margin = new Thickness(0, 0, 9, 0),
                        Child = new TextBlock
                        {
                            Text = string.Format("第 {0} 优先", i + 1), FontFamily = UiFactory.MainFont, FontSize = 10.5,
                            FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(i == 0 ? "#FFFFFF" : Theme.TonalFg)
                        }
                    });
                    left.Children.Add(new TextBlock
                    {
                        Text = cname, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold,
                        Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center
                    });
                    dock.Children.Add(left);
                    row.Child = dock;
                    _priorityListPanel.Children.Add(row);
                }
            }

            // Build lookup for currently prioritized caregivers
            var rankById = new Dictionary<long, int>();
            var rankByName = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            for (int i = 0; i < curCgs.Count; i++)
            {
                var d = curCgs[i] as Dictionary<string, object>;
                if (d == null) continue;
                var cid = JsonHelper.GetLongNullable(d, "id");
                if (cid.HasValue && !rankById.ContainsKey(cid.Value)) rankById[cid.Value] = i;
                string cn = TimeDaysHelper.NormName(JsonHelper.GetStr(d, "name"));
                if (!string.IsNullOrEmpty(cn) && !rankByName.ContainsKey(cn)) rankByName[cn] = i;
            }

            int shownHelpers = 0;
            foreach (var o in JsonHelper.EnsureList(_live, "sims"))
            {
                var s = o as Dictionary<string, object>;
                if (s == null) continue;
                string rawAge = JsonHelper.GetStr(s, "age", "").Trim().ToLowerInvariant().Replace("_", "").Replace(" ", "");
                if (rawAge != "teen" && rawAge != "youngadult" && rawAge != "adult" && rawAge != "elder")
                    continue;
                if (!JsonHelper.GetBool(s, "in_household", true)) continue;
                shownHelpers++;

                long? sid = JsonHelper.GetLongNullable(s, "id");
                string sname = JsonHelper.GetStr(s, "name", "?");
                string norm = TimeDaysHelper.NormName(sname);
                int rank = -1;
                if (sid.HasValue && rankById.ContainsKey(sid.Value)) rank = rankById[sid.Value];
                else if (rankByName.ContainsKey(norm)) rank = rankByName[norm];

                string ageCn = rawAge == "teen" ? "青少年" : (rawAge == "youngadult" ? "青年" : (rawAge == "adult" ? "成年" : "老年"));
                var row = new Border
                {
                    Background = AppMeta.Brush(Theme.GlassSubCard),
                    CornerRadius = new CornerRadius(11),
                    Padding = new Thickness(11, 8, 11, 8),
                    Margin = new Thickness(0, 0, 0, 6)
                };
                var dock = new DockPanel();
                var btn = rank >= 0
                    ? UiFactory.MakeButton(string.Format("✓ 第 {0} 优先", rank + 1), Theme.SuccessBg, Theme.SuccessFg, true, 10, 3.5, null, null, 16, 11)
                    : UiFactory.MakeButton("＋ 设为优先", Theme.Primary, "#FFFFFF", true, 11, 3.5, null, null, 16, 11);
                int capRank = rank;
                btn.Click += (se, e) =>
                {
                    if (capRank >= 0) RemoveCaregiverAt(selected, capRank);
                    else AddCaregiver(selected, sid, sname);
                };
                DockPanel.SetDock(btn, Dock.Right);
                dock.Children.Add(btn);

                var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                sp.Children.Add(new TextBlock { Text = sname, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary) });
                sp.Children.Add(new TextBlock { Text = string.Format(" [本户 · {0}]", ageCn), FontFamily = UiFactory.MainFont, FontSize = 10.5, Foreground = AppMeta.Brush(Theme.InkSecondary), VerticalAlignment = VerticalAlignment.Center });
                dock.Children.Add(sp);
                row.Child = dock;
                _caregiverPickerPanel.Children.Add(row);
            }

            if (shownHelpers == 0)
            {
                _caregiverPickerPanel.Children.Add(new TextBlock
                {
                    Text = "进入游戏生活模式后，本户青少年及以上的家庭成员会自动显示在这里。",
                    TextAlignment = TextAlignment.Center, FontFamily = UiFactory.MainFont, FontSize = 11.5,
                    Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(0, 20, 0, 0), TextWrapping = TextWrapping.Wrap
                });
            }
        }

        private void AddCaregiver(BabyEntry baby, long? cid, string cname)
        {
            var entry = EnsureBabyEntry(baby);
            var list = JsonHelper.EnsureList(entry, "caregivers");
            var item = new Dictionary<string, object> { { "name", cname } };
            if (cid.HasValue) item["id"] = cid.Value;
            list.Add(item);
            SaveConfig("已将 " + cname + " 加入「" + baby.Name + "」的优先照顾者");
            RenderBabyCaregiverPage();
        }

        private void MoveCaregiver(BabyEntry baby, int idx, int delta)
        {
            var entry = EnsureBabyEntry(baby);
            var list = JsonHelper.EnsureList(entry, "caregivers");
            int j = idx + delta;
            if (j < 0 || j >= list.Count) return;
            var tmp = list[idx]; list[idx] = list[j]; list[j] = tmp;
            SaveConfig("已调整照顾者优先级顺序");
            RenderBabyCaregiverPage();
        }

        private void RemoveCaregiverAt(BabyEntry baby, int idx)
        {
            var entry = EnsureBabyEntry(baby);
            var list = JsonHelper.EnsureList(entry, "caregivers");
            if (idx < 0 || idx >= list.Count) return;
            list.RemoveAt(idx);
            SaveConfig("已更新照顾者优先列表");
            RenderBabyCaregiverPage();
        }

        private void ResetSelectedBabyPriority()
        {
            var babies = GatherBabies();
            var selected = babies.FirstOrDefault(b => b.Key == _selectedBabyKey);
            if (selected == null) return;
            var map = JsonHelper.EnsureDict(_cfg, "baby_caregivers");
            map.Remove(selected.Key);
            SaveConfig("已恢复「" + selected.Name + "」的默认照顾者优先级");
            RenderBabyCaregiverPage();
        }

        private void AddManualBaby()
        {
            var dlg = new PromptDialog(_owner, "手动添加婴幼儿", "请输入婴儿或幼儿的完整姓名：");
            if (dlg.ShowDialog() != true || string.IsNullOrEmpty(dlg.ResultText)) return;
            string key = TimeDaysHelper.NormName(dlg.ResultText);
            var map = JsonHelper.EnsureDict(_cfg, "baby_caregivers");
            if (!map.ContainsKey(key))
            {
                map[key] = new Dictionary<string, object>
                {
                    { "baby_name", dlg.ResultText },
                    { "caregivers", new List<object>() }
                };
            }
            _selectedBabyKey = key;
            SaveConfig("已添加婴幼儿 " + dlg.ResultText);
            RenderBabyCaregiverPage();
        }

        private void AddManualCaregiver()
        {
            var babies = GatherBabies();
            var selected = babies.FirstOrDefault(b => b.Key == _selectedBabyKey);
            if (selected == null) return;
            var dlg = new PromptDialog(_owner, "手动添加优先照顾者", "请输入要优先照顾「" + selected.Name + "」的模拟人完整姓名：");
            if (dlg.ShowDialog() != true || string.IsNullOrEmpty(dlg.ResultText)) return;
            AddCaregiver(selected, null, dlg.ResultText);
        }

        private static TextBlock SectionTitle(string text)
        {
            return new TextBlock
            {
                Text = text, FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(3, 2, 0, 8)
            };
        }
    }
}
