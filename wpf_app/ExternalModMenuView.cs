using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace SimKitPanel
{
    /// <summary>
    /// Displays an imported third-party Mod's REAL in-game menu structure (resolved from its own
    /// .package STBL in the game's active language) and lets the user launch any menu item directly
    /// inside The Sims 4 with one click.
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

        private LocalModInfo _modInfo;
        private string _selectedCategory = "__all__";
        private string _searchQuery = "";

        private TextBlock _subTitle;
        private Border _liveTipBanner;
        private TextBlock _liveTipText;
        private TextBox _searchBox;
        private WrapPanel _catBar;
        private StackPanel _menusPanel;

        public ExternalModMenuView(Window owner, string simKitModDir, string modId, string modName, string modPath,
            Func<bool> isGameLive, Action onRemovedFromPanel, Action<string> onToast)
        {
            _owner = owner;
            _simKitModDir = simKitModDir;
            _modId = modId;
            _modName = modName;
            _modPath = modPath;
            _isGameLive = isGameLive;
            _onRemovedFromPanel = onRemovedFromPanel;
            _onToast = onToast;

            BuildUi();
            LoadFromCache();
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
            removeBtn.Click += (s, e) => { if (_onRemovedFromPanel != null) _onRemovedFromPanel(); };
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
            var hostDock = new DockPanel();

            var topControls = new StackPanel { Margin = new Thickness(0, 0, 0, 10) };

            _liveTipText = new TextBlock
            {
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.TonalFg),
                TextWrapping = TextWrapping.Wrap
            };
            _liveTipBanner = new Border
            {
                Background = AppMeta.Brush(Theme.TonalBg), CornerRadius = new CornerRadius(12),
                Padding = new Thickness(13, 8, 13, 8), Margin = new Thickness(0, 0, 0, 10),
                Child = _liveTipText
            };
            topControls.Children.Add(_liveTipBanner);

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
                Text = "搜索游戏内菜单或设置项名称...", FontFamily = UiFactory.MainFont, FontSize = 12,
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
            hostDock.Children.Add(topControls);

            _menusPanel = new StackPanel();
            hostDock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _menusPanel });

            host.Child = hostDock;
            Children.Add(host);
        }

        public void RefreshLiveStatus()
        {
            bool live = _isGameLive != null && _isGameLive();
            if (_liveTipText != null)
            {
                _liveTipText.Text = live
                    ? "● 游戏已连接：点击下方任意菜单项，将直接自动切回游戏并打开该 Mod 对应的原生设置窗口。"
                    : "○ 当前未连接游戏生活模式：已展示上次扫描的真实菜单目录；进入游戏生活模式后即可一键点击唤起。";
                _liveTipBanner.Background = AppMeta.Brush(live ? Theme.SuccessBg : Theme.TonalBg);
                _liveTipText.Foreground = AppMeta.Brush(live ? Theme.SuccessFg : Theme.TonalFg);
            }
            RenderMenus();
        }

        private void LoadFromCache()
        {
            var snap = ExternalModManager.LoadSavedScan(_simKitModDir);
            _modInfo = snap != null
                ? snap.Mods.FirstOrDefault(m => string.Equals(m.Id, _modId, StringComparison.OrdinalIgnoreCase))
                : null;
            _selectedCategory = "__all__";

            if (_modInfo == null || _modInfo.Menus.Count == 0)
            {
                _subTitle.Text = "暂无已扫描的菜单数据（请在游戏生活模式下到「模块中心 → 本地第三方 Mod」重新扫描）";
            }
            else
            {
                _subTitle.Text = string.Format("共检测到 {0} 个游戏内菜单项 · 按 Mod 自身语言字库解析，与游戏内名称一致", _modInfo.Menus.Count);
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
                .OrderByDescending(g => g.Count()).ThenBy(g => g.Key).ToList();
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

                    var openBtn = UiFactory.MakeButton(live ? "在游戏内打开" : "需进入游戏",
                        live ? Theme.Primary : Theme.GlassWell,
                        live ? "#FFFFFF" : Theme.InkMuted, true, 13, 5.5, null, null, 16, 13);
                    openBtn.IsEnabled = live;
                    openBtn.Click += (s, e) =>
                    {
                        try
                        {
                            ExternalModManager.SendInvokeCommand(_simKitModDir, capItem);
                            if (_onToast != null) _onToast("已在游戏内唤起：" + capItem.Label);
                        }
                        catch (Exception ex)
                        {
                            MessageBox.Show(_owner, "唤起失败：\n" + ex.Message, "操作失败", MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    };
                    DockPanel.SetDock(openBtn, Dock.Right);
                    row.Children.Add(openBtn);

                    var info = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
                    var r1 = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                    r1.Children.Add(new TextBlock
                    {
                        Text = item.Label, FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.SemiBold,
                        Foreground = AppMeta.Brush(Theme.InkPrimary), TextWrapping = TextWrapping.Wrap
                    });
                    string tgtLabel = item.TargetKind == "computer" ? "电脑菜单" : (item.TargetKind == "mailbox" ? "邮箱菜单" : "小人菜单");
                    r1.Children.Add(new Border
                    {
                        Background = AppMeta.Brush(Theme.TonalBg), CornerRadius = new CornerRadius(8),
                        Padding = new Thickness(7, 1.5, 7, 1.5), Margin = new Thickness(8, 0, 0, 0),
                        Child = new TextBlock { Text = tgtLabel, FontFamily = UiFactory.MainFont, FontSize = 10, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.TonalFg) }
                    });
                    info.Children.Add(r1);
                    row.Children.Add(info);
                    card.Child = row;
                    _menusPanel.Children.Add(card);
                }
            }
        }
    }
}
