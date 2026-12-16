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
    /// Graphical settings page for an imported third-party local mod (supports JSON & INI/CFG).
    /// Includes search, section filter chips, pagination for huge configs (e.g. MCCC),
    /// automatic backup/restore, and one-click removal from SimKit panel.
    /// </summary>
    public class ExternalModSettingsView : DockPanel
    {
        private const int PageSize = 60;

        private readonly Window _owner;
        private readonly string _modId;
        private readonly string _modName;
        private readonly string _modPath;
        private readonly Action _onRemovedFromPanel;
        private readonly Action<string> _onToast;

        private LocalModInfo _info;
        private int _selectedConfigIdx;
        private string _selectedSection = "__all__";
        private string _searchQuery = "";
        private int _pageIdx;

        private TextBlock _subTitle;
        private WrapPanel _configTabsPanel;
        private TextBox _searchBox;
        private WrapPanel _sectionBar;
        private StackPanel _itemsPanel;
        private DockPanel _pagerBar;
        private Button _restoreBtn;

        public ExternalModSettingsView(Window owner, string modId, string modName, string modPath,
            Action onRemovedFromPanel, Action<string> onToast)
        {
            _owner = owner;
            _modId = modId;
            _modName = modName;
            _modPath = modPath;
            _onRemovedFromPanel = onRemovedFromPanel;
            _onToast = onToast;

            BuildUi();
            ReloadFromDisk(false);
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

            var rightBtns = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            var reloadBtn = UiFactory.MakeButton("重新读取", Theme.GlassSubCard, Theme.InkSecondary, false, 11, 5, null, null, 16, 13);
            reloadBtn.Margin = new Thickness(0, 0, 6, 0);
            reloadBtn.Click += (s, e) => ReloadFromDisk(true);

            _restoreBtn = UiFactory.MakeButton("还原备份", Theme.TonalBg, Theme.TonalFg, true, 11, 5, null, null, 16, 13);
            _restoreBtn.Margin = new Thickness(0, 0, 6, 0);
            _restoreBtn.Click += (s, e) => RestoreCurrentBackup();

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

            var removeBtn = UiFactory.MakeButton("移出面板", Theme.DangerBg, Theme.DangerFg, true, 12, 5, null, null, 16, 13);
            removeBtn.ToolTip = "仅从 SimKit 面板侧边栏移出，不会删除 Mod 文件";
            removeBtn.Click += (s, e) =>
            {
                if (_onRemovedFromPanel != null) _onRemovedFromPanel();
            };

            rightBtns.Children.Add(reloadBtn);
            rightBtns.Children.Add(_restoreBtn);
            rightBtns.Children.Add(openBtn);
            rightBtns.Children.Add(removeBtn);
            DockPanel.SetDock(rightBtns, Dock.Right);
            bd.Children.Add(rightBtns);

            var leftInfo = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            var r1 = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            r1.Children.Add(new TextBlock
            {
                Text = _modName, FontFamily = UiFactory.MainFont, FontSize = 15, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), TextTrimming = TextTrimming.CharacterEllipsis, MaxWidth = 380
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
                Text = "正在读取配置文件...", FontFamily = UiFactory.MainFont, FontSize = 11.5,
                Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 3, 0, 0)
            };
            leftInfo.Children.Add(_subTitle);
            bd.Children.Add(leftInfo);
            banner.Child = bd;
            DockPanel.SetDock(banner, Dock.Top);
            Children.Add(banner);

            // Main frosted settings host
            var host = new Border
            {
                Background = AppMeta.Brush(Theme.GlassCard),
                CornerRadius = new CornerRadius(18),
                Padding = new Thickness(18, 15, 18, 15)
            };
            var hostDock = new DockPanel();

            var controlsTop = new StackPanel { Margin = new Thickness(0, 0, 0, 10) };

            _configTabsPanel = new WrapPanel { Margin = new Thickness(0, 0, 0, 8) };
            controlsTop.Children.Add(_configTabsPanel);

            // Search bar
            var searchRow = new DockPanel { Margin = new Thickness(0, 0, 0, 8) };
            var clearBtn = UiFactory.MakeButton("清空", Theme.GlassGhostBtn, Theme.InkSecondary, false, 11, 6, null, null, 16, 11);
            clearBtn.Margin = new Thickness(8, 0, 0, 0);
            clearBtn.Click += (s, e) => { _searchBox.Text = ""; };
            DockPanel.SetDock(clearBtn, Dock.Right);
            searchRow.Children.Add(clearBtn);

            _searchBox = new TextBox
            {
                FontFamily = UiFactory.MainFont, FontSize = 12.5,
                ToolTip = "输入关键词筛选配置项（如 Age、Adopt、enabled、days...）"
            };
            _searchBox.TextChanged += (s, e) =>
            {
                _searchQuery = (_searchBox.Text ?? "").Trim();
                _pageIdx = 0;
                RenderSettingsList();
            };
            var searchGrid = new Grid();
            searchGrid.Children.Add(_searchBox);
            var placeholder = new TextBlock
            {
                Text = "搜索配置项名称或说明...", FontFamily = UiFactory.MainFont, FontSize = 12,
                Foreground = AppMeta.Brush(Theme.InkMuted), VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(12, 0, 0, 0), IsHitTestVisible = false
            };
            _searchBox.TextChanged += (s, e) =>
            {
                placeholder.Visibility = string.IsNullOrEmpty(_searchBox.Text) ? Visibility.Visible : Visibility.Collapsed;
            };
            searchGrid.Children.Add(placeholder);
            searchRow.Children.Add(searchGrid);
            controlsTop.Children.Add(searchRow);

            _sectionBar = new WrapPanel();
            controlsTop.Children.Add(_sectionBar);

            DockPanel.SetDock(controlsTop, Dock.Top);
            hostDock.Children.Add(controlsTop);

            _pagerBar = new DockPanel { Margin = new Thickness(0, 10, 0, 0) };
            DockPanel.SetDock(_pagerBar, Dock.Bottom);
            hostDock.Children.Add(_pagerBar);

            _itemsPanel = new StackPanel();
            hostDock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _itemsPanel });

            host.Child = hostDock;
            Children.Add(host);
        }

        private ExternalConfigFile CurrentConfig()
        {
            if (_info == null || _info.ConfigFiles.Count == 0) return null;
            if (_selectedConfigIdx < 0 || _selectedConfigIdx >= _info.ConfigFiles.Count)
                _selectedConfigIdx = 0;
            return _info.ConfigFiles[_selectedConfigIdx];
        }

        private void ReloadFromDisk(bool showToast)
        {
            _info = ExternalModManager.InspectPath(_modPath);
            _selectedConfigIdx = 0;
            _selectedSection = "__all__";
            _pageIdx = 0;

            if (_info == null || !_info.CanImportToPanel)
            {
                _subTitle.Text = "未检测到可编辑的配置文件（可能已被移除或更改）。";
                _configTabsPanel.Children.Clear();
                _sectionBar.Children.Clear();
                _itemsPanel.Children.Clear();
                _pagerBar.Children.Clear();
                _restoreBtn.Visibility = Visibility.Collapsed;
                _itemsPanel.Children.Add(new TextBlock
                {
                    Text = "未在该 Mod 目录中找到可读取的 .cfg / .json / .ini 配置文件。",
                    FontFamily = UiFactory.MainFont, FontSize = 12.5, Foreground = AppMeta.Brush(Theme.InkMuted),
                    HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 30, 0, 0)
                });
                return;
            }

            _subTitle.Text = string.Format("共 {0} 个配置文件 · {1} 项可调设置 · 修改自动备份并实时写回原配置（重启或重载游戏后生效）",
                _info.ConfigFiles.Count, _info.TotalSettingCount);
            RenderConfigTabs();
            RenderSectionChips();
            RenderSettingsList();
            if (showToast && _onToast != null) _onToast("已重新读取配置");
        }

        private void RenderConfigTabs()
        {
            _configTabsPanel.Children.Clear();
            if (_info == null || _info.ConfigFiles.Count <= 1) return;
            for (int i = 0; i < _info.ConfigFiles.Count; i++)
            {
                int idx = i;
                var cf = _info.ConfigFiles[i];
                bool act = idx == _selectedConfigIdx;
                var b = UiFactory.MakeButton(string.Format("{0} ({1})", cf.FileName, cf.Items.Count),
                    act ? Theme.Primary : Theme.GlassSubCard, act ? "#FFFFFF" : Theme.InkSecondary, true, 12, 4.5, null, null, 16, 13);
                b.FontSize = 11.5;
                b.Margin = new Thickness(0, 0, 6, 6);
                b.ToolTip = cf.RelativePath;
                b.Click += (s, e) =>
                {
                    _selectedConfigIdx = idx;
                    _selectedSection = "__all__";
                    _pageIdx = 0;
                    RenderConfigTabs();
                    RenderSectionChips();
                    RenderSettingsList();
                };
                _configTabsPanel.Children.Add(b);
            }
        }

        private void RenderSectionChips()
        {
            _sectionBar.Children.Clear();
            var cf = CurrentConfig();
            if (cf == null) return;
            _restoreBtn.Visibility = ExternalModManager.HasBackup(cf.FullPath) ? Visibility.Visible : Visibility.Collapsed;

            var secs = cf.Items.Select(x => x.Section).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
            if (secs.Count <= 1) return;

            var allBtn = UiFactory.MakeButton("全部 (" + cf.Items.Count + ")",
                _selectedSection == "__all__" ? Theme.Primary : Theme.GlassSubCard,
                _selectedSection == "__all__" ? "#FFFFFF" : Theme.InkSecondary, true, 10, 3, null, null, 16, 11);
            allBtn.FontSize = 11;
            allBtn.Margin = new Thickness(0, 0, 5, 5);
            allBtn.Click += (s, e) => { _selectedSection = "__all__"; _pageIdx = 0; RenderSectionChips(); RenderSettingsList(); };
            _sectionBar.Children.Add(allBtn);

            // Show up to 18 most populated groups so huge configs (like MCCC) stay crisp and clean
            var topSecs = cf.Items.GroupBy(x => x.Section, StringComparer.OrdinalIgnoreCase)
                .OrderByDescending(g => g.Count()).ThenBy(g => g.Key)
                .Take(18).ToList();
            foreach (var grp in topSecs)
            {
                string secKey = grp.Key;
                bool act = string.Equals(_selectedSection, secKey, StringComparison.OrdinalIgnoreCase);
                var sb = UiFactory.MakeButton(string.Format("{0} ({1})", secKey, grp.Count()),
                    act ? Theme.Primary : Theme.GlassSubCard, act ? "#FFFFFF" : Theme.InkSecondary, true, 9.5, 3, null, null, 16, 11);
                sb.FontSize = 11;
                sb.Margin = new Thickness(0, 0, 5, 5);
                sb.Click += (s, e) => { _selectedSection = secKey; _pageIdx = 0; RenderSectionChips(); RenderSettingsList(); };
                _sectionBar.Children.Add(sb);
            }
        }

        private void RenderSettingsList()
        {
            _itemsPanel.Children.Clear();
            _pagerBar.Children.Clear();
            var cf = CurrentConfig();
            if (cf == null) return;

            IEnumerable<ExternalSettingItem> q = cf.Items;
            if (_selectedSection != "__all__")
                q = q.Where(x => string.Equals(x.Section, _selectedSection, StringComparison.OrdinalIgnoreCase));
            if (!string.IsNullOrEmpty(_searchQuery))
            {
                string kw = _searchQuery.ToLowerInvariant();
                q = q.Where(x =>
                    (x.DisplayName != null && x.DisplayName.ToLowerInvariant().Contains(kw)) ||
                    (x.KeyPath != null && x.KeyPath.ToLowerInvariant().Contains(kw)) ||
                    (x.Section != null && x.Section.ToLowerInvariant().Contains(kw)) ||
                    (x.Description != null && x.Description.ToLowerInvariant().Contains(kw)));
            }

            var filtered = q.ToList();
            if (filtered.Count == 0)
            {
                _itemsPanel.Children.Add(new TextBlock
                {
                    Text = "没有匹配的配置项，请换个关键词试试。",
                    FontFamily = UiFactory.MainFont, FontSize = 12.5, Foreground = AppMeta.Brush(Theme.InkMuted),
                    HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 26, 0, 0)
                });
                return;
            }

            int totalPages = Math.Max(1, (filtered.Count + PageSize - 1) / PageSize);
            if (_pageIdx >= totalPages) _pageIdx = totalPages - 1;
            if (_pageIdx < 0) _pageIdx = 0;

            var pageItems = filtered.Skip(_pageIdx * PageSize).Take(PageSize).ToList();
            foreach (var item in pageItems)
                _itemsPanel.Children.Add(BuildItemCard(cf, item));

            if (totalPages > 1)
            {
                var pBtns = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
                var prev = UiFactory.MakeButton("上一页", Theme.GlassSubCard, Theme.InkSecondary, true, 11, 4.5, null, null, 16, 12);
                prev.IsEnabled = _pageIdx > 0;
                prev.Margin = new Thickness(0, 0, 6, 0);
                prev.Click += (s, e) => { _pageIdx--; RenderSettingsList(); };

                var next = UiFactory.MakeButton("下一页", Theme.GlassSubCard, Theme.InkSecondary, true, 11, 4.5, null, null, 16, 12);
                next.IsEnabled = _pageIdx + 1 < totalPages;
                next.Click += (s, e) => { _pageIdx++; RenderSettingsList(); };

                pBtns.Children.Add(prev);
                pBtns.Children.Add(next);
                DockPanel.SetDock(pBtns, Dock.Right);
                _pagerBar.Children.Add(pBtns);

                _pagerBar.Children.Add(new TextBlock
                {
                    Text = string.Format("第 {0} / {1} 页 · 共 {2} 项（当前文件：{3}）", _pageIdx + 1, totalPages, filtered.Count, cf.FileName),
                    FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary),
                    VerticalAlignment = VerticalAlignment.Center
                });
            }
            else
            {
                _pagerBar.Children.Add(new TextBlock
                {
                    Text = string.Format("共 {0} 项 · 配置文件：{1}", filtered.Count, cf.RelativePath),
                    FontFamily = UiFactory.MainFont, FontSize = 11, Foreground = AppMeta.Brush(Theme.InkMuted),
                    VerticalAlignment = VerticalAlignment.Center
                });
            }
        }

        private Border BuildItemCard(ExternalConfigFile cf, ExternalSettingItem item)
        {
            var card = new Border
            {
                Background = AppMeta.Brush(Theme.GlassSubCard),
                CornerRadius = new CornerRadius(13),
                Padding = new Thickness(14, 10, 14, 10),
                Margin = new Thickness(0, 0, 0, 7)
            };
            var row = new DockPanel();

            UIElement ctrl = BuildEditorControl(cf, item);
            DockPanel.SetDock(ctrl, Dock.Right);
            row.Children.Add(ctrl);

            var info = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            var titleRow = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            titleRow.Children.Add(new TextBlock
            {
                Text = item.DisplayName, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), TextWrapping = TextWrapping.Wrap
            });
            titleRow.Children.Add(new Border
            {
                Background = AppMeta.Brush(Theme.TonalBg), CornerRadius = new CornerRadius(8),
                Padding = new Thickness(6, 1, 6, 1), Margin = new Thickness(8, 0, 0, 0),
                Child = new TextBlock { Text = item.Section, FontFamily = UiFactory.MainFont, FontSize = 9.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.TonalFg) }
            });
            info.Children.Add(titleRow);

            if (!string.IsNullOrEmpty(item.Description))
            {
                info.Children.Add(new TextBlock
                {
                    Text = item.Description, FontFamily = UiFactory.MainFont, FontSize = 11,
                    Foreground = AppMeta.Brush(Theme.InkSecondary), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 3, 0, 0)
                });
            }
            row.Children.Add(info);
            card.Child = row;
            return card;
        }

        private UIElement BuildEditorControl(ExternalConfigFile cf, ExternalSettingItem item)
        {
            if (item.ValueType == "bool")
            {
                var btn = UiFactory.MakeButton(item.BoolValue ? "已开启" : "已关闭",
                    item.BoolValue ? Theme.SuccessBg : Theme.ForcedBg,
                    item.BoolValue ? Theme.SuccessFg : Theme.ForcedFg, true, 14, 5.5, null, null, 16, 13);
                btn.VerticalAlignment = VerticalAlignment.Center;
                btn.Click += (s, e) =>
                {
                    bool next = !item.BoolValue;
                    try
                    {
                        ExternalModManager.ApplyAndSave(cf, item, next ? "true" : "false", next);
                        btn.Content = next ? "已开启" : "已关闭";
                        btn.Background = AppMeta.Brush(next ? Theme.SuccessBg : Theme.ForcedBg);
                        btn.Foreground = AppMeta.Brush(next ? Theme.SuccessFg : Theme.ForcedFg);
                        _restoreBtn.Visibility = Visibility.Visible;
                        if (_onToast != null) _onToast("已保存 " + item.DisplayName);
                    }
                    catch (Exception ex)
                    {
                        MessageBox.Show(_owner, "保存失败：\n" + ex.Message, "保存失败", MessageBoxButton.OK, MessageBoxImage.Error);
                    }
                };
                return btn;
            }

            var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            double tbWidth = (item.ValueType == "int" || item.ValueType == "float") ? 96 : 190;
            var tb = new TextBox
            {
                Text = item.RawValue ?? "", Width = tbWidth, FontFamily = UiFactory.MonoFont, FontSize = 12,
                Padding = new Thickness(9, 5, 9, 5)
            };
            var applyBtn = UiFactory.MakeButton("应用", Theme.Primary, "#FFFFFF", true, 12, 5, null, null, 16, 12);
            applyBtn.Margin = new Thickness(6, 0, 0, 0);
            applyBtn.Click += (s, e) =>
            {
                try
                {
                    ExternalModManager.ApplyAndSave(cf, item, tb.Text);
                    tb.Text = item.RawValue;
                    _restoreBtn.Visibility = Visibility.Visible;
                    if (_onToast != null) _onToast("已保存 " + item.DisplayName);
                }
                catch (Exception ex)
                {
                    MessageBox.Show(_owner, ex.Message, "输入无效", MessageBoxButton.OK, MessageBoxImage.Warning);
                }
            };
            sp.Children.Add(tb);
            sp.Children.Add(applyBtn);
            return sp;
        }

        private void RestoreCurrentBackup()
        {
            var cf = CurrentConfig();
            if (cf == null || !ExternalModManager.HasBackup(cf.FullPath)) return;
            if (MessageBox.Show(_owner, "确定要将配置文件「" + cf.FileName + "」还原到 SimKit 首次修改前的备份吗？",
                "还原配置备份", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes)
                return;
            try
            {
                ExternalModManager.RestoreBackup(cf.FullPath);
                ReloadFromDisk(false);
                if (_onToast != null) _onToast("已还原 " + cf.FileName + " 的初始备份");
            }
            catch (Exception ex)
            {
                MessageBox.Show(_owner, "还原失败：\n" + ex.Message, "还原失败", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }
    }
}
