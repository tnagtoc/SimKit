using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Microsoft.Win32;

namespace SimKitPanel
{
    public class StoreView : Border
    {
        private readonly Window _owner;
        private readonly ModuleManager _mgr;
        private readonly Action _onModulesChanged;
        private readonly Action<string> _onOpenExternalMod;
        private readonly Action<string> _onToast;

        private readonly TextBlock _statusLine;
        private readonly Button[] _storeTabBtns = new Button[2];
        private readonly UIElement[] _storeTabPages = new UIElement[2];
        private int _activeStoreTab;

        // Tab 0: SimKit Official Modules
        private readonly StackPanel _bannersPanel;
        private readonly StackPanel _cardsPanel;
        private readonly Button _checkBtn;

        // Tab 1: Local Third-Party Mods (Manual Live-Mode Scan ONLY — zero auto-scanning!)
        private readonly DockPanel _localBar1;
        private readonly DockPanel _localBar2;
        private readonly Button _rescanBtn;
        private readonly Button _clearScanBtn;
        private readonly TextBlock _localSummaryText;
        private readonly TextBox _localSearchBox;
        private readonly Dictionary<string, Button> _localFilterBtns = new Dictionary<string, Button>();
        private string _localFilter = "all";
        private string _localQuery = "";
        private readonly StackPanel _localCardsPanel;
        private LocalModScanSnapshot _savedScan;
        private bool _isScanning;

        private Dictionary<string, object> _live = new Dictionary<string, object>();

        public StoreView(Window owner, ModuleManager mgr, Action onModulesChanged, Action<string> onToast, Action<string> onOpenExternalMod = null)
        {
            _owner = owner;
            _mgr = mgr;
            _onModulesChanged = onModulesChanged;
            _onOpenExternalMod = onOpenExternalMod;
            _onToast = onToast;

            Background = AppMeta.Brush(Theme.GlassCard);
            CornerRadius = new CornerRadius(18);
            BorderBrush = AppMeta.Brush(Theme.BorderCard);
            BorderThickness = new Thickness(1);
            Padding = new Thickness(20, 17, 20, 17);

            var dock = new DockPanel();

            var hdr = new StackPanel { Margin = new Thickness(0, 0, 0, 11) };
            var topRow = new Grid();
            topRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            topRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var titleTb = new TextBlock
            {
                Text = "模块中心与本地 Mod 管理", FontFamily = UiFactory.MainFont, FontSize = 16, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center
            };
            Grid.SetColumn(titleTb, 0);
            topRow.Children.Add(titleTb);

            var btns = new WrapPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center, HorizontalAlignment = HorizontalAlignment.Right };

            _checkBtn = UiFactory.MakeButton("检查在线更新", Theme.Primary, "#FFFFFF", true, 15, 6.5, null, null, 16, 16);
            _checkBtn.Margin = new Thickness(0, 0, 6, 0);
            _checkBtn.Click += async (s, e) => await CheckUpdatesAsync();

            var importBtn = UiFactory.MakeButton("导入模块 (.zip)", Theme.GlassSubCard, Theme.InkSecondary, false, 12, 6.5, Theme.BorderSubCard, null, 16, 14);
            importBtn.Margin = new Thickness(0, 0, 6, 0);
            importBtn.Click += (s, e) => ImportOfflineZip();

            var srcBtn = UiFactory.MakeButton("更新源", Theme.GlassSubCard, Theme.InkSecondary, false, 11, 6.5, Theme.BorderSubCard, null, 16, 14);
            srcBtn.Margin = new Thickness(0, 0, 6, 0);
            srcBtn.Click += (s, e) => EditSources();

            var dirBtn = UiFactory.MakeButton("打开 Mods 目录", Theme.GlassSubCard, Theme.InkSecondary, false, 11, 6.5, Theme.BorderSubCard, null, 16, 14);
            dirBtn.Click += (s, e) => { try { Process.Start("explorer.exe", ExternalModManager.GetModsRoot(_mgr.ModDir)); } catch { } };

            btns.Children.Add(_checkBtn);
            btns.Children.Add(importBtn);
            btns.Children.Add(srcBtn);
            btns.Children.Add(dirBtn);
            Grid.SetColumn(btns, 1);
            topRow.Children.Add(btns);
            hdr.Children.Add(topRow);

