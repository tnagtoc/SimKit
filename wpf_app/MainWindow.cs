using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shell;
using System.Windows.Threading;

namespace SimKitPanel
{
    public class MainWindow : Window
    {
        private readonly string _modDir;
        private readonly string _livePath;
        private readonly string _logPath;
        private readonly ModuleManager _mgr;

        private Dictionary<string, object> _live = new Dictionary<string, object>();
        private string _activePageKey = "schedules";
        private bool _pinnedTop;
        private bool _railCollapsed;

        private Border _outerBorder;
        private Border _liveBadge;
        private TextBlock _liveBadgeText;
        private TextBlock _saveBadge;
        private Button _pinBtn;

        private ColumnDefinition _railCol;
        private TextBlock _railHeaderLabel;
        private Button _railToggleBtn;
        private StackPanel _railModulesPanel;
        private Button _railStoreBtn;
        private Button _railLiveBtn;
        private ContentControl _pageHost;

        private SchedulesView _schedulesView;
        private StoreView _storeView;
        private Border _liveView;
        private StackPanel _liveCardsPanel;
        private TextBox _logBox;

        private readonly DispatcherTimer _pollTimer;

        public MainWindow(string modDir, bool smokeTest = false)
        {
            _modDir = modDir;
            _livePath = Path.Combine(_modDir, "SimKit_live.json");
            _logPath = Path.Combine(_modDir, "SimKit_log.txt");
            _mgr = new ModuleManager(_modDir);

            Title = AppMeta.WindowTitle;
            Width = 1140;
            Height = 735;
            MinWidth = 960;
            MinHeight = 620;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;

            WindowChrome.SetWindowChrome(this, new WindowChrome
            {
                CaptionHeight = 0, CornerRadius = new CornerRadius(14),
                GlassFrameThickness = new Thickness(0), ResizeBorderThickness = new Thickness(7)
            });

            var appIcon = IconStore.Get("simkit_app.png") ?? IconStore.Get("menu.png");
            if (appIcon != null) Icon = appIcon;

            _railCollapsed = JsonHelper.GetBool(_mgr.Hub, "rail_collapsed", false);

            BuildUi();
            BuildViews();
            ApplyRailState();
            RebuildRail();
            NavigateTo(_mgr.GetInstalledModules().Any(m => JsonHelper.GetStr(m, "id") == "schedules") ? "mod:schedules" : "store");
            PollLive();

            _pollTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1800) };
            _pollTimer.Tick += (s, e) => OnPollTick();
            _pollTimer.Start();

