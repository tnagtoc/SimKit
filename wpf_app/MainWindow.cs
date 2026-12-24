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
        private BabyCareView _babyCareView;
        private MiniPanelWindow _miniPanel;
        private Button _miniBtn;
        private StoreView _storeView;
        private Border _liveView;
        private StackPanel _liveCardsPanel;
        private TextBox _logBox;

        private readonly DispatcherTimer _pollTimer;
        private readonly bool _smokeTest;
        private bool _wasMinimized;

        public MainWindow(string modDir, bool smokeTest = false)
        {
            _modDir = modDir;
            _smokeTest = smokeTest;
            _livePath = Path.Combine(_modDir, "SimKit_live.json");
            _logPath = Path.Combine(_modDir, "SimKit_log.txt");
            _mgr = new ModuleManager(_modDir);

            Title = AppMeta.WindowTitle;
            Width = 1160;
            Height = 745;
            MinWidth = 960;
            MinHeight = 620;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            GlassHelper.ConfigureWindowChrome(this, true);

            var appIcon = IconStore.Get("simkit_app.png") ?? IconStore.Get("menu.png");
            if (appIcon != null) Icon = appIcon;

            _railCollapsed = JsonHelper.GetBool(_mgr.Hub, "rail_collapsed", false);

            BuildUi();
            BuildViews();
            ApplyRailState();
            RebuildRail();
            NavigateTo(_mgr.GetInstalledModules().Any(m => JsonHelper.GetStr(m, "id") == "schedules") ? "mod:schedules" : "store");
            PollLive();

            SourceInitialized += (s, e) =>
            {
                bool acrylic = GlassHelper.ApplyAcrylicBackdrop(this);
                if (_outerBorder != null)
                    _outerBorder.Background = Theme.WindowVeil(acrylic);
            };

            _pollTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1800) };
            _pollTimer.Tick += (s, e) => OnPollTick();
            _pollTimer.Start();

            Closed += (s, e) =>
            {
                if (_miniPanel != null)
                {
                    SaveMiniPosition();
                    var w = _miniPanel;
                    _miniPanel = null;
                    w.Close();
                }
            };

            Loaded += (s, e) =>
            {
                Topmost = true;
                Activate();
                if (!smokeTest && JsonHelper.GetBool(_mgr.Hub, "mini_panel_on", false))
                {
                    OpenMiniPanel();
                    RefreshMiniUi();
                }
                var t = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
                t.Tick += (s2, e2) => { t.Stop(); if (!_pinnedTop) Topmost = false; };
                t.Start();

                if (!smokeTest && JsonHelper.GetBool(_mgr.Hub, "auto_update", true))
                {
                    var ut = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1200) };
                    ut.Tick += async (s3, e3) => { ut.Stop(); await RunAutoUpdateAsync(); };
                    ut.Start();
                }

                // Load module download counts on startup so they show without clicking "检查在线更新"
                if (!smokeTest)
                {
                    var dt = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1200) };
                    dt.Tick += async (s4, e4) => { dt.Stop(); await RefreshDownloadCountsAsync(); };
                    dt.Start();
                }
            };

            KeyDown += (s, e) => { if (e.Key == Key.Escape) Close(); };
            Closed += (s, e) => Program.FocusSims4();
            StateChanged += (s, e) =>
            {
                if (WindowState == WindowState.Minimized) Program.FocusSims4();
                else if (_wasMinimized) OnReopened();
                _wasMinimized = WindowState == WindowState.Minimized;
                if (_outerBorder != null)
                {
                    bool max = WindowState == WindowState.Maximized;
                    _outerBorder.Padding = max ? new Thickness(6) : new Thickness(0);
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
                Background = Theme.WindowVeil(false)
            };

            var root = new DockPanel();
            var hdr = BuildHeader();
            DockPanel.SetDock(hdr, Dock.Top);
            root.Children.Add(hdr);

            var body = new Grid { Margin = new Thickness(14, 12, 16, 16) };
            _railCol = new ColumnDefinition { Width = new GridLength(_railCollapsed ? 64 : 184) };
            body.ColumnDefinitions.Add(_railCol);
            body.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(14) });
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
                Background = AppMeta.Brush(Theme.GlassHeader),
                Padding = new Thickness(18, 11, 14, 11)
            };
            bar.MouseLeftButtonDown += (s, e) =>
            {
                if (e.ClickCount == 2) WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
                else if (e.ButtonState == MouseButtonState.Pressed) DragMove();
            };

            var dock = new DockPanel();
            var winCtrl = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _pinBtn = UiFactory.MakeButton("置顶", Theme.GlassGhostBtn, Theme.InkSecondary, false, 11, 5, Theme.BorderSoft, null, 16, 14);
            _pinBtn.FontSize = 11.5;
            _pinBtn.Margin = new Thickness(0, 0, 6, 0);
            _pinBtn.Click += (s, e) => TogglePin();
            _miniBtn = UiFactory.MakeButton("迷你面板", Theme.GlassGhostBtn, Theme.InkSecondary, false, 11, 5, Theme.BorderSoft, null, 16, 14);
            _miniBtn.FontSize = 11.5;
            _miniBtn.Margin = new Thickness(0, 0, 6, 0);
            _miniBtn.ToolTip = "在屏幕最上层显示一个小窗口，显示模块提供的实时数值；没有可显示的内容时自动隐藏";
            _miniBtn.Click += (s, e) => ToggleMiniPanel();
            var minBtn = UiFactory.MakeButton("─", Theme.GlassGhostBtn, Theme.InkSecondary, true, 10, 5, Theme.BorderSoft, null, 16, 12);
            minBtn.FontSize = 11; minBtn.Margin = new Thickness(0, 0, 5, 0); minBtn.Click += (s, e) => WindowState = WindowState.Minimized;
            var maxBtn = UiFactory.MakeButton("▢", Theme.GlassGhostBtn, Theme.InkSecondary, false, 10, 4, Theme.BorderSoft, null, 16, 12);
            maxBtn.FontSize = 13; maxBtn.Margin = new Thickness(0, 0, 5, 0); maxBtn.Click += (s, e) => WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
            var clsBtn = UiFactory.MakeButton("✕", Theme.DangerBg, Theme.DangerFg, true, 10, 5, Theme.DangerBorder, null, 16, 12);
            clsBtn.FontSize = 11.5; clsBtn.Click += (s, e) => Close();
            winCtrl.Children.Add(_miniBtn); winCtrl.Children.Add(_pinBtn); winCtrl.Children.Add(minBtn); winCtrl.Children.Add(maxBtn); winCtrl.Children.Add(clsBtn);
            DockPanel.SetDock(winCtrl, Dock.Right);
            dock.Children.Add(winCtrl);

            var midRight = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 14, 0) };
            _saveBadge = new TextBlock { Text = "", FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.PrimaryDark), VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 10, 0) };
            midRight.Children.Add(_saveBadge);

            _liveBadgeText = new TextBlock { Text = "● 等待游戏连接", FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkSecondary) };
            _liveBadge = new Border { Background = AppMeta.Brush(Theme.GlassGhostBtn), BorderBrush = AppMeta.Brush(Theme.BorderSoft), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(14), Padding = new Thickness(11, 5, 11, 5), Margin = new Thickness(0, 0, 8, 0), Child = _liveBadgeText };
            midRight.Children.Add(_liveBadge);

            var setBtn = UiFactory.MakeButton("全局设置", Theme.TonalBg, Theme.TonalFg, true, 13, 5, Theme.TonalBorder, null, 16, 14);
            setBtn.FontSize = 12;
            setBtn.Click += (s, e) => OpenGlobalSettings();
            midRight.Children.Add(setBtn);
            DockPanel.SetDock(midRight, Dock.Right);
            dock.Children.Add(midRight);

            var brand = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            var logo = IconStore.Get("simkit_app.png") ?? IconStore.Get("menu.png");
            if (logo != null)
            {
                var logoImg = new Image { Source = logo, Width = 30, Height = 30, Margin = new Thickness(0, 0, 10, 0) };
                RenderOptions.SetBitmapScalingMode(logoImg, BitmapScalingMode.HighQuality);
                brand.Children.Add(logoImg);
            }
            brand.Children.Add(new TextBlock { Text = "SimKit", FontFamily = UiFactory.MainFont, FontSize = 16.5, FontWeight = FontWeights.Bold, Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center });
            brand.Children.Add(new Border
            {
                Background = AppMeta.Brush(Theme.TonalBg), CornerRadius = new CornerRadius(10),
                Padding = new Thickness(8, 2, 8, 2), Margin = new Thickness(10, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center,
                Child = new TextBlock { Text = "模拟人生 4 模块中心", FontFamily = UiFactory.MainFont, FontSize = 11, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.TonalFg) }
            });
            dock.Children.Add(brand);

            bar.Child = dock;
            return bar;
        }

        private UIElement BuildModuleRail()
        {
            var rail = new Border
            {
                Background = AppMeta.Brush(Theme.GlassRail),
                CornerRadius = new CornerRadius(18),
                Padding = new Thickness(10, 12, 10, 12)
            };
            var dock = new DockPanel();

            var topBar = new DockPanel { Margin = new Thickness(4, 0, 2, 12) };
            _railToggleBtn = UiFactory.MakeButton(_railCollapsed ? "»" : "«", Theme.GlassGhostBtn, Theme.InkSecondary, true, 8, 4, Theme.BorderSoft, null, 16, 10);
            _railToggleBtn.ToolTip = _railCollapsed ? "展开模块侧边栏" : "收起模块侧边栏";
            _railToggleBtn.Click += (s, e) => ToggleRail();
            DockPanel.SetDock(_railToggleBtn, Dock.Right);
            topBar.Children.Add(_railToggleBtn);

            _railHeaderLabel = new TextBlock
            {
                Text = "已安装模组", FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkMuted), VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(4, 0, 0, 0)
            };
            topBar.Children.Add(_railHeaderLabel);
            DockPanel.SetDock(topBar, Dock.Top);
            dock.Children.Add(topBar);

            var bottom = new StackPanel { Margin = new Thickness(0, 10, 0, 0) };
            bottom.Children.Add(new Border { Height = 1, Background = AppMeta.Brush("#40E5B4C9"), Margin = new Thickness(6, 0, 6, 10) });

            _railLiveBtn = UiFactory.MakeButton("实时监控", "#00FFFFFF", Theme.NavIdleFg, true, 10, 9, null, null, 16, 14);
            _railLiveBtn.HorizontalAlignment = HorizontalAlignment.Stretch;
            _railLiveBtn.Margin = new Thickness(0, 0, 0, 5);
            _railLiveBtn.ToolTip = "实时监控与日志";
            _railLiveBtn.Click += (s, e) => NavigateTo("live");

            _railStoreBtn = UiFactory.MakeButton("模块中心", "#00FFFFFF", Theme.NavIdleFg, true, 10, 9, null, "store.png", 18, 14);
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
                _railCol.Width = new GridLength(_railCollapsed ? 64 : 184);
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
            _babyCareView = new BabyCareView(this, _modDir, ShowToast);
            _storeView = new StoreView(this, _mgr, () => { RebuildRail(); }, ShowToast, extId => NavigateTo("extmod:" + extId));
            _liveView = BuildLiveView();
        }

        private Border BuildLiveView()
        {
            var card = new Border { Background = AppMeta.Brush(Theme.GlassCard), CornerRadius = new CornerRadius(18), BorderBrush = AppMeta.Brush(Theme.BorderCard), BorderThickness = new Thickness(1), Padding = new Thickness(18, 16, 18, 16) };
            var g = new Grid();
            g.RowDefinitions.Add(new RowDefinition { Height = new GridLength(3, GridUnitType.Star) });
            g.RowDefinitions.Add(new RowDefinition { Height = new GridLength(12) });
            g.RowDefinitions.Add(new RowDefinition { Height = new GridLength(2, GridUnitType.Star) });

            var top = new DockPanel();
            var hdr = new DockPanel { Margin = new Thickness(0, 0, 0, 10) };
            var refBtn = UiFactory.MakeButton("刷新日志", Theme.TonalBg, Theme.TonalFg, true, 12, 5, Theme.TonalBorder, null, 16, 14);
            refBtn.Click += (s, e) => RefreshLogs();
            DockPanel.SetDock(refBtn, Dock.Right);
            hdr.Children.Add(refBtn);
            hdr.Children.Add(new TextBlock { Text = "家庭模拟人实时需求与日程状态", FontFamily = UiFactory.MainFont, FontSize = 14.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center });
            DockPanel.SetDock(hdr, Dock.Top);
            top.Children.Add(hdr);

            _liveCardsPanel = new StackPanel { Margin = new Thickness(8) };
            top.Children.Add(new Border { Background = AppMeta.Brush(Theme.GlassWell), BorderBrush = AppMeta.Brush(Theme.BorderSoft), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(14), Child = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _liveCardsPanel } });
            Grid.SetRow(top, 0);
            g.Children.Add(top);

            var bot = new DockPanel();
            var lh = new TextBlock { Text = "SimKit 运行日志（最近 80 行）", FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(2, 0, 0, 6) };
            DockPanel.SetDock(lh, Dock.Top);
            bot.Children.Add(lh);

            _logBox = new TextBox
            {
                IsReadOnly = true, FontFamily = UiFactory.MonoFont, FontSize = 11.5,
                Background = AppMeta.Brush("#BF2D202A"), Foreground = AppMeta.Brush("#FAECF3"),
                BorderThickness = new Thickness(0), Padding = new Thickness(12, 10, 12, 10),
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto
            };
            bot.Children.Add(new Border { CornerRadius = new CornerRadius(13), ClipToBounds = true, Child = _logBox });
            Grid.SetRow(bot, 2);
            g.Children.Add(bot);

            card.Child = g;
            return card;
        }

        private void RebuildRail()
        {
            _railModulesPanel.Children.Clear();
            _schedulesView.RefreshActivities();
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
                    btn = UiFactory.MakeButton("", active ? Theme.NavActiveBg : "#00FFFFFF", active ? Theme.NavActiveFg : Theme.NavIdleFg, true, 6, 9, null, null, 16, 14);
                    var img = IconStore.Get(icon);
                    if (img != null)
                    {
                        var imgEl = new Image { Source = img, Width = 22, Height = 22 };
                        RenderOptions.SetBitmapScalingMode(imgEl, BitmapScalingMode.HighQuality);
                        btn.Content = imgEl;
                    }
                    else btn.Content = name.Substring(0, 1);
                }
                else
                {
                    btn = UiFactory.MakeButton(en ? name : name + " (停)", active ? Theme.NavActiveBg : "#00FFFFFF", active ? Theme.NavActiveFg : (en ? Theme.NavIdleFg : Theme.InkMuted), true, 12, 9, null, icon, 18, 14);
                }
                btn.HorizontalAlignment = HorizontalAlignment.Stretch;
                btn.Margin = new Thickness(0, 0, 0, 5);
                btn.ToolTip = en ? name : name + "（已停用）";
                btn.Tag = pageKey;
                btn.Click += (s, e) => NavigateTo(pageKey);
                _railModulesPanel.Children.Add(btn);
            }

            // Visually separated section for imported third-party local mods
            var importedExt = _mgr.GetImportedLocalMods();
            if (importedExt.Count > 0)
            {
                _railModulesPanel.Children.Add(new Border
                {
                    Height = 1, Background = AppMeta.Brush("#45C7A7E0"),
                    Margin = new Thickness(6, 7, 6, 7)
                });
                if (!_railCollapsed)
                {
                    _railModulesPanel.Children.Add(new TextBlock
                    {
                        Text = "已移入本地 Mod", FontFamily = UiFactory.MainFont, FontSize = 10.5, FontWeight = FontWeights.SemiBold,
                        Foreground = AppMeta.Brush(Theme.CarryFg), Margin = new Thickness(6, 0, 0, 6)
                    });
                }
                foreach (var ext in importedExt)
                {
                    string eid = JsonHelper.GetStr(ext, "id");
                    string ename = JsonHelper.GetStr(ext, "name", eid);
                    string pageKey = "extmod:" + eid;
                    bool active = _activePageKey == pageKey;

                    Button btn;
                    if (_railCollapsed)
                    {
                        btn = UiFactory.MakeButton("", active ? Theme.CarryBg : "#00FFFFFF", active ? Theme.CarryFg : Theme.NavIdleFg, true, 6, 8, null, null, 16, 14);
                        btn.Content = new Border
                        {
                            Width = 24, Height = 24, CornerRadius = new CornerRadius(8),
                            Background = AppMeta.Brush(Theme.CarryBg),
                            Child = new TextBlock
                            {
                                Text = string.IsNullOrEmpty(ename) ? "M" : ename.Substring(0, 1).ToUpperInvariant(),
                                FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.Bold,
                                Foreground = AppMeta.Brush(Theme.CarryFg),
                                HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center
                            }
                        };
                    }
                    else
                    {
                        btn = UiFactory.MakeButton(ename, active ? Theme.CarryBg : "#00FFFFFF", active ? Theme.CarryFg : Theme.NavIdleFg, true, 10, 8, null, null, 16, 14);
                        var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                        sp.Children.Add(new Border
                        {
                            Width = 20, Height = 20, CornerRadius = new CornerRadius(6),
                            Background = AppMeta.Brush(Theme.CarryBg), Margin = new Thickness(0, 0, 7, 0),
                            Child = new TextBlock
                            {
                                Text = "⚙", FontSize = 11, Foreground = AppMeta.Brush(Theme.CarryFg),
                                HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center
                            }
                        });
                        sp.Children.Add(new TextBlock
                        {
                            Text = ename, VerticalAlignment = VerticalAlignment.Center,
                            TextTrimming = TextTrimming.CharacterEllipsis, MaxWidth = 118
                        });
                        btn.Content = sp;
                    }
                    btn.HorizontalAlignment = HorizontalAlignment.Stretch;
                    btn.Margin = new Thickness(0, 0, 0, 5);
                    btn.ToolTip = ename + "（已移入的本地第三方 Mod）";
                    btn.Tag = pageKey;
                    btn.Click += (s, e) => NavigateTo(pageKey);
                    _railModulesPanel.Children.Add(btn);
                }
            }

            int upd = _mgr.CountAvailableUpdates();
            if (_railCollapsed)
            {
                var pulsePath = new System.Windows.Shapes.Path
                {
                    Data = Geometry.Parse("M 1,9 L 4.5,9 L 7,3 L 10.5,14.5 L 13.5,7 L 15.5,9 L 18,9"),
                    Stroke = AppMeta.Brush(_activePageKey == "live" ? Theme.NavActiveFg : Theme.NavIdleFg),
                    StrokeThickness = 1.8,
                    StrokeStartLineCap = PenLineCap.Round,
                    StrokeEndLineCap = PenLineCap.Round,
                    StrokeLineJoin = PenLineJoin.Round,
                    Width = 19, Height = 17, Stretch = Stretch.Uniform
                };
                _railLiveBtn.Content = pulsePath;
                _railLiveBtn.ToolTip = "实时监控与日志";
                var storeImg = IconStore.Get("store.png");
                if (storeImg != null)
                {
                    var imgEl = new Image { Source = storeImg, Width = 22, Height = 22 };
                    RenderOptions.SetBitmapScalingMode(imgEl, BitmapScalingMode.HighQuality);
                    _railStoreBtn.Content = imgEl;
                }
                else _railStoreBtn.Content = "🧩";
                _railStoreBtn.ToolTip = upd > 0 ? string.Format("模块中心（{0} 项可更新）", upd) : "模块中心 / 在线更新";
            }
            else
            {
                _railLiveBtn.Content = "实时监控与日志";
                var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                var storeImg = IconStore.Get("store.png");
                if (storeImg != null)
                {
                    var imgEl = new Image { Source = storeImg, Width = 18, Height = 18, Margin = new Thickness(0, 0, 7, 0) };
                    RenderOptions.SetBitmapScalingMode(imgEl, BitmapScalingMode.HighQuality);
                    sp.Children.Add(imgEl);
                }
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
                string tag = b.Tag as string ?? "";
                bool active = string.Equals(tag, _activePageKey, StringComparison.Ordinal);
                bool isExt = tag.StartsWith("extmod:");
                b.Background = AppMeta.Brush(active ? (isExt ? Theme.CarryBg : Theme.NavActiveBg) : "#00FFFFFF");
                b.Foreground = AppMeta.Brush(active ? (isExt ? Theme.CarryFg : Theme.NavActiveFg) : Theme.NavIdleFg);
            }
            bool storeAct = _activePageKey == "store";
            _railStoreBtn.Background = AppMeta.Brush(storeAct ? Theme.NavActiveBg : "#00FFFFFF");
            _railStoreBtn.Foreground = AppMeta.Brush(storeAct ? Theme.NavActiveFg : Theme.NavIdleFg);

            bool liveAct = _activePageKey == "live";
            _railLiveBtn.Background = AppMeta.Brush(liveAct ? Theme.NavActiveBg : "#00FFFFFF");
            _railLiveBtn.Foreground = AppMeta.Brush(liveAct ? Theme.NavActiveFg : Theme.NavIdleFg);
            var livePath = _railLiveBtn.Content as System.Windows.Shapes.Path;
            if (livePath != null)
                livePath.Stroke = AppMeta.Brush(liveAct ? Theme.NavActiveFg : Theme.NavIdleFg);
        }

        private bool IsGameLiveConnected()
        {
            if (_live == null || _live.Count == 0) return false;
            double updatedAt = JsonHelper.GetDouble(_live, "updated_at", 0);
            double unixNow = (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalSeconds;
            return (unixNow - updatedAt) < 25;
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
            else if (key.StartsWith("extmod:"))
            {
                string eid = key.Substring(7);
                var extMeta = _mgr.GetImportedLocalMods().FirstOrDefault(m => string.Equals(JsonHelper.GetStr(m, "id"), eid, StringComparison.OrdinalIgnoreCase));
                if (extMeta == null) { NavigateTo("store"); return; }
                string ename = JsonHelper.GetStr(extMeta, "name", eid);
                string epath = JsonHelper.GetStr(extMeta, "path");
                string plang = JsonHelper.GetStr(_mgr.Hub, "language", "auto");
                _pageHost.Content = new ExternalModMenuView(this, _modDir, eid, ename, epath, IsGameLiveConnected, () =>
                {
                    _mgr.RemoveLocalModFromPanel(eid);
                    ShowToast("已将「" + ename + "」移出 SimKit 面板");
                    RebuildRail();
                    NavigateTo("store");
                }, ShowToast, plang);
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
                else if (uiType == "builtin_baby_care" || id == "baby_care")
                {
                    _babyCareView.UpdateLive(_live);
                    _babyCareView.RefreshAll();
                    _pageHost.Content = _babyCareView;
                }
                else
                {
                    _pageHost.Content = new SchemaModuleView(_modDir, modMeta, ShowToast);
                }
            }
            HighlightRail();
        }

        private void ToggleMiniPanel()
        {
            if (_miniPanel != null)
            {
                SaveMiniPosition();
                var w = _miniPanel;
                _miniPanel = null;
                w.Close();
                SaveMiniState(false);
            }
            else
            {
                OpenMiniPanel();
                SaveMiniState(true);
            }
            RefreshMiniUi();
        }

        private void OpenMiniPanel()
        {
            double left = JsonHelper.GetDouble(_mgr.Hub, "mini_left", double.NaN);
            double top = JsonHelper.GetDouble(_mgr.Hub, "mini_top", double.NaN);
            if (!double.IsNaN(left) && !double.IsNaN(top))
            {
                // forget a spot that is no longer on screen (monitor removed, resolution changed)
                if (left < SystemParameters.VirtualScreenLeft - 100 || left > SystemParameters.VirtualScreenLeft + SystemParameters.VirtualScreenWidth - 60 ||
                    top < SystemParameters.VirtualScreenTop - 20 || top > SystemParameters.VirtualScreenTop + SystemParameters.VirtualScreenHeight - 40)
                { left = double.NaN; top = double.NaN; }
            }
            var mini = new MiniPanelWindow(_modDir, left, top, null, null);
            // closed by the user (its ✕ or Alt+F4); a close from here clears _miniPanel first
            mini.Closing += (s, e) => { if (_miniPanel == mini) SaveMiniPosition(); };
            mini.Closed += (s, e) =>
            {
                if (_miniPanel != mini) return;
                _miniPanel = null;
                SaveMiniState(false);
                RefreshMiniUi();
            };
            _miniPanel = mini;
            mini.Refresh();   // shows itself only when a module has something to show
        }

        private void SaveMiniState(bool on)
        {
            _mgr.Hub["mini_panel_on"] = on;
            SaveMiniPosition();
        }

        private void SaveMiniPosition()
        {
            if (_miniPanel != null)
            {
                _mgr.Hub["mini_left"] = Math.Round(_miniPanel.Left);
                _mgr.Hub["mini_top"] = Math.Round(_miniPanel.Top);
            }
            try { _mgr.SaveHub(); } catch { }
        }

        private void RefreshMiniUi()
        {
            bool on = _miniPanel != null;
            _miniBtn.Background = AppMeta.Brush(on ? Theme.TonalBg : Theme.GlassGhostBtn);
            _miniBtn.Foreground = AppMeta.Brush(on ? Theme.TonalFg : Theme.InkSecondary);
            _miniBtn.BorderBrush = AppMeta.Brush(on ? Theme.TonalBorder : Theme.BorderSoft);
            _miniBtn.Content = on ? "迷你面板：开" : "迷你面板";
        }

        private void TogglePin()
        {
            _pinnedTop = !_pinnedTop;
            Topmost = _pinnedTop;
            _pinBtn.Background = AppMeta.Brush(_pinnedTop ? Theme.TonalBg : Theme.GlassGhostBtn);
            _pinBtn.Foreground = AppMeta.Brush(_pinnedTop ? Theme.TonalFg : Theme.InkSecondary);
            _pinBtn.BorderBrush = AppMeta.Brush(_pinnedTop ? Theme.TonalBorder : Theme.BorderSoft);
            _pinBtn.Content = _pinnedTop ? "已置顶" : "置顶";
        }

        private bool _autoUpdating;
        private bool _hadPending;

        /// <summary>The panel was opened again while it was already running (minimized or behind other windows).</summary>
        private async void OnReopened()
        {
            if (_smokeTest || !JsonHelper.GetBool(_mgr.Hub, "auto_update", true)) return;
            // Not while a pop-up is open: a panel update restarts the panel.
            if (OwnedWindows.Cast<Window>().Any(w => w.IsVisible && !(w is MiniPanelWindow))) return;
            await RunAutoUpdateAsync();
        }

        private async System.Threading.Tasks.Task RunAutoUpdateAsync()
        {
            if (_autoUpdating) return;
            _autoUpdating = true;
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
            finally { _autoUpdating = false; }
        }

        private async System.Threading.Tasks.Task RefreshDownloadCountsAsync()
        {
            try
            {
                await _mgr.FetchDownloadCountsAsync();
                if (_mgr.ModuleDownloadCounts != null && _activePageKey == "store") _storeView.Render();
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
            if (Program.Reopened != null && Program.Reopened.WaitOne(0)) OnReopened();
            bool pending = _mgr.HasPendingUpdates();
            if (_hadPending && !pending)
            {
                // The background watcher replaced the files first: show the new versions here too.
                _mgr.LoadInstalled();
                RebuildRail();
                if (_activePageKey == "store") _storeView.Render();
            }
            _hadPending = pending;
            // Automatically apply staged module updates as soon as Sims 4 closes!
            if (pending && !ModuleManager.IsSims4Running())
            {
                string applied = _mgr.ApplyPendingUpdatesIfSafe();
                if (!string.IsNullOrEmpty(applied))
                {
                    ShowToast(applied);
                    _hadPending = _mgr.HasPendingUpdates();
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
                    LiveData.Current = _live;
                    double updatedAt = JsonHelper.GetDouble(_live, "updated_at", 0);
                    double unixNow = (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalSeconds;
                    bool fresh = (unixNow - updatedAt) < 25;
                    int day = Math.Abs(JsonHelper.GetInt(_live, "sim_day", 0)) % 7;
                    string tm = JsonHelper.GetStr(_live, "sim_time", "--:--");
                    _liveBadgeText.Text = (fresh ? "● 游戏中 · " : "○ 上次同步 · ") + AppMeta.DayCn[day] + " " + tm;
                    _liveBadgeText.Foreground = AppMeta.Brush(fresh ? Theme.SuccessFg : Theme.InkSecondary);
                    _liveBadge.Background = AppMeta.Brush(fresh ? Theme.SuccessBg : Theme.GlassGhostBtn);

                    _schedulesView.UpdateLive(_live);
                    _babyCareView.UpdateLive(_live);
                    var schemaView = _pageHost.Content as SchemaModuleView;
                    if (schemaView != null) schemaView.RefreshLive();
                    _storeView.SetLive(_live);
                    var extView = _pageHost.Content as ExternalModMenuView;
                    if (extView != null) extView.RefreshLiveStatus();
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
                _liveCardsPanel.Children.Add(new TextBlock { Text = "等待模拟人生 4 进入生活模式...", FontFamily = UiFactory.MainFont, FontSize = 12.5, Foreground = AppMeta.Brush(Theme.InkMuted), HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 26, 0, 0) });
                return;
            }
            foreach (var o in sims)
            {
                var s = o as Dictionary<string, object>;
                if (s == null) continue;
                var card = new Border { Background = AppMeta.Brush(Theme.GlassSubCard), BorderBrush = AppMeta.Brush(Theme.BorderSubCard), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(12), Padding = new Thickness(14, 10, 14, 10), Margin = new Thickness(0, 0, 0, 7) };
                var sp = new StackPanel();
                var top = new DockPanel();
                string task = JsonHelper.GetStr(s, "task");
                string status = JsonHelper.GetStr(s, "status", "free");
                string note = JsonHelper.GetStr(s, "note");
                string statusZh = AppMeta.StatusCn.ContainsKey(status) ? AppMeta.StatusCn[status] : status;
                string noteZh = AppMeta.NoteText(note);
                string rightText = statusZh, rightCol = Theme.InkSecondary;
                if (!string.IsNullOrEmpty(task))
                {
                    var tm = AppMeta.GetTask(task);
                    string modeZh = JsonHelper.GetStr(s, "mode") == "require" ? "强制" : "建议";
                    rightText = string.Format("{0} ({1}) · {2}{3}", tm.Label, modeZh, statusZh, string.IsNullOrEmpty(noteZh) ? "" : " — " + noteZh);
                    rightCol = (status == "running" || status == "queued") ? Theme.Primary : (status == "waiting" ? Theme.WarnFg : Theme.InkSecondary);
                }
                var stTb = new TextBlock { Text = rightText, FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(rightCol) };
                DockPanel.SetDock(stTb, Dock.Right);
                top.Children.Add(stTb);

                var schedNames = JsonHelper.EnsureList(s, "schedules").Select(x => x.ToString()).ToList();
                var ns = new StackPanel { Orientation = Orientation.Horizontal };
                ns.Children.Add(new TextBlock { Text = JsonHelper.GetStr(s, "name", "?"), FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary) });
                ns.Children.Add(new TextBlock { Text = "  [" + (schedNames.Count > 0 ? string.Join(" / ", schedNames) : "未分配日程") + "]", FontFamily = UiFactory.MainFont, FontSize = 11, Foreground = AppMeta.Brush(Theme.InkSecondary), VerticalAlignment = VerticalAlignment.Center });
                top.Children.Add(ns);
                sp.Children.Add(top);

                var bot = new DockPanel { Margin = new Thickness(0, 7, 0, 0) };
                string curAct = JsonHelper.GetStr(s, "current_action");
                if (!string.IsNullOrEmpty(curAct))
                {
                    var actTb = new TextBlock { Text = "动作: " + curAct, FontFamily = UiFactory.MonoFont, FontSize = 10.5, Foreground = AppMeta.Brush(Theme.InkMuted), VerticalAlignment = VerticalAlignment.Center };
                    DockPanel.SetDock(actTb, Dock.Right);
                    bot.Children.Add(actTb);
                }
                var motives = new StackPanel { Orientation = Orientation.Horizontal };
                foreach (var mk in new[] { Tuple.Create("饥饿", "hunger"), Tuple.Create("精力", "energy"), Tuple.Create("卫生", "hygiene") })
                {
                    if (!s.ContainsKey(mk.Item2) || s[mk.Item2] == null) continue;
                    int pct = JsonHelper.GetInt(s, mk.Item2, 0);
                    string col = pct >= 60 ? Theme.SuccessFg : (pct >= 30 ? Theme.WarnFg : Theme.DangerFg);
                    motives.Children.Add(new Border { Background = AppMeta.Brush(Theme.GlassWell), CornerRadius = new CornerRadius(10), Padding = new Thickness(9, 2.5, 9, 2.5), Margin = new Thickness(0, 0, 8, 0), Child = new TextBlock { Text = string.Format("{0} {1}%", mk.Item1, pct), FontFamily = UiFactory.MainFont, FontSize = 11, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(col) } });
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
        private const string ReopenedName = "SimKit_Panel_Reopened_Event";
        /// <summary>Set by a second start of the panel, which only brings this one to the front.</summary>
        public static EventWaitHandle Reopened;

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
                    // After a panel update the old panel is still closing when the new one starts: wait for it.
                    bool oldOneClosed;
                    try { oldOneClosed = mutex.WaitOne(3000); }
                    catch (AbandonedMutexException) { oldOneClosed = true; }
                    if (!oldOneClosed)
                    {
                        try { using (var ev = EventWaitHandle.OpenExisting(ReopenedName)) ev.Set(); } catch { }
                        return;
                    }
                }
                Reopened = new EventWaitHandle(false, EventResetMode.AutoReset, ReopenedName);
                string modDir = ResolveModDir(args);
                bool smoke = args != null && args.Contains("--smoke-test");
                string shotPath = null;
                if (args != null)
                {
                    for (int i = 0; i < args.Length - 1; i++)
                        if (args[i] == "--screenshot") shotPath = args[i + 1];
                }
                var app = new Application();
                Theme.InstallGlobalStyles(app);
                var win = new MainWindow(modDir, smoke || !string.IsNullOrEmpty(shotPath));
                if (smoke || !string.IsNullOrEmpty(shotPath))
                {
                    win.Loaded += (s, e) =>
                    {
                        var t = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(450) };
                        t.Tick += (s2, e2) =>
                        {
                            t.Stop();
                            if (!string.IsNullOrEmpty(shotPath))
                            {
                                try
                                {
                                    var rtb = new System.Windows.Media.Imaging.RenderTargetBitmap(
                                        (int)Math.Max(1, win.ActualWidth), (int)Math.Max(1, win.ActualHeight), 96, 96, PixelFormats.Pbgra32);
                                    rtb.Render(win);
                                    var enc = new System.Windows.Media.Imaging.PngBitmapEncoder();
                                    enc.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(rtb));
                                    using (var fs = File.Create(shotPath)) enc.Save(fs);
                                }
                                catch { }
                            }
                            win.Close();
                        };
                        t.Start();
                    };
                }
                app.Run(win);
            }
        }
    }
}
