using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;

namespace SimKitPanel
{
    /// <summary>
    /// Renders an imported third-party Mod's REAL settings UI natively inside SimKit's frosted-pink panel
    /// via live UiDialog / UiObjectPicker mirroring (no original in-game popup, works even while paused).
    /// Also handles pure pie-menu toggle mods with real success/failure feedback.
    /// </summary>
    public class ExternalModMenuView : DockPanel
    {
        private readonly Window _owner;
        private readonly string _simKitModDir;
        private readonly string _modId;
        private readonly string _modName;
        private readonly string _modPath;
        private readonly Func<bool> _isGameLive;
        private readonly Action _onRemovedFromPanel;
        private readonly Action<string> _onToast;
        private readonly string _panelLang;

        private LocalModInfo _modInfo;
        private string _gameLocale = "";
        private string _selectedCategory = "__all__";
        private string _searchQuery = "";

        // Outer chrome
        private TextBlock _subTitle;
        private Border _liveTipBanner;
        private TextBlock _liveTipText;

        // Mode A: menu entry list
        private DockPanel _listView;
        private TextBox _searchBox;
        private WrapPanel _catBar;
        private StackPanel _menusPanel;
        private Border _lastResultBanner;
        private TextBlock _lastResultText;

        // Mode B: live mirrored dialog view
        private DockPanel _dialogView;
        private TextBlock _dlgTitle;
        private TextBlock _dlgSub;
        private TextBox _dlgSearchBox;
        private Grid _dlgSearchHost;
        private StackPanel _dlgBody;
        private WrapPanel _dlgFooter;
        private Border _dlgNotesBanner;
        private TextBlock _dlgNotesText;

        // Active mirrored session state
        private DispatcherTimer _pollTimer;
        private string _sessionId;
        private ModMenuItem _activeMenuItem;
        private int _lastRenderedSeq = -1;
        private string _lastState = "";
        private Dictionary<string, object> _currentDialog;
        private string _dlgSearchQuery = "";
        private HashSet<int> _multiPicks = new HashSet<int>();
        private Dictionary<string, TextBox> _inputBoxes = new Dictionary<string, TextBox>();
        private bool _sending;

        public ExternalModMenuView(Window owner, string simKitModDir, string modId, string modName, string modPath,
            Func<bool> isGameLive, Action onRemovedFromPanel, Action<string> onToast, string panelLang = "auto")
        {
            _owner = owner;
            _simKitModDir = simKitModDir;
            _modId = modId;
            _modName = modName;
            _modPath = modPath;
            _isGameLive = isGameLive;
            _onRemovedFromPanel = onRemovedFromPanel;
            _onToast = onToast;
            _panelLang = panelLang ?? "auto";

            BuildUi();
            LoadFromCache();

            _pollTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(120) };
            _pollTimer.Tick += (s, e) => PollDialogState();

            Unloaded += (s, e) => CleanupSessionOnLeave();
        }