            Loaded += (s, e) =>
            {
                Topmost = true;
                Activate();
                var t = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
                t.Tick += (s2, e2) => { t.Stop(); if (!_pinnedTop) Topmost = false; };
                t.Start();

                if (!smokeTest && JsonHelper.GetBool(_mgr.Hub, "auto_update", true))
                {
                    var ut = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1200) };
                    ut.Tick += async (s3, e3) => { ut.Stop(); await RunAutoUpdateAsync(); };
                    ut.Start();
                }
            };

            KeyDown += (s, e) => { if (e.Key == Key.Escape) Close(); };
            Closed += (s, e) => Program.FocusSims4();
            StateChanged += (s, e) =>
            {
                if (WindowState == WindowState.Minimized) Program.FocusSims4();
                if (_outerBorder != null)
                {
                    bool max = WindowState == WindowState.Maximized;
                    _outerBorder.Margin = max ? new Thickness(6) : new Thickness(12);
                    _outerBorder.CornerRadius = max ? new CornerRadius(0) : new CornerRadius(14);
                }
            };
        }

        private void ShowToast(string msg)
        {
            if (_saveBadge != null) _saveBadge.Text = "✓ " + msg;
        }

        private void BuildUi()
        {
            _outerBorder = new Border
            {
                Margin = new Thickness(12), CornerRadius = new CornerRadius(14),
                Background = AppMeta.Brush("#F3F6FB"), BorderBrush = AppMeta.Brush("#D5DDEB"), BorderThickness = new Thickness(1),
                Effect = new DropShadowEffect { BlurRadius = 22, ShadowDepth = 4, Opacity = 0.22, Color = Colors.Black }
            };

            var root = new DockPanel();
            var hdr = BuildHeader();
            DockPanel.SetDock(hdr, Dock.Top);
            root.Children.Add(hdr);

            var body = new Grid { Margin = new Thickness(12, 12, 14, 14) };
            _railCol = new ColumnDefinition { Width = new GridLength(_railCollapsed ? 60 : 176) };
            body.ColumnDefinitions.Add(_railCol);
            body.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(12) });
            body.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var rail = BuildModuleRail();
            Grid.SetColumn(rail, 0);
            body.Children.Add(rail);

            _pageHost = new ContentControl();
            Grid.SetColumn(_pageHost, 2);
            body.Children.Add(_pageHost);

            root.Children.Add(body);
            _outerBorder.Child = root;
            Content = _outerBorder;
        }

        private UIElement BuildHeader()
        {
            var bar = new Border
            {
                Background = Brushes.White, CornerRadius = new CornerRadius(14, 14, 0, 0),
                BorderBrush = AppMeta.Brush("#E3EAF4"), BorderThickness = new Thickness(0, 0, 0, 1),
                Padding = new Thickness(16, 10, 12, 10)
            };
            bar.MouseLeftButtonDown += (s, e) =>
            {
                if (e.ClickCount == 2) WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
                else if (e.ButtonState == MouseButtonState.Pressed) DragMove();
            };

            var dock = new DockPanel();
            var winCtrl = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _pinBtn = UiFactory.MakeButton("置顶", "#F2F5FA", "#5F6B82", false, 9, 4);
            _pinBtn.Margin = new Thickness(0, 0, 6, 0);
            _pinBtn.Click += (s, e) => TogglePin();
            var minBtn = UiFactory.MakeButton("—", "#F2F5FA", "#5F6B82", true, 9, 4);
            minBtn.Margin = new Thickness(0, 0, 5, 0); minBtn.Click += (s, e) => WindowState = WindowState.Minimized;
            var maxBtn = UiFactory.MakeButton("□", "#F2F5FA", "#5F6B82", true, 9, 4);
            maxBtn.Margin = new Thickness(0, 0, 5, 0); maxBtn.Click += (s, e) => WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
            var clsBtn = UiFactory.MakeButton("✕", "#FDECEC", "#D94352", true, 9, 4);
            clsBtn.Click += (s, e) => Close();
            winCtrl.Children.Add(_pinBtn); winCtrl.Children.Add(minBtn); winCtrl.Children.Add(maxBtn); winCtrl.Children.Add(clsBtn);
            DockPanel.SetDock(winCtrl, Dock.Right);
            dock.Children.Add(winCtrl);

            var midRight = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            _saveBadge = new TextBlock { Text = "", FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush("#1F9D68"), VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 10, 0) };
            midRight.Children.Add(_saveBadge);

            _liveBadgeText = new TextBlock { Text = "⚪ 等待游戏连接", FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush("#5F6B82") };
            _liveBadge = new Border { Background = AppMeta.Brush("#EFF3F9"), CornerRadius = new CornerRadius(12), Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(0, 0, 10, 0), Child = _liveBadgeText };
            midRight.Children.Add(_liveBadge);

            var setBtn = UiFactory.MakeButton("全局设置", "#EFF3F9", "#2D3648", false, 11, 5);
            setBtn.Click += (s, e) => OpenGlobalSettings();
            midRight.Children.Add(setBtn);
            DockPanel.SetDock(midRight, Dock.Right);
            dock.Children.Add(midRight);

            var brand = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            var logo = IconStore.Get("simkit_app.png") ?? IconStore.Get("menu.png");
            if (logo != null) brand.Children.Add(new Image { Source = logo, Width = 30, Height = 30, Margin = new Thickness(0, 0, 10, 0) });
            brand.Children.Add(new TextBlock { Text = "SimKit", FontFamily = UiFactory.MainFont, FontSize = 16.5, FontWeight = FontWeights.Bold, Foreground = AppMeta.Brush("#1E2433"), VerticalAlignment = VerticalAlignment.Center });
            brand.Children.Add(new TextBlock { Text = "  模拟人生 4 模块化模组中心", FontFamily = UiFactory.MainFont, FontSize = 12, Foreground = AppMeta.Brush("#6E7B91"), VerticalAlignment = VerticalAlignment.Center });
            dock.Children.Add(brand);

            bar.Child = dock;
            return bar;
        }

        private UIElement BuildModuleRail()
        {
            var rail = new Border
            {
                Background = AppMeta.Brush("#1F2636"), CornerRadius = new CornerRadius(12), Padding = new Thickness(8, 10, 8, 10)
            };
            var dock = new DockPanel();

            // Top row: label + collapse/expand toggle button
            var topBar = new DockPanel { Margin = new Thickness(2, 0, 2, 10) };
            _railToggleBtn = UiFactory.MakeButton(_railCollapsed ? "»" : "«", "#2A3347", "#D5DDF0", true, 8, 4);
            _railToggleBtn.ToolTip = _railCollapsed ? "展开模块侧边栏" : "收起模块侧边栏";
            _railToggleBtn.Click += (s, e) => ToggleRail();
            DockPanel.SetDock(_railToggleBtn, Dock.Right);
            topBar.Children.Add(_railToggleBtn);

            _railHeaderLabel = new TextBlock
            {
                Text = "已安装模组", FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.Bold,
                Foreground = AppMeta.Brush("#8D9BB8"), VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(4, 0, 0, 0)
            };
            topBar.Children.Add(_railHeaderLabel);
            DockPanel.SetDock(topBar, Dock.Top);
            dock.Children.Add(topBar);

            var bottom = new StackPanel { Margin = new Thickness(0, 10, 0, 0) };
            bottom.Children.Add(new Border { Height = 1, Background = AppMeta.Brush("#313B52"), Margin = new Thickness(2, 0, 2, 10) });

            _railLiveBtn = UiFactory.MakeButton("实时监控", "#2A3347", "#D5DDF0", true, 8, 8);
            _railLiveBtn.HorizontalAlignment = HorizontalAlignment.Stretch;
            _railLiveBtn.Margin = new Thickness(0, 0, 0, 6);
            _railLiveBtn.ToolTip = "实时监控与日志";
            _railLiveBtn.Click += (s, e) => NavigateTo("live");

            _railStoreBtn = UiFactory.MakeButton("模块中心", "#2A3347", "#D5DDF0", true, 8, 8, null, "create.png", 16);
            _railStoreBtn.HorizontalAlignment = HorizontalAlignment.Stretch;
            _railStoreBtn.ToolTip = "模块中心 / 在线更新";
            _railStoreBtn.Click += (s, e) => NavigateTo("store");

            bottom.Children.Add(_railLiveBtn);
            bottom.Children.Add(_railStoreBtn);
            DockPanel.SetDock(bottom, Dock.Bottom);
            dock.Children.Add(bottom);

            _railModulesPanel = new StackPanel();
            dock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _railModulesPanel });

            rail.Child = dock;
            return rail;
        }

        private void ToggleRail()
        {
            _railCollapsed = !_railCollapsed;
            _mgr.Hub["rail_collapsed"] = _railCollapsed;
            _mgr.SaveHub();
            ApplyRailState();
            RebuildRail();
        }

        private void ApplyRailState()
        {
            if (_railCol != null)
                _railCol.Width = new GridLength(_railCollapsed ? 60 : 176);
            if (_railHeaderLabel != null)
                _railHeaderLabel.Visibility = _railCollapsed ? Visibility.Collapsed : Visibility.Visible;
            if (_railToggleBtn != null)
            {
                _railToggleBtn.Content = _railCollapsed ? "»" : "«";
                _railToggleBtn.ToolTip = _railCollapsed ? "展开模组侧边栏" : "收起模组侧边栏";
                _railToggleBtn.HorizontalAlignment = _railCollapsed ? HorizontalAlignment.Center : HorizontalAlignment.Right;
            }
        }

        private void BuildViews()
        {
            _schedulesView = new SchedulesView(this, _modDir, ShowToast);
            _storeView = new StoreView(this, _mgr, () => { RebuildRail(); }, ShowToast);
            _liveView = BuildLiveView();
        }

        private Border BuildLiveView()
        {
            var card = new Border { Background = Brushes.White, CornerRadius = new CornerRadius(12), BorderBrush = AppMeta.Brush("#DCE4F0"), BorderThickness = new Thickness(1), Padding = new Thickness(16, 14, 16, 14) };
            var g = new Grid();
            g.RowDefinitions.Add(new RowDefinition { Height = new GridLength(3, GridUnitType.Star) });
            g.RowDefinitions.Add(new RowDefinition { Height = new GridLength(10) });
            g.RowDefinitions.Add(new RowDefinition { Height = new GridLength(2, GridUnitType.Star) });

            var top = new DockPanel();
            var hdr = new DockPanel { Margin = new Thickness(0, 0, 0, 8) };
            var refBtn = UiFactory.MakeButton("刷新日志", "#EFF3F9", "#2D3648", false, 10, 4);
            refBtn.Click += (s, e) => RefreshLogs();
            DockPanel.SetDock(refBtn, Dock.Right);
            hdr.Children.Add(refBtn);
            hdr.Children.Add(new TextBlock { Text = "家庭模拟人实时需求与日程状态", FontFamily = UiFactory.MainFont, FontSize = 13.5, FontWeight = FontWeights.Bold, VerticalAlignment = VerticalAlignment.Center });
            DockPanel.SetDock(hdr, Dock.Top);
            top.Children.Add(hdr);

            _liveCardsPanel = new StackPanel { Margin = new Thickness(6) };
            top.Children.Add(new Border { Background = AppMeta.Brush("#F8FAFD"), BorderBrush = AppMeta.Brush("#E2E8F2"), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(10), Child = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _liveCardsPanel } });
            Grid.SetRow(top, 0);
            g.Children.Add(top);

            var bot = new DockPanel();
            var lh = new TextBlock { Text = "SimKit 运行日志（最近 80 行）", FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.Bold, Foreground = AppMeta.Brush("#5F6B82"), Margin = new Thickness(0, 0, 0, 5) };
            DockPanel.SetDock(lh, Dock.Top);
            bot.Children.Add(lh);

            _logBox = new TextBox
            {
                IsReadOnly = true, FontFamily = UiFactory.MonoFont, FontSize = 11.5,
                Background = AppMeta.Brush("#1B212E"), Foreground = AppMeta.Brush("#DCE4F4"),
                BorderThickness = new Thickness(0), Padding = new Thickness(10, 8, 10, 8),
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto
            };
            bot.Children.Add(new Border { CornerRadius = new CornerRadius(8), ClipToBounds = true, Child = _logBox });
            Grid.SetRow(bot, 2);
            g.Children.Add(bot);

            card.Child = g;
            return card;
        }

        private void RebuildRail()
        {
            _railModulesPanel.Children.Clear();
            var mods = _mgr.GetInstalledModules();
            foreach (var m in mods)
            {
                string id = JsonHelper.GetStr(m, "id");
                string name = JsonHelper.GetStr(m, "name", id);
                string icon = JsonHelper.GetStr(m, "icon", "menu.png");
                bool en = _mgr.IsModuleEnabled(id);
                string pageKey = "mod:" + id;
                bool active = _activePageKey == pageKey;

                Button btn;
                if (_railCollapsed)
                {
                    btn = UiFactory.MakeButton("", active ? "#3B6EF5" : "#2A3347", "#FFFFFF", true, 6, 8);
                    var img = IconStore.Get(icon);
                    btn.Content = img != null
                        ? (object)new Image { Source = img, Width = 22, Height = 22 }
                        : name.Substring(0, 1);
                }
                else
                {
                    btn = UiFactory.MakeButton(en ? name : name + " (停)", active ? "#3B6EF5" : "#2A3347", active ? "#FFFFFF" : (en ? "#D5DDF0" : "#7F8CA8"), true, 10, 9, null, icon, 18);
                }
                btn.HorizontalAlignment = HorizontalAlignment.Stretch;
                btn.Margin = new Thickness(0, 0, 0, 6);
                btn.ToolTip = en ? name : name + "（已停用）";
                btn.Tag = pageKey;
                btn.Click += (s, e) => NavigateTo(pageKey);
                _railModulesPanel.Children.Add(btn);
            }

            int upd = _mgr.CountAvailableUpdates();
            if (_railCollapsed)
            {
                _railLiveBtn.Content = "📡";
                _railLiveBtn.ToolTip = "实时监控与日志";
                var storeImg = IconStore.Get("create.png");
                _railStoreBtn.Content = storeImg != null
                    ? (object)new Image { Source = storeImg, Width = 20, Height = 20 }
                    : "🧩";
                _railStoreBtn.ToolTip = upd > 0 ? string.Format("模块中心（{0} 项可更新）", upd) : "模块中心 / 在线更新";
            }
            else
            {
                _railLiveBtn.Content = "实时监控与日志";
                var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                var storeImg = IconStore.Get("create.png");
                if (storeImg != null) sp.Children.Add(new Image { Source = storeImg, Width = 16, Height = 16, Margin = new Thickness(0, 0, 6, 0) });
                sp.Children.Add(new TextBlock { Text = upd > 0 ? string.Format("模块中心 ({0}更新)", upd) : "模块中心 / 更新", VerticalAlignment = VerticalAlignment.Center });
                _railStoreBtn.Content = sp;
            }
            HighlightRail();
        }

        private void HighlightRail()
        {
            foreach (var c in _railModulesPanel.Children)
            {
                var b = c as Button;
                if (b == null) continue;
                bool active = string.Equals(b.Tag as string, _activePageKey, StringComparison.Ordinal);
                b.Background = AppMeta.Brush(active ? "#3B6EF5" : "#2A3347");
                b.Foreground = AppMeta.Brush(active ? "#FFFFFF" : "#D5DDF0");
            }
            bool storeAct = _activePageKey == "store";
            _railStoreBtn.Background = AppMeta.Brush(storeAct ? "#3B6EF5" : "#2A3347");
            _railStoreBtn.Foreground = AppMeta.Brush(storeAct ? "#FFFFFF" : "#D5DDF0");

            bool liveAct = _activePageKey == "live";
            _railLiveBtn.Background = AppMeta.Brush(liveAct ? "#3B6EF5" : "#2A3347");
            _railLiveBtn.Foreground = AppMeta.Brush(liveAct ? "#FFFFFF" : "#D5DDF0");
        }

        private void NavigateTo(string key)
        {
            _activePageKey = key;
            if (key == "store")
            {
                _storeView.SetLive(_live);
                _storeView.Render();
                _pageHost.Content = _storeView;
            }
            else if (key == "live")
            {
                RenderLiveCards();
                RefreshLogs();
                _pageHost.Content = _liveView;
            }
            else if (key.StartsWith("mod:"))
            {
                string id = key.Substring(4);
                var modMeta = _mgr.GetInstalledModules().FirstOrDefault(m => JsonHelper.GetStr(m, "id") == id);
                if (modMeta == null) { NavigateTo("store"); return; }
                string uiType = JsonHelper.GetStr(modMeta, "ui_type", "schema");
                if (uiType == "builtin_schedules" || id == "schedules")
                {
                    _schedulesView.RefreshAll();
                    _pageHost.Content = _schedulesView;
                }
                else
                {
                    _pageHost.Content = new SchemaModuleView(_modDir, modMeta, ShowToast);
                }
            }
            HighlightRail();
        }

        private void TogglePin()
        {
            _pinnedTop = !_pinnedTop;
            Topmost = _pinnedTop;
            _pinBtn.Background = AppMeta.Brush(_pinnedTop ? "#DCE7FF" : "#F2F5FA");
            _pinBtn.Foreground = AppMeta.Brush(_pinnedTop ? "#2A59D9" : "#5F6B82");
            _pinBtn.Content = _pinnedTop ? "已置顶" : "置顶";
        }

        private async System.Threading.Tasks.Task RunAutoUpdateAsync()
        {
            try
            {
                var res = await _mgr.AutoUpdateAllAsync();
                if (!res.Online) return;
                if (!string.IsNullOrEmpty(res.RestartPanelExe))
                {
                    Process.Start(res.RestartPanelExe, "\"" + _modDir + "\"");
                    Application.Current.Shutdown();
                    return;
                }
                if (res.UpdatedCount > 0 && !string.IsNullOrEmpty(res.Summary))
                {
                    ShowToast(res.Summary);
                    RebuildRail();
                    if (_activePageKey == "store") _storeView.Render();
                }
                else
                {
                    RebuildRail();
                    if (_activePageKey == "store") _storeView.Render();
                }
            }
            catch { }
        }

        private void OpenGlobalSettings()
        {
            var schedSettings = JsonHelper.EnsureDict(_schedulesView.Cfg, "settings");
            string curHk = JsonHelper.GetStr(_mgr.Hub, "menu_hotkey", "ctrl+shift+m");
            string curLang = JsonHelper.GetStr(_mgr.Hub, "language", JsonHelper.GetStr(schedSettings, "language", "zh_cn"));
            bool curAutoUp = JsonHelper.GetBool(_mgr.Hub, "auto_update", true);
            var dlg = new SettingsWindow(this, schedSettings, curHk, curLang, curAutoUp);
            if (dlg.ShowDialog() == true && dlg.ResultSchedSettings != null)
            {
                foreach (var kv in dlg.ResultSchedSettings) schedSettings[kv.Key] = kv.Value;
                _schedulesView.SaveConfig("全局设置已保存并同步");
                _mgr.Hub["menu_hotkey"] = dlg.ResultHotkey;
                _mgr.Hub["language"] = dlg.ResultLanguage;
                _mgr.Hub["auto_update"] = dlg.ResultAutoUpdate;
                _mgr.SaveHub();
            }
        }

        private void OnPollTick()
        {
            // Automatically apply staged module updates as soon as Sims 4 closes!
            if (_mgr.HasPendingUpdates() && !ModuleManager.IsSims4Running())
            {
                string applied = _mgr.ApplyPendingUpdatesIfSafe();
                if (!string.IsNullOrEmpty(applied))
                {
                    ShowToast(applied);
                    RebuildRail();
                    if (_activePageKey == "store") _storeView.Render();
                }
            }
            PollLive();
        }

        private void PollLive()
        {
            try
            {
                if (File.Exists(_livePath))
                {
                    _live = JsonHelper.LoadDict(_livePath);
                    double updatedAt = JsonHelper.GetDouble(_live, "updated_at", 0);
                    double unixNow = (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalSeconds;
                    bool fresh = (unixNow - updatedAt) < 25;
                    int day = Math.Abs(JsonHelper.GetInt(_live, "sim_day", 0)) % 7;
                    string tm = JsonHelper.GetStr(_live, "sim_time", "--:--");
                    _liveBadgeText.Text = (fresh ? "🟢 游戏中 · " : "⚪ 上次同步 · ") + AppMeta.DayCn[day] + " " + tm;
                    _liveBadgeText.Foreground = AppMeta.Brush(fresh ? "#1F9D68" : "#6E7B91");
                    _liveBadge.Background = AppMeta.Brush(fresh ? "#E6F7EF" : "#EFF3F9");

                    _schedulesView.UpdateLive(_live);
                    _storeView.SetLive(_live);
                    if (_activePageKey == "live") RenderLiveCards();
                }
            }
            catch { }
        }

        private void RenderLiveCards()
        {
            _liveCardsPanel.Children.Clear();
            var sims = JsonHelper.EnsureList(_live, "sims");
            if (sims.Count == 0)
            {
                _liveCardsPanel.Children.Add(new TextBlock { Text = "等待模拟人生 4 进入生活模式...", FontFamily = UiFactory.MainFont, FontSize = 12.5, Foreground = AppMeta.Brush("#7B879D"), HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 26, 0, 0) });
                return;
            }
            foreach (var o in sims)
            {
                var s = o as Dictionary<string, object>;
                if (s == null) continue;
                var card = new Border { Background = Brushes.White, BorderBrush = AppMeta.Brush("#E2E8F2"), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(9), Padding = new Thickness(12, 9, 12, 9), Margin = new Thickness(0, 0, 0, 6) };
                var sp = new StackPanel();
                var top = new DockPanel();
                string task = JsonHelper.GetStr(s, "task");
                string status = JsonHelper.GetStr(s, "status", "free");
                string note = JsonHelper.GetStr(s, "note");
                string statusZh = AppMeta.StatusCn.ContainsKey(status) ? AppMeta.StatusCn[status] : status;
                string noteZh = AppMeta.NoteCn.ContainsKey(note) ? AppMeta.NoteCn[note] : note;
                string rightText = statusZh, rightCol = "#6E7B91";
                if (!string.IsNullOrEmpty(task))
                {
                    var tm = AppMeta.GetTask(task);
                    string modeZh = JsonHelper.GetStr(s, "mode") == "require" ? "强制" : "建议";
                    rightText = string.Format("{0} ({1}) · {2}{3}", tm.Label, modeZh, statusZh, string.IsNullOrEmpty(noteZh) ? "" : " — " + noteZh);
                    rightCol = (status == "running" || status == "queued") ? "#3B6EF5" : (status == "waiting" ? "#D9822B" : "#6E7B91");
                }
                var stTb = new TextBlock { Text = rightText, FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.Bold, Foreground = AppMeta.Brush(rightCol) };
                DockPanel.SetDock(stTb, Dock.Right);
                top.Children.Add(stTb);

                var schedNames = JsonHelper.EnsureList(s, "schedules").Select(x => x.ToString()).ToList();
                var ns = new StackPanel { Orientation = Orientation.Horizontal };
                ns.Children.Add(new TextBlock { Text = JsonHelper.GetStr(s, "name", "?"), FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.Bold, Foreground = AppMeta.Brush("#1E2433") });
                ns.Children.Add(new TextBlock { Text = "  [" + (schedNames.Count > 0 ? string.Join(" / ", schedNames) : "未分配日程") + "]", FontFamily = UiFactory.MainFont, FontSize = 11, Foreground = AppMeta.Brush("#6E7B91"), VerticalAlignment = VerticalAlignment.Center });
                top.Children.Add(ns);
                sp.Children.Add(top);

                var bot = new DockPanel { Margin = new Thickness(0, 6, 0, 0) };
                string curAct = JsonHelper.GetStr(s, "current_action");
                if (!string.IsNullOrEmpty(curAct))
                {
                    var actTb = new TextBlock { Text = "动作: " + curAct, FontFamily = UiFactory.MonoFont, FontSize = 10.5, Foreground = AppMeta.Brush("#7B879D"), VerticalAlignment = VerticalAlignment.Center };
                    DockPanel.SetDock(actTb, Dock.Right);
                    bot.Children.Add(actTb);
                }
                var motives = new StackPanel { Orientation = Orientation.Horizontal };
                foreach (var mk in new[] { Tuple.Create("饥饿", "hunger"), Tuple.Create("精力", "energy"), Tuple.Create("卫生", "hygiene") })
                {
                    if (!s.ContainsKey(mk.Item2) || s[mk.Item2] == null) continue;
                    int pct = JsonHelper.GetInt(s, mk.Item2, 0);
                    string col = pct >= 60 ? "#1F9D68" : (pct >= 30 ? "#D9822B" : "#D94352");
                    motives.Children.Add(new Border { Background = AppMeta.Brush("#F2F5FA"), CornerRadius = new CornerRadius(6), Padding = new Thickness(7, 2, 7, 2), Margin = new Thickness(0, 0, 8, 0), Child = new TextBlock { Text = string.Format("{0} {1}%", mk.Item1, pct), FontFamily = UiFactory.MainFont, FontSize = 11, FontWeight = FontWeights.Bold, Foreground = AppMeta.Brush(col) } });
                }
                bot.Children.Add(motives);
                sp.Children.Add(bot);
                card.Child = sp;
                _liveCardsPanel.Children.Add(card);
            }
        }

        private void RefreshLogs()
        {
            if (_logBox == null) return;
            if (!File.Exists(_logPath)) { _logBox.Text = "(暂无日志文件)"; return; }
            try
            {
                var lines = File.ReadAllLines(_logPath, Encoding.UTF8);
                _logBox.Text = string.Join(Environment.NewLine, lines.Skip(Math.Max(0, lines.Length - 80)));
                _logBox.ScrollToEnd();
            }
            catch (Exception ex) { _logBox.Text = "读取日志失败: " + ex.Message; }
        }
    }

    public static class Program
    {
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern IntPtr FindWindow(string lpClassName, string lpWindowName);
        [DllImport("user32.dll")]
        private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
        [DllImport("user32.dll")]
        private static extern bool BringWindowToTop(IntPtr hWnd);
        [DllImport("user32.dll")]
        private static extern bool SetForegroundWindow(IntPtr hWnd);

        public static void FocusSims4()
        {
            try
            {
                foreach (string procName in new[] { "TS4_x64", "TS4_DX9_x64", "TS4" })
                {
                    foreach (var p in Process.GetProcessesByName(procName))
                    {
                        if (p.MainWindowHandle != IntPtr.Zero)
                        {
                            SetForegroundWindow(p.MainWindowHandle);
                            return;
                        }
                    }
                }
            }
            catch { }
        }

        private static string ResolveModDir(string[] args)
        {
            if (args != null)
            {
                foreach (string a in args)
                {
                    if (!string.IsNullOrEmpty(a) && !a.StartsWith("-") && Directory.Exists(a))
                        return a;
                }
            }
            string exeDir = AppDomain.CurrentDomain.BaseDirectory;
            if (File.Exists(Path.Combine(exeDir, "SimKit_Core.ts4script")) ||
                File.Exists(Path.Combine(exeDir, "SimKit_hub.json")) ||
                File.Exists(Path.Combine(exeDir, "SimKit_Schedules_config.json")))
                return exeDir;
            string docs = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
            string def = Path.Combine(docs, "Electronic Arts", "The Sims 4", "Mods", "SimKit");
            return Directory.Exists(def) ? def : exeDir;
        }

        private static void RunWaitApplyWatcher(string modDir)
        {
            bool createdNew;
            using (var mutex = new Mutex(true, "SimKit_WaitApply_Watcher_Mutex", out createdNew))
            {
                if (!createdNew) return;
                // Kernel-level zero-CPU wait until every Sims 4 process exits
                while (true)
                {
                    var procs = new List<Process>();
                    foreach (string name in new[] { "TS4_x64", "TS4_DX9_x64", "TS4" })
                    {
                        try { procs.AddRange(Process.GetProcessesByName(name)); } catch { }
                    }
                    if (procs.Count == 0) break;
                    foreach (var p in procs)
                    {
                        try { p.WaitForExit(); } catch { }
                        try { p.Dispose(); } catch { }
                    }
                    Thread.Sleep(600);
                }

                // Wait briefly for OS file handles to close, then apply pending updates automatically
                for (int attempt = 0; attempt < 8; attempt++)
                {
                    Thread.Sleep(attempt == 0 ? 900 : 1200);
                    if (ModuleManager.IsSims4Running()) return;
                    try
                    {
                        var mgr = new ModuleManager(modDir);
                        if (!mgr.HasPendingUpdates()) return;
                        string res = mgr.ApplyPendingUpdatesIfSafe();
                        if (!mgr.HasPendingUpdates()) return;
                    }
                    catch { }
                }
            }
        }

        [STAThread]
        public static void Main(string[] args)
        {
            if (args != null && args.Contains("--wait-apply"))
            {
                RunWaitApplyWatcher(ResolveModDir(args));
                return;
            }
            bool createdNew;
            using (var mutex = new Mutex(true, "SimKit_Panel_SingleInstance_Mutex", out createdNew))
            {
                if (!createdNew)
                {
                    IntPtr h = FindWindow(null, AppMeta.WindowTitle);
                    if (h != IntPtr.Zero) { ShowWindow(h, 9); BringWindowToTop(h); SetForegroundWindow(h); }
                    return;
                }
                string modDir = ResolveModDir(args);
                bool smoke = args != null && args.Contains("--smoke-test");
                var app = new Application();
                var win = new MainWindow(modDir, smoke);
                if (smoke)
                {
                    win.Loaded += (s, e) =>
                    {
                        var t = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(250) };
                        t.Tick += (s2, e2) => { t.Stop(); win.Close(); };
                        t.Start();
                    };
                }
                app.Run(win);
            }
        }
    }
}