            _statusLine = new TextBlock
            {
                Text = string.Format("Core v{0} · Panel v{1} · 仓库: {2}",
                    JsonHelper.GetStr(_mgr.Installed, "core_version", "1.0.0"), AppMeta.PanelVersion, AppMeta.RepoUrl),
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary),
                TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 5, 0, 9)
            };
            hdr.Children.Add(_statusLine);

            // Segmented Pill Tab Bar: Official SimKit Modules vs User Local Third-Party Mods
            var tabPillHost = new Border
            {
                Background = AppMeta.Brush(Theme.GlassPillBar),
                CornerRadius = new CornerRadius(20),
                Padding = new Thickness(4),
                HorizontalAlignment = HorizontalAlignment.Left
            };
            var tabBar = new StackPanel { Orientation = Orientation.Horizontal };
            string[] tabLabels = { "SimKit 官方模块", "本地第三方 Mod" };
            for (int i = 0; i < 2; i++)
            {
                int idx = i;
                var tb = UiFactory.MakeButton(tabLabels[i], "#00FFFFFF", Theme.InkSecondary, true, 16, 6, null, null, 16, 16);
                if (i == 0) tb.Margin = new Thickness(0, 0, 4, 0);
                tb.Click += (s, e) => SwitchStoreTab(idx);
                _storeTabBtns[i] = tb;
                tabBar.Children.Add(tb);
            }
            tabPillHost.Child = tabBar;
            hdr.Children.Add(tabPillHost);

            DockPanel.SetDock(hdr, Dock.Top);
            dock.Children.Add(hdr);

            // Page 0: SimKit Official Modules
            var officialDock = new DockPanel();
            _bannersPanel = new StackPanel { Margin = new Thickness(0, 0, 0, 8) };
            DockPanel.SetDock(_bannersPanel, Dock.Top);
            officialDock.Children.Add(_bannersPanel);
            _cardsPanel = new StackPanel();
            officialDock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _cardsPanel });

            // Page 1: Local Third-Party Mods (Manual Live-Mode Scan ONLY)
            var localDock = new DockPanel();
            var localTop = new StackPanel { Margin = new Thickness(0, 0, 0, 10) };

            _localBar1 = new DockPanel { Margin = new Thickness(0, 0, 0, 8) };
            var scanBtns = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _rescanBtn = UiFactory.MakeButton("重新扫描", Theme.Primary, "#FFFFFF", true, 12, 5, null, null, 16, 13);
            _rescanBtn.Margin = new Thickness(0, 0, 6, 0);
            _rescanBtn.Click += async (s, e) => await DoManualLiveScanAsync();
            _clearScanBtn = UiFactory.MakeButton("清空记录", Theme.GlassGhostBtn, Theme.InkSecondary, false, 10, 5, null, null, 16, 12);
            _clearScanBtn.Click += (s, e) =>
            {
                ExternalModManager.ClearSavedScan(_mgr.ModDir);
                _savedScan = null;
                RenderLocalMods();
                if (_onToast != null) _onToast("已清空本地 Mod 扫描记录");
            };
            scanBtns.Children.Add(_rescanBtn);
            scanBtns.Children.Add(_clearScanBtn);
            DockPanel.SetDock(scanBtns, Dock.Right);
            _localBar1.Children.Add(scanBtns);
            _localSummaryText = new TextBlock
            {
                Text = "",
                FontFamily = UiFactory.MainFont, FontSize = 12, Foreground = AppMeta.Brush(Theme.InkSecondary),
                VerticalAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap
            };
            _localBar1.Children.Add(_localSummaryText);
            localTop.Children.Add(_localBar1);

            _localBar2 = new DockPanel();
            var filterWrap = new WrapPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 10, 0) };
            foreach (var f in new[] { Tuple.Create("all", "全部"), Tuple.Create("configurable", "可移入面板"), Tuple.Create("imported", "已移入面板") })
            {
                string fk = f.Item1;
                var fb = UiFactory.MakeButton(f.Item2, Theme.GlassSubCard, Theme.InkSecondary, true, 11, 4.5, null, null, 16, 12);
                fb.FontSize = 11.5;
                fb.Margin = new Thickness(0, 0, 6, 0);
                fb.Click += (s, e) => { _localFilter = fk; UpdateLocalFilterVisuals(); RenderLocalMods(); };
                _localFilterBtns[fk] = fb;
                filterWrap.Children.Add(fb);
            }
            UpdateLocalFilterVisuals();
            DockPanel.SetDock(filterWrap, Dock.Left);
            _localBar2.Children.Add(filterWrap);

            _localSearchBox = new TextBox { FontFamily = UiFactory.MainFont, FontSize = 12, Padding = new Thickness(10, 5, 10, 5) };
            var sGrid = new Grid();
            sGrid.Children.Add(_localSearchBox);
            var sHint = new TextBlock
            {
                Text = "搜索本地 Mod 或菜单名称...", FontFamily = UiFactory.MainFont, FontSize = 11.5,
                Foreground = AppMeta.Brush(Theme.InkMuted), VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(12, 0, 0, 0), IsHitTestVisible = false
            };
            _localSearchBox.TextChanged += (s, e) =>
            {
                _localQuery = (_localSearchBox.Text ?? "").Trim();
                sHint.Visibility = string.IsNullOrEmpty(_localSearchBox.Text) ? Visibility.Visible : Visibility.Collapsed;
                RenderLocalMods();
            };
            sGrid.Children.Add(sHint);
            _localBar2.Children.Add(sGrid);
            localTop.Children.Add(_localBar2);

            DockPanel.SetDock(localTop, Dock.Top);
            localDock.Children.Add(localTop);

            _localCardsPanel = new StackPanel();
            localDock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _localCardsPanel });

            _storeTabPages[0] = officialDock;
            _storeTabPages[1] = localDock;

            var pageGrid = new Grid();
            pageGrid.Children.Add(_storeTabPages[0]);
            pageGrid.Children.Add(_storeTabPages[1]);
            dock.Children.Add(pageGrid);
            Child = dock;

            SwitchStoreTab(0);
            Render();
        }

        private void SwitchStoreTab(int idx)
        {
            _activeStoreTab = idx;
            for (int i = 0; i < 2; i++)
            {
                bool act = i == idx;
                _storeTabPages[i].Visibility = act ? Visibility.Visible : Visibility.Collapsed;
                _storeTabBtns[i].Background = AppMeta.Brush(act ? Theme.Primary : "#00FFFFFF");
                _storeTabBtns[i].Foreground = AppMeta.Brush(act ? "#FFFFFF" : Theme.InkSecondary);
            }
            if (idx == 1) RenderLocalMods();
        }

        private void UpdateLocalFilterVisuals()
        {
            foreach (var kv in _localFilterBtns)
            {
                bool act = kv.Key == _localFilter;
                kv.Value.Background = AppMeta.Brush(act ? Theme.Primary : Theme.GlassSubCard);
                kv.Value.Foreground = AppMeta.Brush(act ? "#FFFFFF" : Theme.InkSecondary);
            }
        }

        public void SetLive(Dictionary<string, object> live)
        {
            bool wasLive = IsGameLive();
            _live = live ?? new Dictionary<string, object>();
            if (_activeStoreTab == 1 && wasLive != IsGameLive() && !_isScanning)
                RenderLocalMods();
        }

        private bool IsGameLive()
        {
            if (_live == null || _live.Count == 0) return false;
            double updatedAt = JsonHelper.GetDouble(_live, "updated_at", 0);
            double unixNow = (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalSeconds;
            return (unixNow - updatedAt) < 25;
        }

        private async System.Threading.Tasks.Task DoManualLiveScanAsync()
        {
            if (_isScanning) return;
            if (!IsGameLive())
            {
                SimKitMessage.Show(_owner, "请先打开《模拟人生 4》并进入生活模式，再点击扫描游戏内 Mod。", "需要进入游戏生活模式", MessageBoxButton.OK, MessageBoxImage.Information);
                return;
            }
            _isScanning = true;
            RenderLocalMods();
            try
            {
                string lang = JsonHelper.GetStr(_mgr.Hub, "language", "auto");
                _savedScan = await ExternalModManager.RunLiveManualScanAsync(_mgr.ModDir, lang);
                if (_onToast != null)
                    _onToast(string.Format("扫描完成：共 {0} 个本地 Mod，{1} 个可移入面板", _savedScan.Mods.Count, _savedScan.Mods.Count(m => m.CanImportToPanel)));
            }
            catch (Exception ex)
            {
                SimKitMessage.Show(_owner, "扫描失败：\n" + ex.Message, "扫描本地 Mod", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
            finally
            {
                _isScanning = false;
                RenderLocalMods();
                _onModulesChanged();
            }
        }

        public async System.Threading.Tasks.Task CheckUpdatesAsync()
        {
            _checkBtn.IsEnabled = false;
            _checkBtn.Content = "正在连接更新源...";
            _statusLine.Text = "正在从 GitHub / 镜像源拉取 catalog.json ...";
            var countsTask = _mgr.FetchDownloadCountsAsync();
            bool ok = await _mgr.FetchCatalogAsync();
            _checkBtn.IsEnabled = true;
            _checkBtn.Content = "检查在线更新";

            if (ok)
            {
                int upd = _mgr.CountAvailableUpdates();
                _statusLine.Text = upd > 0
                    ? string.Format("发现 {0} 项可更新内容！（源：{1}）", upd, _mgr.LastCatalogSource)
                    : string.Format("所有已安装组件均为最新版本。（源：{0}）", _mgr.LastCatalogSource);
                _onToast(upd > 0 ? string.Format("发现 {0} 项更新", upd) : "已是最新版本");
            }
            else
            {
                _statusLine.Text = "拉取在线清单失败（若还未发布 GitHub Release，或网络受限，可在「更新源设置」配置代理或使用「导入本地模块」）。";
            }
            Render();
            _onModulesChanged();

            // Download counts come from a separate GitHub API request; a slow or blocked API never delays the update check.
            await countsTask;
            if (_mgr.ModuleDownloadCounts != null)
                Render();
        }

        private void ImportOfflineZip()
        {
            var dlg = new OpenFileDialog
            {
                Title = "选择 SimKit 模块压缩包 (.zip)",
                Filter = "SimKit 模块包 (*.zip)|*.zip|所有文件 (*.*)|*.*"
            };
            if (dlg.ShowDialog(_owner) != true) return;
            try
            {
                string msg = _mgr.ImportLocalZip(dlg.FileName);
                SimKitMessage.Show(_owner, msg, "导入模块", MessageBoxButton.OK, MessageBoxImage.Information);
                Render();
                _onModulesChanged();
            }
            catch (Exception ex)
            {
                SimKitMessage.Show(_owner, "导入失败：\n" + ex.Message, "导入失败", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void EditSources()
        {
            var dlg = new UpdateSourceWindow(_owner, _mgr.GetCatalogUrls(), _mgr.GetDownloadProxy());
            if (dlg.ShowDialog() == true)
            {
                _mgr.Hub["catalog_urls"] = dlg.ResultUrls.Select(u => (object)u).ToList();
                _mgr.Hub["download_proxy"] = dlg.ResultProxy;
                _mgr.SaveHub();
                _onToast("更新源已保存");
            }
        }

        public void Render()
        {
            _bannersPanel.Children.Clear();
            _cardsPanel.Children.Clear();

            // 1. Pending updates banner (when Sims 4 was running during install/update)
            if (_mgr.HasPendingUpdates())
            {
                bool running = ModuleManager.IsSims4Running();
                var b = new Border
                {
                    Background = AppMeta.Brush(Theme.WarnBg), BorderBrush = AppMeta.Brush(Theme.WarnBorder), BorderThickness = new Thickness(1),
                    CornerRadius = new CornerRadius(13), Padding = new Thickness(14, 10, 14, 10), Margin = new Thickness(0, 0, 0, 9)
                };
                var d = new DockPanel();
                if (!running)
                {
                    var applyBtn = UiFactory.MakeButton("立即应用暂存更新", Theme.Primary, "#FFFFFF", true, 14, 6, null, null, 16, 14);
                    applyBtn.Click += (s, e) =>
                    {
                        string msg = _mgr.ApplyPendingUpdatesIfSafe();
                        if (!string.IsNullOrEmpty(msg)) SimKitMessage.Show(_owner, msg, "SimKit 更新", MessageBoxButton.OK, MessageBoxImage.Information);
                        Render();
                        _onModulesChanged();
                    };
                    DockPanel.SetDock(applyBtn, Dock.Right);
                    d.Children.Add(applyBtn);
                }
                d.Children.Add(new TextBlock
                {
                    Text = running
                        ? "⏳ 有已下载校验完毕的模组更新等待生效：关闭《模拟人生 4》后将自动完成替换。"
                        : "✅ 游戏已关闭，点击右侧按钮立即应用待生效的模组更新！",
                    FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                    Foreground = AppMeta.Brush(Theme.WarnFg), VerticalAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap
                });
                b.Child = d;
                _bannersPanel.Children.Add(b);
            }

            // 2. Panel / Core update banners from RemoteCatalog
            if (_mgr.RemoteCatalog != null)
            {
                var panelSpec = _mgr.RemoteCatalog.ContainsKey("panel") ? _mgr.RemoteCatalog["panel"] as Dictionary<string, object> : null;
                if (panelSpec != null && VersionHelper.IsNewer(JsonHelper.GetStr(panelSpec, "version"), AppMeta.PanelVersion))
                {
                    string pv = JsonHelper.GetStr(panelSpec, "version");
                    var pb = MakeUpdateBanner(
                        string.Format("🚀 发现新版桌面面板 SimKit_Panel v{0}（当前 v{1}）", pv, AppMeta.PanelVersion),
                        JsonHelper.GetStr(panelSpec, "changelog", "点击一键自动更新并重启面板。"),
                        "一键更新面板",
                        async btn =>
                        {
                            btn.IsEnabled = false; btn.Content = "下载中...";
                            try
                            {
                                string exePath = await _mgr.SelfUpdatePanelAsync(panelSpec);
                                Process.Start(exePath, "\"" + _mgr.ModDir + "\"");
                                Application.Current.Shutdown();
                            }
                            catch (Exception ex)
                            {
                                btn.IsEnabled = true; btn.Content = "一键更新面板";
                                SimKitMessage.Show(_owner, "面板更新失败：\n" + ex.Message, "更新失败", MessageBoxButton.OK, MessageBoxImage.Error);
                            }
                        });
                    _bannersPanel.Children.Add(pb);
                }

                var coreSpec = _mgr.RemoteCatalog.ContainsKey("core") ? _mgr.RemoteCatalog["core"] as Dictionary<string, object> : null;
                string localCore = JsonHelper.GetStr(_mgr.Installed, "core_version", "1.0.0");
                if (coreSpec != null && VersionHelper.IsNewer(JsonHelper.GetStr(coreSpec, "version"), localCore))
                {
                    string cv = JsonHelper.GetStr(coreSpec, "version");
                    var cb = MakeUpdateBanner(
                        string.Format("⚙ 发现新版核心引擎 SimKit_Core v{0}（当前 v{1}）", cv, localCore),
                        JsonHelper.GetStr(coreSpec, "changelog", "建议保持核心与模块同步更新。"),
                        "更新核心引擎",
                        async btn =>
                        {
                            btn.IsEnabled = false; btn.Content = "更新中...";
                            try
                            {
                                string msg = await _mgr.UpdateCoreAsync(coreSpec);
                                SimKitMessage.Show(_owner, msg, "核心更新", MessageBoxButton.OK, MessageBoxImage.Information);
                                Render();
                                _onModulesChanged();
                            }
                            catch (Exception ex)
                            {
                                btn.IsEnabled = true; btn.Content = "更新核心引擎";
                                SimKitMessage.Show(_owner, "核心更新失败：\n" + ex.Message, "更新失败", MessageBoxButton.OK, MessageBoxImage.Error);
                            }
                        });
                    _bannersPanel.Children.Add(cb);
                }
            }

            // 3. Merge installed modules + remote catalog modules
            var instMap = new Dictionary<string, Dictionary<string, object>>();
            foreach (var m in _mgr.GetInstalledModules())
                instMap[JsonHelper.GetStr(m, "id")] = m;

            var remoteMap = new Dictionary<string, Dictionary<string, object>>();
            if (_mgr.RemoteCatalog != null)
            {
                foreach (var o in JsonHelper.EnsureList(_mgr.RemoteCatalog, "modules"))
                {
                    var d = o as Dictionary<string, object>;
                    if (d != null && !string.IsNullOrEmpty(JsonHelper.GetStr(d, "id")))
                        remoteMap[JsonHelper.GetStr(d, "id")] = d;
                }
            }

            var loadedInGame = new HashSet<string>();
            foreach (var o in JsonHelper.EnsureList(_live, "loaded_modules"))
            {
                var d = o as Dictionary<string, object>;
                if (d != null && JsonHelper.GetBool(d, "enabled", true))
                    loadedInGame.Add(JsonHelper.GetStr(d, "id"));
            }

            // Most downloaded first (the same number as on the card)
            var counts = _mgr.ModuleDownloadCounts ?? new Dictionary<string, long>();
            var allIds = instMap.Keys.Union(remoteMap.Keys)
                .OrderByDescending(k => counts.ContainsKey(k) ? counts[k] : 0)
                .ThenBy(k => k == "schedules" ? "0" : k).ToList();
            if (allIds.Count == 0)
            {
                _cardsPanel.Children.Add(new TextBlock
                {
                    Text = "暂无可用模块。点击「检查在线更新」拉取云端模块，或点击「导入本地模块 (.zip)」。",
                    FontFamily = UiFactory.MainFont, FontSize = 12.5, Foreground = AppMeta.Brush("#7B879D"), Margin = new Thickness(0, 24, 0, 0)
                });
                return;
            }

            foreach (string id in allIds)
            {
                var local = instMap.ContainsKey(id) ? instMap[id] : null;
                var remote = remoteMap.ContainsKey(id) ? remoteMap[id] : null;
                var display = local ?? remote;
                bool isInstalled = local != null;
                bool isEnabled = isInstalled && _mgr.IsModuleEnabled(id);
                string localVer = local != null ? JsonHelper.GetStr(local, "version", "1.0.0") : null;
                var release = ModuleManager.VersionOf(remote, "正式版");
                var test = ModuleManager.VersionOf(remote, "测试版");
                bool hasRelease = isInstalled && release != null && VersionHelper.IsNewer(JsonHelper.GetStr(release, "version"), localVer);
                bool hasTest = isInstalled && test != null && VersionHelper.IsNewer(JsonHelper.GetStr(test, "version"), localVer);
                bool hasUpdate = hasRelease || hasTest;

                var card = new Border
                {
                    Background = AppMeta.Brush(hasUpdate ? Theme.TonalBg : Theme.GlassSubCard),
                    CornerRadius = new CornerRadius(15),
                    Padding = new Thickness(16, 14, 16, 14), Margin = new Thickness(0, 0, 0, 10)
                };
                var dock = new DockPanel();

                var actPanel = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(12, 0, 0, 0) };
                if (isInstalled)
                {
                    var togBtn = UiFactory.MakeButton(isEnabled ? "已启用" : "已停用", isEnabled ? Theme.SuccessBg : Theme.GlassWell, isEnabled ? Theme.SuccessFg : Theme.InkSecondary, true, 12, 6.5, null, null, 16, 14);
                    togBtn.Margin = new Thickness(0, 0, 6, 0);
                    string capId = id;
                    togBtn.Click += (s, e) => { _mgr.SetModuleEnabled(capId, !isEnabled); _onToast(isEnabled ? "已停用模块" : "已启用模块"); Render(); _onModulesChanged(); };
                    actPanel.Children.Add(togBtn);

                    var unBtn = UiFactory.MakeButton("卸载", Theme.DangerBg, Theme.DangerFg, false, 11, 6.5, Theme.DangerBorder, null, 16, 14);
                    unBtn.Click += (s, e) =>
                    {
                        if (SimKitMessage.Show(_owner, "确定要卸载模块「" + JsonHelper.GetStr(display, "name", capId) + "」吗？（个人配置文件会保留）", "确认卸载", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes)
                            return;
                        string msg = _mgr.UninstallModule(capId);
                        SimKitMessage.Show(_owner, msg, "卸载模块", MessageBoxButton.OK, MessageBoxImage.Information);
                        Render();
                        _onModulesChanged();
                    };
                    actPanel.Children.Add(unBtn);
                }
                DockPanel.SetDock(actPanel, Dock.Right);
                dock.Children.Add(actPanel);

                var left = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                var ic = IconStore.Get(JsonHelper.GetStr(display, "icon", "menu.png"));
                if (ic != null)
                {
                    var imgEl = new Image { Source = ic, Width = 28, Height = 28 };
                    RenderOptions.SetBitmapScalingMode(imgEl, BitmapScalingMode.HighQuality);
                    left.Children.Add(new Border
                    {
                        Width = 44, Height = 44, CornerRadius = new CornerRadius(12), Background = AppMeta.Brush(Theme.TonalBg),
                        Margin = new Thickness(0, 0, 14, 0), Child = imgEl
                    });
                }

                var info = new StackPanel();
                var r1 = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                r1.Children.Add(new TextBlock
                {
                    Text = JsonHelper.GetStr(display, "name", id), FontFamily = UiFactory.MainFont,
                    FontSize = 14.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary)
                });
                r1.Children.Add(MakePill("SimKit 官方", Theme.TonalBg, Theme.TonalFg));
                if (isInstalled)
                {
                    r1.Children.Add(MakePill("已安装 v" + localVer, Theme.GlassWell, Theme.PrimaryDark));
                    // Modules installed before versions were marked do not say it themselves: look it up by version
                    string channel = release != null && JsonHelper.GetStr(release, "version") == localVer ? "正式版"
                        : test != null && JsonHelper.GetStr(test, "version") == localVer ? "测试版"
                        : JsonHelper.GetStr(local, "channel", "");
                    if (channel != "")
                        r1.Children.Add(MakePill(channel, channel == "正式版" ? Theme.SuccessBg : Theme.ForcedBg, channel == "正式版" ? Theme.SuccessFg : Theme.ForcedFg));
                }
                if (loadedInGame.Contains(id))
                    r1.Children.Add(MakePill("● 游戏中运行", Theme.SuccessBg, Theme.SuccessFg));
                if (_mgr.ModuleDownloadCounts != null && _mgr.ModuleDownloadCounts.ContainsKey(id))
                    r1.Children.Add(MakePill("下载 " + _mgr.ModuleDownloadCounts[id].ToString("N0") + " 次", Theme.GlassWell, Theme.InkSecondary));
                info.Children.Add(r1);

                string desc = JsonHelper.GetStr(remote ?? local, "description", "");
                if (!string.IsNullOrEmpty(desc))
                {
                    info.Children.Add(new TextBlock
                    {
                        Text = desc, FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary),
                        TextWrapping = TextWrapping.Wrap, MaxWidth = 520, Margin = new Thickness(0, 4, 0, 0)
                    });
                }
                if (remote != null)
                {
                    var versions = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 5, 0, 0) };
                    versions.Children.Add(MakeVersion("最新正式版", release, isInstalled, hasRelease));
                    versions.Children.Add(MakeVersion("最新测试版", test, isInstalled, hasTest));
                    info.Children.Add(versions);
                }
                string cl = JsonHelper.GetStr(hasRelease ? release : test, "changelog", "");
                if (hasUpdate && !string.IsNullOrEmpty(cl))
                {
                    info.Children.Add(new TextBlock
                    {
                        Text = "更新内容: " + cl, FontFamily = UiFactory.MainFont, FontSize = 11,
                        Foreground = AppMeta.Brush(Theme.PrimaryDark), TextWrapping = TextWrapping.Wrap, MaxWidth = 520, Margin = new Thickness(0, 3, 0, 0)
                    });
                }
                left.Children.Add(info);
                dock.Children.Add(left);
                card.Child = dock;
                _cardsPanel.Children.Add(card);
            }
            if (_activeStoreTab == 1)
                RenderLocalMods();
        }

        private void RenderLocalMods()
        {
            if (_localCardsPanel == null) return;
            _localCardsPanel.Children.Clear();

            bool live = IsGameLive();
            if (_savedScan == null)
                _savedScan = ExternalModManager.LoadSavedScan(_mgr.ModDir);

            // Never show a local mod list before the user has performed a manual Live-Mode scan!
            if (_savedScan == null)
            {
                _localBar1.Visibility = Visibility.Collapsed;
                _localBar2.Visibility = Visibility.Collapsed;

                var emptyCard = new Border
                {
                    Background = AppMeta.Brush(Theme.GlassSubCard),
                    CornerRadius = new CornerRadius(18),
                    Padding = new Thickness(28, 32, 28, 32),
                    Margin = new Thickness(20, 22, 20, 0),
                    HorizontalAlignment = HorizontalAlignment.Center,
                    MaxWidth = 540
                };
                var sp = new StackPanel { HorizontalAlignment = HorizontalAlignment.Center };
                sp.Children.Add(new TextBlock
                {
                    Text = _isScanning
                        ? "正在扫描，请稍候..."
                        : (live ? "点击下方按钮进行首次扫描" : "当前游戏未开启，请在游玩时进行首次扫描"),
                    FontFamily = UiFactory.MainFont, FontSize = 14,
                    FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary),
                    TextAlignment = TextAlignment.Center, TextWrapping = TextWrapping.Wrap,
                    Margin = new Thickness(0, 0, 0, 18)
                });

                var scanNowBtn = UiFactory.MakeButton(
                    _isScanning ? "正在扫描..." : "扫描 Mod",
                    (live && !_isScanning) ? Theme.Primary : Theme.GlassWell,
                    (live && !_isScanning) ? "#FFFFFF" : Theme.InkMuted,
                    true, 24, 9, null, null, 16, 18);
                scanNowBtn.IsEnabled = live && !_isScanning;
                scanNowBtn.HorizontalAlignment = HorizontalAlignment.Center;
                scanNowBtn.Click += async (s, e) => await DoManualLiveScanAsync();
                sp.Children.Add(scanNowBtn);

                emptyCard.Child = sp;
                _localCardsPanel.Children.Add(emptyCard);
                return;
            }

            // A saved manual scan snapshot exists -> show clean controls + scanned local mods
            _localBar1.Visibility = Visibility.Visible;
            _localBar2.Visibility = Visibility.Visible;
            _rescanBtn.IsEnabled = live && !_isScanning;
            _rescanBtn.Content = _isScanning ? "正在扫描..." : (live ? "重新扫描游戏内 Mod" : "重新扫描（需进入游戏）");
            _rescanBtn.Background = AppMeta.Brush((live && !_isScanning) ? Theme.Primary : Theme.GlassWell);
            _rescanBtn.Foreground = AppMeta.Brush((live && !_isScanning) ? "#FFFFFF" : Theme.InkMuted);
            _rescanBtn.ToolTip = live ? "向游戏发送实时扫描请求，重新识别全部本地 Mod 菜单" : "请先打开《模拟人生 4》并进入生活模式后再重新扫描";

            var allMods = _savedScan.Mods;
            int totalCount = allMods.Count;
            int menuModCount = allMods.Count(m => m.CanImportToPanel);
            int impCount = allMods.Count(m => _mgr.IsLocalModImported(m.Id));
            _localSummaryText.Text = string.Format("上次手动扫描：{0} · 共 {1} 个本地 Mod · {2} 个含游戏内菜单（可移入）· {3} 个已移入面板",
                string.IsNullOrEmpty(_savedScan.ScannedAtText) ? "已完成" : _savedScan.ScannedAtText,
                totalCount, menuModCount, impCount);

            IEnumerable<LocalModInfo> list = allMods;
            if (_localFilter == "configurable")
                list = list.Where(m => m.CanImportToPanel);
            else if (_localFilter == "imported")
                list = list.Where(m => _mgr.IsLocalModImported(m.Id));

            if (!string.IsNullOrEmpty(_localQuery))
            {
                string kw = _localQuery.ToLowerInvariant();
                list = list.Where(m =>
                    (m.Name ?? "").ToLowerInvariant().Contains(kw) ||
                    m.Menus.Any(mi => (mi.Label ?? "").ToLowerInvariant().Contains(kw) || (mi.Category ?? "").ToLowerInvariant().Contains(kw)));
            }

            var shown = list.ToList();
            if (shown.Count == 0)
            {
                _localCardsPanel.Children.Add(new TextBlock
                {
                    Text = "当前筛选条件下没有匹配的本地 Mod。",
                    FontFamily = UiFactory.MainFont, FontSize = 12.5, Foreground = AppMeta.Brush(Theme.InkMuted),
                    HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 28, 0, 0)
                });
                return;
            }

            foreach (var mod in shown)
            {
                var capMod = mod;
                bool imported = _mgr.IsLocalModImported(mod.Id);

                var card = new Border
                {
                    Background = AppMeta.Brush(imported ? Theme.TonalBg : Theme.GlassSubCard),
                    CornerRadius = new CornerRadius(14),
                    Padding = new Thickness(15, 12, 15, 12),
                    Margin = new Thickness(0, 0, 0, 8)
                };
                var dock = new DockPanel();

                var actPanel = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(10, 0, 0, 0) };
                if (mod.CanImportToPanel)
                {
                    if (imported)
                    {
                        var openSetBtn = UiFactory.MakeButton("打开菜单", Theme.Primary, "#FFFFFF", true, 12, 5.5, null, null, 16, 13);
                        openSetBtn.Margin = new Thickness(0, 0, 6, 0);
                        openSetBtn.Click += (s, e) => { if (_onOpenExternalMod != null) _onOpenExternalMod(capMod.Id); };
                        actPanel.Children.Add(openSetBtn);

                        var unImpBtn = UiFactory.MakeButton("移出面板", Theme.GlassGhostBtn, Theme.InkSecondary, false, 10, 5.5, null, null, 16, 13);
                        unImpBtn.Margin = new Thickness(0, 0, 6, 0);
                        unImpBtn.ToolTip = "仅从 SimKit 面板移出，不删除 Mod 文件";
                        unImpBtn.Click += (s, e) =>
                        {
                            _mgr.RemoveLocalModFromPanel(capMod.Id);
                            if (_onToast != null) _onToast("已将「" + capMod.Name + "」移出面板");
                            RenderLocalMods();
                            _onModulesChanged();
                        };
                        actPanel.Children.Add(unImpBtn);
                    }
                    else
                    {
                        var impBtn = UiFactory.MakeButton("移入 SimKit 面板", Theme.Primary, "#FFFFFF", true, 13, 5.5, null, null, 16, 13);
                        impBtn.Margin = new Thickness(0, 0, 6, 0);
                        impBtn.ToolTip = "将该 Mod 的真实游戏内菜单接入 SimKit 左侧栏（不移动原文件）";
                        impBtn.Click += (s, e) =>
                        {
                            _mgr.ImportLocalModToPanel(capMod);
                            if (_onToast != null) _onToast("已移入面板，可在左侧栏查看菜单并一键唤起");
                            RenderLocalMods();
                            _onModulesChanged();
                        };
                        actPanel.Children.Add(impBtn);
                    }
                }

                if (!string.IsNullOrEmpty(mod.FullPath))
                {
                    var locBtn = UiFactory.MakeButton("目录", Theme.GlassGhostBtn, Theme.InkSecondary, false, 9, 5.5, null, null, 16, 12);
                    locBtn.Margin = new Thickness(0, 0, 6, 0);
                    locBtn.Click += (s, e) =>
                    {
                        try
                        {
                            if (capMod.IsDirectory) Process.Start("explorer.exe", capMod.FullPath);
                            else Process.Start("explorer.exe", "/select,\"" + capMod.FullPath + "\"");
                        }
                        catch { }
                    };
                    actPanel.Children.Add(locBtn);

                    var delBtn = UiFactory.MakeButton("删除", Theme.DangerBg, Theme.DangerFg, false, 10, 5.5, null, null, 16, 12);
                    delBtn.ToolTip = "将此本地 Mod 移至 Windows 回收站";
                    delBtn.Click += (s, e) => DeleteLocalMod(capMod);
                    actPanel.Children.Add(delBtn);
                }

                DockPanel.SetDock(actPanel, Dock.Right);
                dock.Children.Add(actPanel);

                // Left icon + info
                var left = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                left.Children.Add(new Border
                {
                    Width = 38, Height = 38, CornerRadius = new CornerRadius(11),
                    Background = AppMeta.Brush(mod.CanImportToPanel ? Theme.CarryBg : Theme.GlassWell),
                    Margin = new Thickness(0, 0, 12, 0),
                    Child = new TextBlock
                    {
                        Text = mod.CanImportToPanel ? "☰" : (mod.ScriptCount > 0 ? "Py" : "CC"),
                        FontFamily = UiFactory.MainFont, FontSize = mod.CanImportToPanel ? 16 : 12,
                        FontWeight = FontWeights.Bold,
                        Foreground = AppMeta.Brush(mod.CanImportToPanel ? Theme.CarryFg : Theme.InkSecondary),
                        HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center
                    }
                });

                var info = new StackPanel();
                var r1 = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                r1.Children.Add(new TextBlock
                {
                    Text = mod.Name, FontFamily = UiFactory.MainFont, FontSize = 13.5, FontWeight = FontWeights.SemiBold,
                    Foreground = AppMeta.Brush(Theme.InkPrimary), TextTrimming = TextTrimming.CharacterEllipsis, MaxWidth = 340
                });
                r1.Children.Add(MakePill("第三方 Mod", Theme.CarryBg, Theme.CarryFg));
                if (imported)
                    r1.Children.Add(MakePill("✓ 已移入面板", Theme.SuccessBg, Theme.SuccessFg));
                else if (mod.CanImportToPanel)
                    r1.Children.Add(MakePill(string.Format("可移入 · {0} 个游戏菜单", mod.MenuCount), Theme.SuccessBg, Theme.SuccessFg));
                else
                    r1.Children.Add(MakePill("无设置菜单", Theme.GlassWell, Theme.InkMuted));
                info.Children.Add(r1);

                var details = new List<string>();
                if (mod.ScriptCount > 0) details.Add(mod.ScriptCount + " 个脚本");
                if (mod.PackageCount > 0) details.Add(mod.PackageCount + " 个 package");
                if (mod.Menus.Count > 0)
                {
                    var sampleCats = mod.Menus.Select(x => x.RootCategory).Distinct().Take(3).ToList();
                    details.Add("菜单: " + string.Join(" / ", sampleCats));
                }
                if (mod.TotalSizeBytes > 0)
                    details.Add(ExternalModManager.FormatBytes(mod.TotalSizeBytes));
                info.Children.Add(new TextBlock
                {
                    Text = string.Join(" · ", details), FontFamily = UiFactory.MainFont, FontSize = 11,
                    Foreground = AppMeta.Brush(Theme.InkSecondary), TextTrimming = TextTrimming.CharacterEllipsis,
                    MaxWidth = 500, Margin = new Thickness(0, 3, 0, 0)
                });
                left.Children.Add(info);
                dock.Children.Add(left);
                card.Child = dock;
                _localCardsPanel.Children.Add(card);
            }
        }

        private void DeleteLocalMod(LocalModInfo mod)
        {
            if (ModuleManager.IsSims4Running())
            {
                SimKitMessage.Show(_owner, "检测到《模拟人生 4》正在运行，请先关闭游戏再删除本地 Mod，以免文件被占用或损坏存档。", "请先关闭游戏", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            string msg = string.Format("确定要删除本地 Mod「{0}」吗？\n\n路径：{1}\n大小：{2}\n\n（将安全移入 Windows 回收站，误删可在回收站还原）",
                mod.Name, mod.FullPath, ExternalModManager.FormatBytes(mod.TotalSizeBytes));
            if (SimKitMessage.Show(_owner, msg, "确认删除本地 Mod", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes)
                return;

            try
            {
                ExternalModManager.DeleteToRecycleBin(mod.FullPath);
                _mgr.RemoveLocalModFromPanel(mod.Id);
                ExternalModManager.RemoveModFromSavedScan(_mgr.ModDir, mod.Id);
                _savedScan = ExternalModManager.LoadSavedScan(_mgr.ModDir);
                RenderLocalMods();
                _onModulesChanged();
                if (_onToast != null) _onToast("已将「" + mod.Name + "」移入回收站");
            }
            catch (Exception ex)
            {
                SimKitMessage.Show(_owner, "删除失败：\n" + ex.Message, "删除失败", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private async System.Threading.Tasks.Task DoInstallOrUpdate(Button btn, Dictionary<string, object> remote)
        {
            string orig = btn.Content.ToString();
            btn.IsEnabled = false;
            btn.Content = "下载校验中...";
            try
            {
                string msg = await _mgr.InstallOrUpdateModuleAsync(remote);
                SimKitMessage.Show(_owner, msg, "SimKit 模块管理", MessageBoxButton.OK, MessageBoxImage.Information);
                Render();
                _onModulesChanged();
            }
            catch (Exception ex)
            {
                btn.IsEnabled = true;
                btn.Content = orig;
                SimKitMessage.Show(_owner, "操作失败：\n" + ex.Message, "下载或校验失败", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        /// <summary>"最新正式版 v1.0.0  [更新]"; version is null when the module has none of that kind.</summary>
        private StackPanel MakeVersion(string label, Dictionary<string, object> version, bool isInstalled, bool isNewer)
        {
            var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 20, 0) };
            row.Children.Add(new TextBlock
            {
                Text = label + "  " + (version != null ? "v" + JsonHelper.GetStr(version, "version") : "暂无"),
                FontFamily = UiFactory.MainFont, FontSize = 10.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(version != null ? Theme.InkPrimary : Theme.InkSecondary),
                VerticalAlignment = VerticalAlignment.Center
            });
            if (version != null && (!isInstalled || isNewer))
            {
                var btn = UiFactory.MakeButton(isInstalled ? "更新" : "安装", Theme.Primary, "#FFFFFF", true, 9, 2.5, null, null, 16, 10);
                btn.FontSize = 10.5;
                btn.Margin = new Thickness(7, 0, 0, 0);
                btn.Click += async (s, e) => await DoInstallOrUpdate(btn, version);
                row.Children.Add(btn);
            }
            return row;
        }

        private static Border MakePill(string text, string bg, string fg)
        {
            return new Border
            {
                Background = AppMeta.Brush(bg), CornerRadius = new CornerRadius(10),
                Padding = new Thickness(8, 2.5, 8, 2.5), Margin = new Thickness(8, 0, 0, 0),
                Child = new TextBlock { Text = text, FontFamily = UiFactory.MainFont, FontSize = 10.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(fg) }
            };
        }

        private static Border MakeUpdateBanner(string title, string sub, string btnText, Func<Button, System.Threading.Tasks.Task> onClick)
        {
            var b = new Border
            {
                Background = AppMeta.Brush(Theme.TonalBg), BorderBrush = AppMeta.Brush(Theme.TonalBorder), BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(14), Padding = new Thickness(15, 11, 15, 11), Margin = new Thickness(0, 0, 0, 9)
            };
            var d = new DockPanel();
            var btn = UiFactory.MakeButton(btnText, Theme.Primary, "#FFFFFF", true, 15, 6.5, null, null, 16, 15);
            btn.Click += async (s, e) => await onClick(btn);
            DockPanel.SetDock(btn, Dock.Right);
            d.Children.Add(btn);
            var sp = new StackPanel();
            sp.Children.Add(new TextBlock { Text = title, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.PrimaryDark) });
            sp.Children.Add(new TextBlock { Text = sub, FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush("#3B5998"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 10, 0) });
            d.Children.Add(sp);
            b.Child = d;
            return b;
        }
    }
}
