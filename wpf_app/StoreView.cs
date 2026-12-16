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
        private readonly Action<string> _onToast;

        private readonly TextBlock _statusLine;
        private readonly StackPanel _bannersPanel;
        private readonly StackPanel _cardsPanel;
        private readonly Button _checkBtn;
        private Dictionary<string, object> _live = new Dictionary<string, object>();

        public StoreView(Window owner, ModuleManager mgr, Action onModulesChanged, Action<string> onToast)
        {
            _owner = owner;
            _mgr = mgr;
            _onModulesChanged = onModulesChanged;
            _onToast = onToast;

            Background = AppMeta.Brush(Theme.GlassCard);
            CornerRadius = new CornerRadius(18);
            BorderBrush = AppMeta.Brush(Theme.BorderCard);
            BorderThickness = new Thickness(1);
            Padding = new Thickness(20, 17, 20, 17);

            var dock = new DockPanel();

            var hdr = new StackPanel { Margin = new Thickness(0, 0, 0, 12) };
            var topRow = new Grid();
            topRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            topRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var titleTb = new TextBlock
            {
                Text = "模块中心与在线更新", FontFamily = UiFactory.MainFont, FontSize = 16, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center
            };
            Grid.SetColumn(titleTb, 0);
            topRow.Children.Add(titleTb);

            var btns = new WrapPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center, HorizontalAlignment = HorizontalAlignment.Right };

            _checkBtn = UiFactory.MakeButton("检查在线更新", Theme.Primary, "#FFFFFF", true, 15, 6.5, null, null, 16, 16);
            _checkBtn.Margin = new Thickness(0, 0, 6, 0);
            _checkBtn.Click += async (s, e) => await CheckUpdatesAsync();

            var importBtn = UiFactory.MakeButton("导入本地模块 (.zip)", Theme.GlassSubCard, Theme.InkSecondary, false, 12, 6.5, Theme.BorderSubCard, null, 16, 14);
            importBtn.Margin = new Thickness(0, 0, 6, 0);
            importBtn.Click += (s, e) => ImportOfflineZip();

            var srcBtn = UiFactory.MakeButton("更新源设置", Theme.GlassSubCard, Theme.InkSecondary, false, 11, 6.5, Theme.BorderSubCard, null, 16, 14);
            srcBtn.Margin = new Thickness(0, 0, 6, 0);
            srcBtn.Click += (s, e) => EditSources();

            var dirBtn = UiFactory.MakeButton("打开 Mods 目录", Theme.GlassSubCard, Theme.InkSecondary, false, 11, 6.5, Theme.BorderSubCard, null, 16, 14);
            dirBtn.Click += (s, e) => { try { Process.Start("explorer.exe", _mgr.ModDir); } catch { } };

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
                TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 0)
            };
            hdr.Children.Add(_statusLine);

            DockPanel.SetDock(hdr, Dock.Top);
            dock.Children.Add(hdr);

            _bannersPanel = new StackPanel { Margin = new Thickness(0, 0, 0, 8) };
            DockPanel.SetDock(_bannersPanel, Dock.Top);
            dock.Children.Add(_bannersPanel);

            _cardsPanel = new StackPanel();
            dock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = _cardsPanel });
            Child = dock;

            Render();
        }

        public void SetLive(Dictionary<string, object> live)
        {
            _live = live ?? new Dictionary<string, object>();
        }

        public async System.Threading.Tasks.Task CheckUpdatesAsync()
        {
            _checkBtn.IsEnabled = false;
            _checkBtn.Content = "正在连接更新源...";
            _statusLine.Text = "正在从 GitHub / 镜像源拉取 catalog.json ...";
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
                MessageBox.Show(_owner, msg, "导入模块", MessageBoxButton.OK, MessageBoxImage.Information);
                Render();
                _onModulesChanged();
            }
            catch (Exception ex)
            {
                MessageBox.Show(_owner, "导入失败：\n" + ex.Message, "导入失败", MessageBoxButton.OK, MessageBoxImage.Error);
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
                        if (!string.IsNullOrEmpty(msg)) MessageBox.Show(_owner, msg, "SimKit 更新", MessageBoxButton.OK, MessageBoxImage.Information);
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
                                MessageBox.Show(_owner, "面板更新失败：\n" + ex.Message, "更新失败", MessageBoxButton.OK, MessageBoxImage.Error);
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
                                MessageBox.Show(_owner, msg, "核心更新", MessageBoxButton.OK, MessageBoxImage.Information);
                                Render();
                                _onModulesChanged();
                            }
                            catch (Exception ex)
                            {
                                btn.IsEnabled = true; btn.Content = "更新核心引擎";
                                MessageBox.Show(_owner, "核心更新失败：\n" + ex.Message, "更新失败", MessageBoxButton.OK, MessageBoxImage.Error);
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

            var allIds = instMap.Keys.Union(remoteMap.Keys).OrderBy(k => k == "schedules" ? "0" : k).ToList();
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
                string remoteVer = remote != null ? JsonHelper.GetStr(remote, "version", "") : null;
                bool hasUpdate = isInstalled && remote != null && VersionHelper.IsNewer(remoteVer, localVer);

                var card = new Border
                {
                    Background = AppMeta.Brush(Theme.GlassSubCard), BorderBrush = AppMeta.Brush(hasUpdate ? Theme.Primary : Theme.BorderSubCard),
                    BorderThickness = new Thickness(hasUpdate ? 1.6 : 1), CornerRadius = new CornerRadius(15),
                    Padding = new Thickness(16, 14, 16, 14), Margin = new Thickness(0, 0, 0, 10)
                };
                var dock = new DockPanel();

                var actPanel = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(12, 0, 0, 0) };
                if (!isInstalled && remote != null)
                {
                    var instBtn = UiFactory.MakeButton("安装 v" + remoteVer, Theme.Primary, "#FFFFFF", true, 16, 6.5, null, null, 16, 15);
                    instBtn.Click += async (s, e) => await DoInstallOrUpdate(instBtn, remote);
                    actPanel.Children.Add(instBtn);
                }
                else if (isInstalled)
                {
                    if (hasUpdate)
                    {
                        var upBtn = UiFactory.MakeButton("更新至 v" + remoteVer, Theme.Primary, "#FFFFFF", true, 14, 6.5, null, null, 16, 15);
                        upBtn.Margin = new Thickness(0, 0, 6, 0);
                        upBtn.Click += async (s, e) => await DoInstallOrUpdate(upBtn, remote);
                        actPanel.Children.Add(upBtn);
                    }
                    var togBtn = UiFactory.MakeButton(isEnabled ? "已启用" : "已停用", isEnabled ? Theme.SuccessBg : Theme.GlassWell, isEnabled ? Theme.SuccessFg : Theme.InkSecondary, true, 12, 6.5, null, null, 16, 14);
                    togBtn.Margin = new Thickness(0, 0, 6, 0);
                    string capId = id;
                    togBtn.Click += (s, e) => { _mgr.SetModuleEnabled(capId, !isEnabled); _onToast(isEnabled ? "已停用模块" : "已启用模块"); Render(); _onModulesChanged(); };
                    actPanel.Children.Add(togBtn);

                    var unBtn = UiFactory.MakeButton("卸载", Theme.DangerBg, Theme.DangerFg, false, 11, 6.5, Theme.DangerBorder, null, 16, 14);
                    unBtn.Click += (s, e) =>
                    {
                        if (MessageBox.Show(_owner, "确定要卸载模块「" + JsonHelper.GetStr(display, "name", capId) + "」吗？（个人配置文件会保留）", "确认卸载", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes)
                            return;
                        string msg = _mgr.UninstallModule(capId);
                        MessageBox.Show(_owner, msg, "卸载模块", MessageBoxButton.OK, MessageBoxImage.Information);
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
                r1.Children.Add(MakePill(isInstalled ? ("已安装 v" + localVer) : ("云端 v" + remoteVer), isInstalled ? Theme.TonalBg : Theme.GlassWell, isInstalled ? Theme.TonalFg : Theme.InkSecondary));
                if (loadedInGame.Contains(id))
                    r1.Children.Add(MakePill("● 游戏中运行", Theme.SuccessBg, Theme.SuccessFg));
                if (hasUpdate)
                    r1.Children.Add(MakePill("NEW v" + remoteVer, Theme.ForcedBg, Theme.ForcedFg));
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
                string cl = JsonHelper.GetStr(remote ?? local, "changelog", "");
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
        }

        private async System.Threading.Tasks.Task DoInstallOrUpdate(Button btn, Dictionary<string, object> remote)
        {
            string orig = btn.Content.ToString();
            btn.IsEnabled = false;
            btn.Content = "下载校验中...";
            try
            {
                string msg = await _mgr.InstallOrUpdateModuleAsync(remote);
                MessageBox.Show(_owner, msg, "SimKit 模块管理", MessageBoxButton.OK, MessageBoxImage.Information);
                Render();
                _onModulesChanged();
            }
            catch (Exception ex)
            {
                btn.IsEnabled = true;
                btn.Content = orig;
                MessageBox.Show(_owner, "操作失败：\n" + ex.Message, "下载或校验失败", MessageBoxButton.OK, MessageBoxImage.Error);
            }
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