        private void BuildUi()
        {
            // Header Banner
            var banner = new Border
            {
                Background = AppMeta.Brush(Theme.GlassCard),
                CornerRadius = new CornerRadius(18),
                Padding = new Thickness(18, 12, 18, 12),
                Margin = new Thickness(0, 0, 0, 11)
            };
            var bd = new DockPanel();

            var rightBtns = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            if (!string.IsNullOrEmpty(_modPath))
            {
                var openBtn = UiFactory.MakeButton("打开目录", Theme.GlassSubCard, Theme.InkSecondary, false, 11, 5, null, null, 16, 13);
                openBtn.Margin = new Thickness(0, 0, 6, 0);
                openBtn.Click += (s, e) =>
                {
                    try
                    {
                        if (Directory.Exists(_modPath)) Process.Start("explorer.exe", _modPath);
                        else if (File.Exists(_modPath)) Process.Start("explorer.exe", "/select,\"" + _modPath + "\"");
                    }
                    catch { }
                };
                rightBtns.Children.Add(openBtn);
            }

            var removeBtn = UiFactory.MakeButton("移出面板", Theme.DangerBg, Theme.DangerFg, true, 12, 5, null, null, 16, 13);
            removeBtn.ToolTip = "仅从 SimKit 面板侧边栏移出，不会删除原 Mod 文件";
            removeBtn.Click += (s, e) =>
            {
                CleanupSessionOnLeave();
                if (_onRemovedFromPanel != null) _onRemovedFromPanel();
            };
            rightBtns.Children.Add(removeBtn);

            DockPanel.SetDock(rightBtns, Dock.Right);
            bd.Children.Add(rightBtns);

            var leftInfo = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            var r1 = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            r1.Children.Add(new TextBlock
            {
                Text = _modName, FontFamily = UiFactory.MainFont, FontSize = 15, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), TextTrimming = TextTrimming.CharacterEllipsis, MaxWidth = 420
            });
            r1.Children.Add(new Border
            {
                Background = AppMeta.Brush(Theme.CarryBg), CornerRadius = new CornerRadius(10),
                Padding = new Thickness(8, 2, 8, 2), Margin = new Thickness(9, 0, 0, 0),
                Child = new TextBlock { Text = "已移入本地 Mod", FontFamily = UiFactory.MainFont, FontSize = 10.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.CarryFg) }
            });
            leftInfo.Children.Add(r1);
            _subTitle = new TextBlock
            {
                Text = "正在读取已扫描的游戏内菜单...", FontFamily = UiFactory.MainFont, FontSize = 11.5,
                Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 3, 0, 0)
            };
            leftInfo.Children.Add(_subTitle);
            bd.Children.Add(leftInfo);
            banner.Child = bd;
            DockPanel.SetDock(banner, Dock.Top);
            Children.Add(banner);

            // Main Frosted Host
            var host = new Border
            {
                Background = AppMeta.Brush(Theme.GlassCard),
                CornerRadius = new CornerRadius(18),
                Padding = new Thickness(18, 15, 18, 15)
            };

            var hostGrid = new Grid();
            _listView = BuildListView();
            _dialogView = BuildDialogView();
            _dialogView.Visibility = Visibility.Collapsed;

            hostGrid.Children.Add(_listView);
            hostGrid.Children.Add(_dialogView);
            host.Child = hostGrid;
            Children.Add(host);
        }

        private DockPanel BuildListView()
        {
            var dock = new DockPanel();
            var topControls = new StackPanel { Margin = new Thickness(0, 0, 0, 10) };

            _liveTipText = new TextBlock
            {
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.TonalFg),
                TextWrapping = TextWrapping.Wrap
            };
            _liveTipBanner = new Border
            {
                Background = AppMeta.Brush(Theme.TonalBg), CornerRadius = new CornerRadius(12),
                Padding = new Thickness(13, 8, 13, 8), Margin = new Thickness(0, 0, 0, 9),
                Child = _liveTipText
            };
            topControls.Children.Add(_liveTipBanner);

            _lastResultText = new TextBlock
            {
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.SuccessFg),
                TextWrapping = TextWrapping.Wrap
            };
            _lastResultBanner = new Border
            {
                Background = AppMeta.Brush(Theme.SuccessBg), CornerRadius = new CornerRadius(12),
                Padding = new Thickness(13, 7, 13, 7), Margin = new Thickness(0, 0, 0, 9),
                Visibility = Visibility.Collapsed,
                Child = _lastResultText
            };
            topControls.Children.Add(_lastResultBanner);

            var searchRow = new DockPanel { Margin = new Thickness(0, 0, 0, 8) };
            var clearBtn = UiFactory.MakeButton("清空", Theme.GlassGhostBtn, Theme.InkSecondary, false, 11, 5.5, null, null, 16, 11);
            clearBtn.Margin = new Thickness(8, 0, 0, 0);
            clearBtn.Click += (s, e) => { _searchBox.Text = ""; };
            DockPanel.SetDock(clearBtn, Dock.Right);
            searchRow.Children.Add(clearBtn);

            _searchBox = new TextBox { FontFamily = UiFactory.MainFont, FontSize = 12.5 };
            var sGrid = new Grid();
            sGrid.Children.Add(_searchBox);
            var sHint = new TextBlock
            {
                Text = "搜索设置菜单或操作项...", FontFamily = UiFactory.MainFont, FontSize = 12,
                Foreground = AppMeta.Brush(Theme.InkMuted), VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(12, 0, 0, 0), IsHitTestVisible = false
            };
            _searchBox.TextChanged += (s, e) =>
            {
                _searchQuery = (_searchBox.Text ?? "").Trim();
                sHint.Visibility = string.IsNullOrEmpty(_searchBox.Text) ? Visibility.Visible : Visibility.Collapsed;
                RenderMenus();
            };
            sGrid.Children.Add(sHint);
            searchRow.Children.Add(sGrid);
            topControls.Children.Add(searchRow);

            _catBar = new WrapPanel();
            topControls.Children.Add(_catBar);

            DockPanel.SetDock(topControls, Dock.Top);
            dock.Children.Add(topControls);

            _menusPanel = new StackPanel();
            dock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _menusPanel });
            return dock;
        }

        private DockPanel BuildDialogView()
        {
            var dock = new DockPanel();

            // Top bar: Back / Close + Title
            var topBar = new DockPanel { Margin = new Thickness(0, 0, 0, 10) };

            var rightBtns = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            var backBtn = UiFactory.MakeButton("← 返回上一级", Theme.GlassSubCard, Theme.InkPrimary, true, 12, 5.5, null, null, 16, 12);
            backBtn.Margin = new Thickness(0, 0, 6, 0);
            backBtn.Click += (s, e) => SendDialogBackOrClose();
            rightBtns.Children.Add(backBtn);

            var exitBtn = UiFactory.MakeButton("关闭界面", Theme.DangerBg, Theme.DangerFg, true, 12, 5.5, null, null, 16, 12);
            exitBtn.Click += (s, e) => ForceExitSession();
            rightBtns.Children.Add(exitBtn);

            DockPanel.SetDock(rightBtns, Dock.Right);
            topBar.Children.Add(rightBtns);

            var titleStack = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            _dlgTitle = new TextBlock
            {
                Text = "正在加载设置界面...", FontFamily = UiFactory.MainFont, FontSize = 15, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), TextWrapping = TextWrapping.Wrap
            };
            _dlgSub = new TextBlock
            {
                Text = "", FontFamily = UiFactory.MainFont, FontSize = 11.5,
                Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 2, 0, 0),
                TextWrapping = TextWrapping.Wrap
            };
            titleStack.Children.Add(_dlgTitle);
            titleStack.Children.Add(_dlgSub);
            topBar.Children.Add(titleStack);

            var headerStack = new StackPanel();
            headerStack.Children.Add(topBar);

            _dlgNotesText = new TextBlock
            {
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.SuccessFg),
                TextWrapping = TextWrapping.Wrap
            };
            _dlgNotesBanner = new Border
            {
                Background = AppMeta.Brush(Theme.SuccessBg), CornerRadius = new CornerRadius(11),
                Padding = new Thickness(12, 7, 12, 7), Margin = new Thickness(0, 0, 0, 8),
                Visibility = Visibility.Collapsed,
                Child = _dlgNotesText
            };
            headerStack.Children.Add(_dlgNotesBanner);

            _dlgSearchBox = new TextBox { FontFamily = UiFactory.MainFont, FontSize = 12.5 };
            _dlgSearchHost = new Grid { Margin = new Thickness(0, 0, 0, 9), Visibility = Visibility.Collapsed };
            _dlgSearchHost.Children.Add(_dlgSearchBox);
            var dsHint = new TextBlock
            {
                Text = "在当前设置页中筛选选项...", FontFamily = UiFactory.MainFont, FontSize = 12,
                Foreground = AppMeta.Brush(Theme.InkMuted), VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(12, 0, 0, 0), IsHitTestVisible = false
            };
            _dlgSearchBox.TextChanged += (s, e) =>
            {
                _dlgSearchQuery = (_dlgSearchBox.Text ?? "").Trim();
                dsHint.Visibility = string.IsNullOrEmpty(_dlgSearchBox.Text) ? Visibility.Visible : Visibility.Collapsed;
                if (_currentDialog != null) RenderDialogBody(_currentDialog);
            };
            _dlgSearchHost.Children.Add(dsHint);
            headerStack.Children.Add(_dlgSearchHost);

            DockPanel.SetDock(headerStack, Dock.Top);
            dock.Children.Add(headerStack);

            // Footer buttons (OK / Cancel / Confirm Multi-Select)
            _dlgFooter = new WrapPanel { HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 10, 0, 0) };
            DockPanel.SetDock(_dlgFooter, Dock.Bottom);
            dock.Children.Add(_dlgFooter);

            // Scrollable body
            _dlgBody = new StackPanel();
            dock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _dlgBody });
            return dock;
        }

        public void RefreshLiveStatus()
        {
            bool live = _isGameLive != null && _isGameLive();
            if (_liveTipText != null)
            {
                _liveTipText.Text = live
                    ? "● 游戏已连接：点击下方设置入口，将直接在 SimKit 面板内打开该 Mod 的图形设置界面（游戏暂停时也可调整）。"
                    : "○ 当前游戏未开启，请在游玩并进入生活模式后调整该 Mod 的设置。";
                _liveTipBanner.Background = AppMeta.Brush(live ? Theme.SuccessBg : Theme.TonalBg);
                _liveTipText.Foreground = AppMeta.Brush(live ? Theme.SuccessFg : Theme.TonalFg);
            }
            if (!live && _sessionId != null)
            {
                ExitSessionToList("游戏连接已断开，请进入生活模式后重新打开设置。", true);
                return;
            }
            if (_sessionId == null) RenderMenus();
        }

        private void LoadFromCache()
        {
            var snap = ExternalModManager.LoadSavedScan(_simKitModDir);
            _gameLocale = snap != null ? (snap.GameLocale ?? "") : "";
            _modInfo = snap != null
                ? snap.Mods.FirstOrDefault(m => string.Equals(m.Id, _modId, StringComparison.OrdinalIgnoreCase))
                : null;
            _selectedCategory = "__all__";

            // Preload STBL catalog in background so mirrored dialogs localize instantaneously
            var langPriority = StblReader.BuildLangPriority(_gameLocale, _panelLang);
            ModStringCatalog.EnsureLoadedAsync(_simKitModDir, langPriority);

            if (_modInfo == null || _modInfo.Menus.Count == 0)
            {
                _subTitle.Text = "暂无已扫描的菜单数据（请在游戏生活模式下到「模块中心 → 本地第三方 Mod」重新扫描）";
            }
            else
            {
                _subTitle.Text = string.Format("共检测到 {0} 个可用入口 · 实时镜像游戏内设置界面，修改直接由原 Mod 保存生效", _modInfo.Menus.Count);
            }
            RefreshLiveStatus();
            RenderCategoryChips();
            RenderMenus();
        }

        private void RenderCategoryChips()
        {
            _catBar.Children.Clear();
            if (_modInfo == null || _modInfo.Menus.Count == 0) return;

            var groups = _modInfo.Menus.GroupBy(m => m.Category, StringComparer.CurrentCultureIgnoreCase)
                .OrderByDescending(g => g.Any(x => x.SettingsLike))
                .ThenByDescending(g => g.Count())
                .ThenBy(g => g.Key).ToList();
            if (groups.Count <= 1) return;

            var allBtn = UiFactory.MakeButton("全部 (" + _modInfo.Menus.Count + ")",
                _selectedCategory == "__all__" ? Theme.Primary : Theme.GlassSubCard,
                _selectedCategory == "__all__" ? "#FFFFFF" : Theme.InkSecondary, true, 10, 3.5, null, null, 16, 11);
            allBtn.FontSize = 11;
            allBtn.Margin = new Thickness(0, 0, 5, 5);
            allBtn.Click += (s, e) => { _selectedCategory = "__all__"; RenderCategoryChips(); RenderMenus(); };
            _catBar.Children.Add(allBtn);

            foreach (var grp in groups.Take(20))
            {
                string ck = grp.Key;
                bool act = string.Equals(_selectedCategory, ck, StringComparison.CurrentCultureIgnoreCase);
                var cb = UiFactory.MakeButton(string.Format("{0} ({1})", ck, grp.Count()),
                    act ? Theme.Primary : Theme.GlassSubCard, act ? "#FFFFFF" : Theme.InkSecondary, true, 10, 3.5, null, null, 16, 11);
                cb.FontSize = 11;
                cb.Margin = new Thickness(0, 0, 5, 5);
                cb.Click += (s, e) => { _selectedCategory = ck; RenderCategoryChips(); RenderMenus(); };
                _catBar.Children.Add(cb);
            }
        }

        private void RenderMenus()
        {
            if (_menusPanel == null) return;
            _menusPanel.Children.Clear();

            if (_modInfo == null || _modInfo.Menus.Count == 0)
            {
                _menusPanel.Children.Add(new TextBlock
                {
                    Text = "尚未找到该 Mod 的扫描菜单记录。\n请打开《模拟人生 4》进入生活模式后，前往「模块中心 → 本地第三方 Mod」点击扫描。",
                    TextAlignment = TextAlignment.Center, FontFamily = UiFactory.MainFont, FontSize = 12.5,
                    Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(0, 30, 0, 0)
                });
                return;
            }

            IEnumerable<ModMenuItem> q = _modInfo.Menus;
            if (_selectedCategory != "__all__")
                q = q.Where(x => string.Equals(x.Category, _selectedCategory, StringComparison.CurrentCultureIgnoreCase));
            if (!string.IsNullOrEmpty(_searchQuery))
            {
                string kw = _searchQuery.ToLowerInvariant();
                q = q.Where(x =>
                    (x.Label != null && x.Label.ToLowerInvariant().Contains(kw)) ||
                    (x.Category != null && x.Category.ToLowerInvariant().Contains(kw)));
            }

            var items = q.ToList();
            if (items.Count == 0)
            {
                _menusPanel.Children.Add(new TextBlock
                {
                    Text = "没有匹配的菜单项。",
                    FontFamily = UiFactory.MainFont, FontSize = 12.5, Foreground = AppMeta.Brush(Theme.InkMuted),
                    HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 26, 0, 0)
                });
                return;
            }

            bool live = _isGameLive != null && _isGameLive();

            foreach (var grp in items.GroupBy(x => x.Category))
            {
                _menusPanel.Children.Add(new TextBlock
                {
                    Text = grp.Key, FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                    Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(4, 6, 0, 6)
                });

                foreach (var item in grp)
                {
                    var capItem = item;
                    var card = new Border
                    {
                        Background = AppMeta.Brush(Theme.GlassSubCard),
                        CornerRadius = new CornerRadius(13),
                        Padding = new Thickness(14, 10, 14, 10),
                        Margin = new Thickness(0, 0, 0, 7)
                    };
                    var row = new DockPanel();

                    string btnText = !live ? "需进入游戏" : (item.SettingsLike ? "打开设置" : "打开 / 执行");
                    var openBtn = UiFactory.MakeButton(btnText,
                        live ? Theme.Primary : Theme.GlassWell,
                        live ? "#FFFFFF" : Theme.InkMuted, true, 13, 5.5, null, null, 16, 13);
                    openBtn.IsEnabled = live;
                    openBtn.Click += (s, e) => StartMirroredMenu(capItem);
                    DockPanel.SetDock(openBtn, Dock.Right);
                    row.Children.Add(openBtn);

                    var info = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
                    var r1 = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                    r1.Children.Add(new TextBlock
                    {
                        Text = item.Label, FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.SemiBold,
                        Foreground = AppMeta.Brush(Theme.InkPrimary), TextWrapping = TextWrapping.Wrap
                    });
                    if (item.SettingsLike)
                    {
                        r1.Children.Add(new Border
                        {
                            Background = AppMeta.Brush(Theme.SuccessBg), CornerRadius = new CornerRadius(8),
                            Padding = new Thickness(7, 1.5, 7, 1.5), Margin = new Thickness(8, 0, 0, 0),
                            Child = new TextBlock { Text = "设置菜单", FontFamily = UiFactory.MainFont, FontSize = 10, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.SuccessFg) }
                        });
                    }
                    string tgtLabel = item.TargetKind == "computer" ? "电脑" : (item.TargetKind == "mailbox" ? "邮箱" : "模拟人");
                    r1.Children.Add(new Border
                    {
                        Background = AppMeta.Brush(Theme.TonalBg), CornerRadius = new CornerRadius(8),
                        Padding = new Thickness(7, 1.5, 7, 1.5), Margin = new Thickness(6, 0, 0, 0),
                        Child = new TextBlock { Text = tgtLabel, FontFamily = UiFactory.MainFont, FontSize = 10, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.TonalFg) }
                    });
                    info.Children.Add(r1);
                    row.Children.Add(info);
                    card.Child = row;
                    _menusPanel.Children.Add(card);
                }
            }
        }

        // =====================================================================
        // Live UiDialog Mirroring Session
        // =====================================================================

        private async void StartMirroredMenu(ModMenuItem item)
        {
            if (item == null || _sending) return;
            if (_isGameLive == null || !_isGameLive())
            {
                ShowResultBanner("当前游戏未开启，请在游玩并进入生活模式后再调整设置。", true);
                return;
            }

            _sending = true;
            _activeMenuItem = item;
            _sessionId = Guid.NewGuid().ToString("N").Substring(0, 12);
            _lastRenderedSeq = -1;
            _lastState = "";
            _currentDialog = null;
            _dlgSearchQuery = "";
            _dlgSearchBox.Text = "";
            _dlgNotesBanner.Visibility = Visibility.Collapsed;
            _lastResultBanner.Visibility = Visibility.Collapsed;

            _listView.Visibility = Visibility.Collapsed;
            _dialogView.Visibility = Visibility.Visible;
            _dlgTitle.Text = item.Label;
            _dlgSub.Text = "正在连接游戏并加载该 Mod 的设置界面...";
            _dlgSearchHost.Visibility = Visibility.Collapsed;
            _dlgFooter.Children.Clear();
            ShowWaitingBody("正在等待游戏内 Mod 响应...");

            try
            {
                var langPriority = StblReader.BuildLangPriority(_gameLocale, _panelLang);
                if (!ModStringCatalog.IsLoaded)
                    await ModStringCatalog.EnsureLoadedAsync(_simKitModDir, langPriority);

                bool sent = await ModDialogBridge.SendCommandAsync(_simKitModDir, new Dictionary<string, object>
                {
                    { "action", "menu_open" },
                    { "session", _sessionId },
                    { "guid64", item.Guid64 },
                    { "target_kind", item.TargetKind ?? "auto" }
                });
                if (!sent)
                {
                    ExitSessionToList("无法向游戏发送命令，请稍后重试。", true);
                    return;
                }
                _pollTimer.Start();
            }
            catch (Exception ex)
            {
                ExitSessionToList("打开设置失败：" + ex.Message, true);
            }
            finally
            {
                _sending = false;
            }
        }

        private void ShowWaitingBody(string text)
        {
            _dlgBody.Children.Clear();
            _dlgBody.Children.Add(new TextBlock
            {
                Text = text, FontFamily = UiFactory.MainFont, FontSize = 12.5,
                Foreground = AppMeta.Brush(Theme.InkMuted), HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 34, 0, 0)
            });
        }

        private void PollDialogState()
        {
            if (string.IsNullOrEmpty(_sessionId))
            {
                _pollTimer.Stop();
                return;
            }

            var st = ModDialogBridge.ReadDialogState(_simKitModDir);
            if (st == null) return;

            string sid = JsonHelper.GetStr(st, "session_id");
            if (!string.Equals(sid, _sessionId, StringComparison.Ordinal)) return;

            string state = JsonHelper.GetStr(st, "state");
            int seq = JsonHelper.GetInt(st, "seq", 0);
            string msg = JsonHelper.GetStr(st, "message");
            var notes = ExtractNotes(st);

            if (notes.Count > 0)
            {
                _dlgNotesText.Text = string.Join(" · ", notes);
                _dlgNotesBanner.Visibility = Visibility.Visible;
            }

            if (state == "dialog")
            {
                if (seq != _lastRenderedSeq || _lastState != "dialog")
                {
                    _lastRenderedSeq = seq;
                    _lastState = state;
                    var dlg = st.ContainsKey("dialog") ? st["dialog"] as Dictionary<string, object> : null;
                    if (dlg != null)
                    {
                        _currentDialog = dlg;
                        _multiPicks.Clear();
                        _dlgSearchQuery = "";
                        _dlgSearchBox.Text = "";
                        RenderDialog(dlg);
                    }
                }
            }
            else if (state == "waiting")
            {
                if (_lastState != "waiting")
                {
                    _lastState = "waiting";
                    _dlgFooter.Children.Clear();
                    _dlgSearchHost.Visibility = Visibility.Collapsed;
                    ShowWaitingBody("正在等待原 Mod 处理并返回下一级界面...");
                }
            }
            else if (state == "done")
            {
                string extra = notes.Count > 0 ? "（" + notes[notes.Count - 1] + "）" : "";
                ExitSessionToList("✓ 设置已生效：" + (_activeMenuItem != null ? _activeMenuItem.Label : _modName) + extra, false);
            }
            else if (state == "no_dialog")
            {
                string extra = notes.Count > 0 ? " — " + notes[notes.Count - 1] : "（该项为直接执行的无弹窗操作）";
                ExitSessionToList("✓ 已执行：" + (_activeMenuItem != null ? _activeMenuItem.Label : "") + extra, false);
            }
            else if (state == "closed")
            {
                ExitSessionToList(null, false);
            }
            else if (state == "error")
            {
                string reason = msg == "invoke_failed"
                    ? "当前无法触发该入口（请确认游戏在生活模式，已选中模拟人，或地段内有对应电脑/邮箱）。"
                    : "原 Mod 执行时出现异常，请检查游戏内状态后重试。";
                ExitSessionToList("✗ " + reason, true);
            }
        }

        private List<string> ExtractNotes(Dictionary<string, object> st)
        {
            var outList = new List<string>();
            foreach (var n in JsonHelper.EnsureList(st, "notes"))
            {
                string txt = ModStringCatalog.Format(n);
                if (!string.IsNullOrWhiteSpace(txt)) outList.Add(txt);
            }
            return outList;
        }

        private void RenderDialog(Dictionary<string, object> dlg)
        {
            string title = ModStringCatalog.Format(dlg.ContainsKey("title") ? dlg["title"] : null);
            string text = ModStringCatalog.Format(dlg.ContainsKey("text") ? dlg["text"] : null);
            string kind = JsonHelper.GetStr(dlg, "kind", "message");

            _dlgTitle.Text = !string.IsNullOrEmpty(title) ? title : (_activeMenuItem != null ? _activeMenuItem.Label : _modName);
            _dlgSub.Text = kind == "picker" ? "点击下方选项进入下一级或切换设置" : (kind == "text_input" ? "输入新值后点击确定，由原 Mod 保存" : "请选择操作");

            var rows = JsonHelper.EnsureList(dlg, "rows");
            _dlgSearchHost.Visibility = (kind == "picker" && rows.Count >= 6) ? Visibility.Visible : Visibility.Collapsed;

            // Pre-populate multi-select initial selection
            if (kind == "picker")
            {
                int maxSel = JsonHelper.GetInt(dlg, "max_select", 1);
                if (maxSel != 1)
                {
                    foreach (var ro in rows)
                    {
                        var rd = ro as Dictionary<string, object>;
                        if (rd != null && JsonHelper.GetBool(rd, "selected"))
                            _multiPicks.Add(JsonHelper.GetInt(rd, "index", -1));
                    }
                }
            }

            RenderDialogBody(dlg);
            RenderDialogFooter(dlg);
        }

        private void RenderDialogBody(Dictionary<string, object> dlg)
        {
            _dlgBody.Children.Clear();
            _inputBoxes.Clear();

            string kind = JsonHelper.GetStr(dlg, "kind", "message");
            string text = ModStringCatalog.Format(dlg.ContainsKey("text") ? dlg["text"] : null);

            if (!string.IsNullOrWhiteSpace(text))
            {
                _dlgBody.Children.Add(new Border
                {
                    Background = AppMeta.Brush(Theme.TonalBg),
                    CornerRadius = new CornerRadius(12),
                    Padding = new Thickness(14, 10, 14, 10),
                    Margin = new Thickness(0, 0, 0, 10),
                    Child = new TextBlock
                    {
                        Text = text, FontFamily = UiFactory.MainFont, FontSize = 12,
                        Foreground = AppMeta.Brush(Theme.InkPrimary), TextWrapping = TextWrapping.Wrap
                    }
                });
            }

            if (kind == "picker")
            {
                int maxSel = JsonHelper.GetInt(dlg, "max_select", 1);
                bool multi = maxSel != 1;
                var rows = JsonHelper.EnsureList(dlg, "rows").OfType<Dictionary<string, object>>().ToList();
                string kw = (_dlgSearchQuery ?? "").ToLowerInvariant();
                int shown = 0;

                foreach (var rd in rows)
                {
                    int idx = JsonHelper.GetInt(rd, "index", -1);
                    string rName = ModStringCatalog.Format(rd.ContainsKey("name") ? rd["name"] : null);
                    string rDesc = ModStringCatalog.Format(rd.ContainsKey("desc") ? rd["desc"] : null);
                    bool enabled = JsonHelper.GetBool(rd, "enabled", true);
                    bool initSel = JsonHelper.GetBool(rd, "selected", false);
                    if (string.IsNullOrEmpty(rName)) rName = "选项 #" + (idx + 1);

                    if (!string.IsNullOrEmpty(kw))
                    {
                        if (!rName.ToLowerInvariant().Contains(kw) && !(rDesc ?? "").ToLowerInvariant().Contains(kw))
                            continue;
                    }
                    shown++;

                    bool isPicked = multi ? _multiPicks.Contains(idx) : initSel;
                    var card = new Border
                    {
                        Background = AppMeta.Brush(isPicked && multi ? Theme.TonalBg : Theme.GlassSubCard),
                        CornerRadius = new CornerRadius(13),
                        Padding = new Thickness(14, 10, 14, 10),
                        Margin = new Thickness(0, 0, 0, 7),
                        Opacity = enabled ? 1.0 : 0.5,
                        Cursor = enabled ? Cursors.Hand : Cursors.Arrow
                    };

                    var dp = new DockPanel();
                    if (multi)
                    {
                        var badge = new Border
                        {
                            Background = AppMeta.Brush(isPicked ? Theme.Primary : Theme.GlassWell),
                            CornerRadius = new CornerRadius(9),
                            Padding = new Thickness(9, 3, 9, 3),
                            VerticalAlignment = VerticalAlignment.Center,
                            Child = new TextBlock
                            {
                                Text = isPicked ? "✓ 已选" : "选择",
                                FontFamily = UiFactory.MainFont, FontSize = 11, FontWeight = FontWeights.SemiBold,
                                Foreground = AppMeta.Brush(isPicked ? "#FFFFFF" : Theme.InkSecondary)
                            }
                        };
                        DockPanel.SetDock(badge, Dock.Right);
                        dp.Children.Add(badge);
                    }
                    else
                    {
                        var rightStack = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                        if (initSel)
                        {
                            rightStack.Children.Add(new Border
                            {
                                Background = AppMeta.Brush(Theme.SuccessBg), CornerRadius = new CornerRadius(8),
                                Padding = new Thickness(7, 2, 7, 2), Margin = new Thickness(0, 0, 8, 0),
                                Child = new TextBlock { Text = "当前选中", FontFamily = UiFactory.MainFont, FontSize = 10, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.SuccessFg) }
                            });
                        }
                        rightStack.Children.Add(new TextBlock
                        {
                            Text = "›", FontFamily = UiFactory.MainFont, FontSize = 18, FontWeight = FontWeights.SemiBold,
                            Foreground = AppMeta.Brush(Theme.PrimaryDark), VerticalAlignment = VerticalAlignment.Center
                        });
                        DockPanel.SetDock(rightStack, Dock.Right);
                        dp.Children.Add(rightStack);
                    }

                    var txtStack = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
                    txtStack.Children.Add(new TextBlock
                    {
                        Text = rName, FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.SemiBold,
                        Foreground = AppMeta.Brush(Theme.InkPrimary), TextWrapping = TextWrapping.Wrap
                    });
                    if (!string.IsNullOrWhiteSpace(rDesc))
                    {
                        txtStack.Children.Add(new TextBlock
                        {
                            Text = rDesc, FontFamily = UiFactory.MainFont, FontSize = 11.5,
                            Foreground = AppMeta.Brush(Theme.InkSecondary), TextWrapping = TextWrapping.Wrap,
                            Margin = new Thickness(0, 3, 0, 0)
                        });
                    }
                    dp.Children.Add(txtStack);
                    card.Child = dp;

                    if (enabled)
                    {
                        int capIdx = idx;
                        card.MouseEnter += (s, e) => { card.Background = AppMeta.Brush(Theme.TonalBg); };
                        card.MouseLeave += (s, e) =>
                        {
                            bool stillPicked = multi && _multiPicks.Contains(capIdx);
                            card.Background = AppMeta.Brush(stillPicked ? Theme.TonalBg : Theme.GlassSubCard);
                        };
                        card.MouseLeftButtonUp += (s, e) =>
                        {
                            if (multi)
                            {
                                if (_multiPicks.Contains(capIdx)) _multiPicks.Remove(capIdx);
                                else
                                {
                                    if (maxSel > 0 && _multiPicks.Count >= maxSel) return;
                                    _multiPicks.Add(capIdx);
                                }
                                RenderDialogBody(dlg);
                                RenderDialogFooter(dlg);
                            }
                            else
                            {
                                SendDialogResponse(null, new List<int> { capIdx }, null);
                            }
                        };
                    }

                    _dlgBody.Children.Add(card);
                }

                if (shown == 0)
                {
                    _dlgBody.Children.Add(new TextBlock
                    {
                        Text = "没有匹配的选项。", FontFamily = UiFactory.MainFont, FontSize = 12.5,
                        Foreground = AppMeta.Brush(Theme.InkMuted), HorizontalAlignment = HorizontalAlignment.Center,
                        Margin = new Thickness(0, 24, 0, 0)
                    });
                }
            }
            else if (kind == "text_input")
            {
                var inputs = JsonHelper.EnsureList(dlg, "inputs").OfType<Dictionary<string, object>>().ToList();
                int idx = 0;
                foreach (var inp in inputs)
                {
                    string name = JsonHelper.GetStr(inp, "name", "input_" + idx);
                    string iTitle = ModStringCatalog.Format(inp.ContainsKey("title") ? inp["title"] : null);
                    string initial = ModStringCatalog.Format(inp.ContainsKey("initial") ? inp["initial"] : null);
                    string defVal = ModStringCatalog.Format(inp.ContainsKey("default") ? inp["default"] : null);

                    var card = new Border
                    {
                        Background = AppMeta.Brush(Theme.GlassSubCard),
                        CornerRadius = new CornerRadius(13),
                        Padding = new Thickness(14, 12, 14, 12),
                        Margin = new Thickness(0, 0, 0, 9)
                    };
                    var sp = new StackPanel();
                    if (!string.IsNullOrWhiteSpace(iTitle))
                    {
                        sp.Children.Add(new TextBlock
                        {
                            Text = iTitle, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold,
                            Foreground = AppMeta.Brush(Theme.InkPrimary), Margin = new Thickness(0, 0, 0, 6)
                        });
                    }
                    var tb = new TextBox
                    {
                        Text = !string.IsNullOrEmpty(initial) ? initial : defVal,
                        FontFamily = UiFactory.MainFont, FontSize = 13,
                        Padding = new Thickness(10, 7, 10, 7)
                    };
                    tb.KeyDown += (s, e) =>
                    {
                        if (e.Key == Key.Enter)
                        {
                            e.Handled = true;
                            SubmitInputs(dlg);
                        }
                    };
                    _inputBoxes[name] = tb;
                    sp.Children.Add(tb);

                    var hints = new List<string>();
                    if (inp.ContainsKey("min_value") || inp.ContainsKey("max_value"))
                    {
                        string lo = inp.ContainsKey("min_value") ? JsonHelper.GetDouble(inp, "min_value").ToString("0.##") : "-∞";
                        string hi = inp.ContainsKey("max_value") ? JsonHelper.GetDouble(inp, "max_value").ToString("0.##") : "+∞";
                        hints.Add("允许范围：" + lo + " ~ " + hi);
                    }
                    if (inp.ContainsKey("max_length"))
                        hints.Add("最多 " + JsonHelper.GetInt(inp, "max_length") + " 字");
                    if (hints.Count > 0)
                    {
                        sp.Children.Add(new TextBlock
                        {
                            Text = string.Join(" · ", hints), FontFamily = UiFactory.MainFont, FontSize = 11,
                            Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(2, 5, 0, 0)
                        });
                    }

                    card.Child = sp;
                    _dlgBody.Children.Add(card);
                    idx++;
                }
            }
        }

        private void RenderDialogFooter(Dictionary<string, object> dlg)
        {
            _dlgFooter.Children.Clear();
            string kind = JsonHelper.GetStr(dlg, "kind", "message");
            var buttons = JsonHelper.EnsureList(dlg, "buttons").OfType<Dictionary<string, object>>().ToList();

            if (kind == "picker")
            {
                int maxSel = JsonHelper.GetInt(dlg, "max_select", 1);
                int minSel = JsonHelper.GetInt(dlg, "min_select", 1);
                if (maxSel != 1)
                {
                    var okBtn = UiFactory.MakeButton(string.Format("确认选择 ({0})", _multiPicks.Count),
                        Theme.Primary, "#FFFFFF", true, 16, 7, null, null, 16, 13);
                    okBtn.IsEnabled = _multiPicks.Count >= minSel;
                    okBtn.Margin = new Thickness(8, 0, 0, 0);
                    okBtn.Click += (s, e) => SendDialogResponse(null, _multiPicks.OrderBy(x => x).ToList(), null);
                    _dlgFooter.Children.Add(okBtn);
                }
                return;
            }

            if (kind == "text_input")
            {
                foreach (var b in buttons)
                {
                    int bid = JsonHelper.GetInt(b, "id", 1);
                    string role = JsonHelper.GetStr(b, "role", "other");
                    string bText = ModStringCatalog.Format(b.ContainsKey("text") ? b["text"] : null);
                    if (string.IsNullOrEmpty(bText)) bText = role == "cancel" ? "取消" : (role == "close" ? "关闭" : "确定");
                    bool isPrimary = role == "ok";
                    var btn = UiFactory.MakeButton(bText,
                        isPrimary ? Theme.Primary : Theme.GlassSubCard,
                        isPrimary ? "#FFFFFF" : Theme.InkPrimary, true, 16, 7, null, null, 16, 13);
                    btn.Margin = new Thickness(8, 0, 0, 0);
                    int capId = bid;
                    bool capOk = isPrimary;
                    btn.Click += (s, e) =>
                    {
                        if (capOk) SubmitInputs(dlg, capId);
                        else SendDialogResponse(capId, null, null);
                    };
                    _dlgFooter.Children.Add(btn);
                }
                if (buttons.Count == 0)
                {
                    var okBtn = UiFactory.MakeButton("确定", Theme.Primary, "#FFFFFF", true, 16, 7, null, null, 16, 13);
                    okBtn.Click += (s, e) => SubmitInputs(dlg);
                    _dlgFooter.Children.Add(okBtn);
                }
                return;
            }

            // Choice / Message buttons
            foreach (var b in buttons)
            {
                int bid = JsonHelper.GetInt(b, "id", 1);
                string role = JsonHelper.GetStr(b, "role", "other");
                string bText = ModStringCatalog.Format(b.ContainsKey("text") ? b["text"] : null);
                if (string.IsNullOrEmpty(bText)) bText = role == "cancel" ? "取消" : (role == "close" ? "关闭" : "确定");
                bool isPrimary = role == "ok" || (buttons.Count == 1);
                var btn = UiFactory.MakeButton(bText,
                    isPrimary ? Theme.Primary : Theme.GlassSubCard,
                    isPrimary ? "#FFFFFF" : Theme.InkPrimary, true, 16, 7, null, null, 16, 13);
                btn.Margin = new Thickness(8, 6, 0, 0);
                int capId = bid;
                btn.Click += (s, e) => SendDialogResponse(capId, null, null);
                _dlgFooter.Children.Add(btn);
            }
        }

        private void SubmitInputs(Dictionary<string, object> dlg, int? btnId = null)
        {
            var vals = new Dictionary<string, object>();
            foreach (var kv in _inputBoxes)
                vals[kv.Key] = kv.Value.Text ?? "";
            SendDialogResponse(btnId, null, vals);
        }

        private async void SendDialogResponse(int? button, List<int> picks, Dictionary<string, object> inputs)
        {
            if (string.IsNullOrEmpty(_sessionId) || _sending) return;
            _sending = true;
            try
            {
                var cmd = new Dictionary<string, object>
                {
                    { "action", "dialog_respond" },
                    { "session", _sessionId },
                    { "seq", _lastRenderedSeq }
                };
                if (button.HasValue) cmd["button"] = button.Value;
                if (picks != null) cmd["picks"] = picks.Cast<object>().ToList();
                if (inputs != null) cmd["inputs"] = inputs;

                _dlgFooter.Children.Clear();
                _dlgSearchHost.Visibility = Visibility.Collapsed;
                ShowWaitingBody("正在同步选择到游戏...");
                await ModDialogBridge.SendCommandAsync(_simKitModDir, cmd);
            }
            finally
            {
                _sending = false;
            }
        }

        private async void SendDialogBackOrClose()
        {
            if (string.IsNullOrEmpty(_sessionId) || _sending) return;
            _sending = true;
            try
            {
                _dlgFooter.Children.Clear();
                _dlgSearchHost.Visibility = Visibility.Collapsed;
                ShowWaitingBody("正在返回...");
                await ModDialogBridge.SendCommandAsync(_simKitModDir, new Dictionary<string, object>
                {
                    { "action", "dialog_close" },
                    { "session", _sessionId }
                });
            }
            finally
            {
                _sending = false;
            }
        }

        private async void ForceExitSession()
        {
            string sid = _sessionId;
            ExitSessionToList(null, false);
            if (!string.IsNullOrEmpty(sid))
            {
                await ModDialogBridge.SendCommandAsync(_simKitModDir, new Dictionary<string, object>
                {
                    { "action", "dialog_close" },
                    { "session", sid }
                });
            }
        }

        private void CleanupSessionOnLeave()
        {
            _pollTimer.Stop();
            string sid = _sessionId;
            _sessionId = null;
            if (!string.IsNullOrEmpty(sid))
            {
                ModDialogBridge.SendCommandAsync(_simKitModDir, new Dictionary<string, object>
                {
                    { "action", "dialog_close" },
                    { "session", sid }
                }, 500);
            }
        }

        private void ExitSessionToList(string resultMessage, bool isError)
        {
            _pollTimer.Stop();
            _sessionId = null;
            _currentDialog = null;
            _lastRenderedSeq = -1;
            _lastState = "";
            _dialogView.Visibility = Visibility.Collapsed;
            _listView.Visibility = Visibility.Visible;

            if (!string.IsNullOrEmpty(resultMessage))
            {
                ShowResultBanner(resultMessage, isError);
                if (_onToast != null) _onToast(resultMessage);
            }
            RenderMenus();
        }

        private void ShowResultBanner(string msg, bool isError)
        {
            _lastResultText.Text = msg;
            _lastResultBanner.Background = AppMeta.Brush(isError ? Theme.DangerBg : Theme.SuccessBg);
            _lastResultText.Foreground = AppMeta.Brush(isError ? Theme.DangerFg : Theme.SuccessFg);
            _lastResultBanner.Visibility = Visibility.Visible;
        }
    }
}
